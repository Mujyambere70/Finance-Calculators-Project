"""
accounts.py - visitor accounts, rate alerts and the staff of the back office (version 1.2).

Version 1.1 kept saved calculations only for one browser (a private cookie). Now a visitor can make a free
account: the calculations of the browser move into the account and follow him to every device.
Passwords are stored only as salted hashes (werkzeug, scrypt / pbkdf2). Two-step login (TOTP) uses the
same RFC 6238 code as the authenticator generator of CalcWise.
"""

import json
import re
import secrets

from werkzeug.security import check_password_hash, generate_password_hash

from generators import GenError, new_secret, totp_verify
from store import LANGS, STAFF_ROLES, StoreError, clean, now

EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
MAX_ALERTS = 10


def check_password(pw):
    if len(pw or "") < 8 or not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        raise StoreError("The password needs at least 8 characters with letters and numbers.")
    return pw


def owner_of(user_id):
    return f"u:{user_id}"


class Accounts:
    def __init__(self, store):
        self.s = store

    # ------------------------------------------------------------------ visitors
    def register(self, f, cookie_owner=None):
        name = clean(f.get("name"), "Your name", 80)
        email = clean(f.get("email"), "E-mail", 120).lower()
        if not EMAIL.fullmatch(email):
            raise StoreError("Please enter a valid e-mail.")
        pw = check_password(f.get("password"))
        if pw != f.get("password2"):
            raise StoreError("The two passwords are not the same.")
        lang = f.get("lang") if f.get("lang") in LANGS else "en"
        with self.s.connect() as c:
            if c.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                raise StoreError("An account with this e-mail already exists. Please sign in.")
            uid = c.execute("INSERT INTO users (email, name, password_hash, lang, created_at) VALUES (?, ?, ?, ?, ?)",
                            (email, name, generate_password_hash(pw), lang, now())).lastrowid
        moved = self.adopt(uid, cookie_owner)
        return uid, moved

    def adopt(self, uid, cookie_owner):
        """Move the calculations saved in this browser into the account."""
        if not cookie_owner or cookie_owner.startswith("u:"):
            return 0
        with self.s.connect() as c:
            n = c.execute("UPDATE saved SET owner = ? WHERE owner = ?", (owner_of(uid), cookie_owner)).rowcount
            # version 1.6: the expenses and the watch list of this browser move into the account too
            c.execute("UPDATE expenses SET owner = ? WHERE owner = ?", (owner_of(uid), cookie_owner))
            for r in c.execute("SELECT symbol FROM market_watch WHERE owner = ?", (cookie_owner,)).fetchall():
                if not c.execute("SELECT 1 FROM market_watch WHERE owner = ? AND symbol = ?", (owner_of(uid), r["symbol"])).fetchone():
                    c.execute("UPDATE market_watch SET owner = ? WHERE owner = ? AND symbol = ?", (owner_of(uid), cookie_owner, r["symbol"]))
            c.execute("DELETE FROM market_watch WHERE owner = ?", (cookie_owner,))
            if not c.execute("SELECT 1 FROM money_profile WHERE owner = ?", (owner_of(uid),)).fetchone():
                c.execute("UPDATE money_profile SET owner = ? WHERE owner = ?", (owner_of(uid), cookie_owner))
            return n

    def login(self, email, password, code=""):
        """(user, needs_code). A wrong e-mail and a wrong password give the same message."""
        email = (email or "").strip().lower()
        with self.s.connect() as c:
            u = c.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not u or not check_password_hash(u["password_hash"], password or ""):
            raise StoreError("Wrong e-mail or password.")
        if u["disabled"]:
            raise StoreError("This account is switched off. Please write to us with the contact form.")
        if u["totp_secret"]:
            if not code:
                return dict(u), True
            if not totp_code_check(u["totp_secret"], code):
                raise StoreError("The 6-digit code is not right. Look at your authenticator app again.")
        with self.s.connect() as c:
            c.execute("UPDATE users SET last_login = ? WHERE id = ?", (now(), u["id"]))
        return dict(u), False

    def user(self, uid):
        with self.s.connect() as c:
            u = c.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        return dict(u) if u else None

    def users(self, q=""):
        with self.s.connect() as c:
            sql = ("SELECT u.*, (SELECT COUNT(*) FROM saved s WHERE s.owner = 'u:' || CAST(u.id AS TEXT)) AS calcs, "
                   "(SELECT COUNT(*) FROM rate_alerts a WHERE a.user_id = u.id) AS alerts FROM users u")
            args = []
            if q:
                sql += " WHERE u.email LIKE ? OR u.name LIKE ?"
                args = [f"%{q}%", f"%{q}%"]
            return [dict(r) for r in c.execute(sql + " ORDER BY u.id DESC", args)]

    def update_profile(self, uid, f):
        name = clean(f.get("name"), "Your name", 80)
        lang = f.get("lang") if f.get("lang") in LANGS else "en"
        from currencies import CURRENCY_LIST
        cur = f.get("currency") if f.get("currency") in {x["code"] for x in CURRENCY_LIST} else "RWF"
        with self.s.connect() as c:
            c.execute("UPDATE users SET name = ?, lang = ?, currency = ? WHERE id = ?", (name, lang, cur, uid))

    def change_password(self, uid, old, new, new2):
        u = self.user(uid)
        if not check_password_hash(u["password_hash"], old or ""):
            raise StoreError("Your present password is wrong.")
        check_password(new)
        if new != new2:
            raise StoreError("The two new passwords are not the same.")
        with self.s.connect() as c:
            c.execute("UPDATE users SET password_hash = ? WHERE id = ?", (generate_password_hash(new), uid))

    def set_totp(self, uid, secret, code):
        if secret and not totp_code_check(secret, code):
            raise StoreError("The code is not right. Scan the QR code again and type the 6 digits.")
        with self.s.connect() as c:
            c.execute("UPDATE users SET totp_secret = ? WHERE id = ?", (secret or "", uid))

    def set_disabled(self, uid, disabled, who):
        with self.s.connect() as c:
            if c.execute("UPDATE users SET disabled = ? WHERE id = ?", (1 if disabled else 0, uid)).rowcount == 0:
                raise StoreError("Account not found.")
        self.s.audit(who, "Account switched off" if disabled else "Account switched on", f"user #{uid}")

    def confirms(self, u, password):
        """The password, or - for an account made with Google & co that has no password yet - its e-mail (v1.4)."""
        if not u:
            return False
        if not u.get("password_set", 1):
            return (password or "").strip().lower() == u["email"]
        return check_password_hash(u["password_hash"], password or "")

    def delete(self, uid, password):
        u = self.user(uid)
        if not self.confirms(u, password):
            raise StoreError("Your password is wrong - nothing was deleted.")
        with self.s.connect() as c:
            c.execute("DELETE FROM plan_entries WHERE saved_id IN (SELECT id FROM saved WHERE owner = ?)", (owner_of(uid),))
            c.execute("DELETE FROM saved WHERE owner = ?", (owner_of(uid),))
            c.execute("DELETE FROM user_passkeys WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM rate_alerts WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM user_logins WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM users WHERE id = ?", (uid,))

    def export(self, uid):
        """Everything CalcWise keeps about this person (no password hash, no 2FA secret)."""
        u = self.user(uid)
        with self.s.connect() as c:
            saved = [dict(r) for r in c.execute("SELECT kind, name, inputs, summary, currency, created_at, updated_at "
                                                "FROM saved WHERE owner = ? ORDER BY id", (owner_of(uid),))]
            alerts = [dict(r) for r in c.execute("SELECT src, dst, direction, target, created_at, triggered_at, last_rate "
                                                 "FROM rate_alerts WHERE user_id = ? ORDER BY id", (uid,))]
            logins = [dict(r) for r in c.execute("SELECT provider, email, created_at, last_used FROM user_logins "
                                                 "WHERE user_id = ? ORDER BY id", (uid,))]       # version 1.4
        for s_ in saved:
            s_["inputs"], s_["summary"] = json.loads(s_["inputs"]), json.loads(s_["summary"])
        return {"exported_at": now(), "account": {k: u[k] for k in ("email", "name", "lang", "currency", "created_at", "last_login")},
                "two_step_login": bool(u["totp_secret"]), "sign_in_with": logins, "saved_calculations": saved,
                "rate_alerts": alerts}

    # ------------------------------------------------------------------ rate alerts
    def alerts(self, uid):
        with self.s.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM rate_alerts WHERE user_id = ? ORDER BY id DESC", (uid,))]

    def add_alert(self, uid, src, dst, direction, target, known):
        src, dst = (src or "").upper(), (dst or "").upper()
        if src not in known or dst not in known or src == dst:
            raise StoreError("Please choose two different currencies.")
        if direction not in ("above", "below"):
            raise StoreError("Please choose 'above' or 'below'.")
        try:
            target = float(str(target).replace(",", ""))
        except ValueError:
            raise StoreError("The rate must be a number.")
        if not 0 < target < 1e9:
            raise StoreError("The rate must be greater than 0.")
        most = self.s.site_int("max_alerts") if hasattr(self.s, "site_int") else MAX_ALERTS
        with self.s.connect() as c:
            if c.execute("SELECT COUNT(*) FROM rate_alerts WHERE user_id = ?", (uid,)).fetchone()[0] >= most:
                raise StoreError(f"You can have at most {most} rate alerts.")
            return c.execute("INSERT INTO rate_alerts (user_id, src, dst, direction, target, created_at) "
                             "VALUES (?, ?, ?, ?, ?, ?)", (uid, src, dst, direction, target, now())).lastrowid

    def delete_alert(self, uid, aid):
        with self.s.connect() as c:
            if c.execute("DELETE FROM rate_alerts WHERE id = ? AND user_id = ?", (aid, uid)).rowcount == 0:
                raise StoreError("Alert not found.")

    def check_alerts(self, rates):
        """Called when new rates arrive: mark every alert whose rate crossed its target.
        Returns the alerts that fired now (version 1.3: the app e-mails them)."""
        fired = []
        with self.s.connect() as c:
            rows = c.execute("SELECT * FROM rate_alerts WHERE triggered_at = ''").fetchall()
            for a in rows:
                if a["src"] not in rates or a["dst"] not in rates:
                    continue
                rate = rates[a["dst"]] / rates[a["src"]]
                hit = rate >= a["target"] if a["direction"] == "above" else rate <= a["target"]
                c.execute("UPDATE rate_alerts SET last_rate = ?, triggered_at = ? WHERE id = ?",
                          (rate, now() if hit else "", a["id"]))
                if hit:
                    fired.append(dict(a, last_rate=rate))
        return fired

    # ------------------------------------------------------------------ staff of the back office
    def staff_login(self, email, password, code=""):
        email = (email or "").strip().lower()
        with self.s.connect() as c:
            st = c.execute("SELECT * FROM staff WHERE email = ?", (email,)).fetchone()
        if not st or not check_password_hash(st["password_hash"], password or ""):
            raise StoreError("Wrong e-mail or password.")
        if not st["active"]:
            raise StoreError("This staff account is switched off.")
        if st["totp_secret"]:
            if not code:
                return dict(st), True
            if not totp_code_check(st["totp_secret"], code):
                raise StoreError("The 6-digit code is not right.")
        with self.s.connect() as c:
            c.execute("UPDATE staff SET last_login = ? WHERE id = ?", (now(), st["id"]))
        return dict(st), False

    def staff_member(self, sid):
        with self.s.connect() as c:
            r = c.execute("SELECT * FROM staff WHERE id = ?", (sid,)).fetchone()
        return dict(r) if r else None

    def staff(self):
        with self.s.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM staff ORDER BY id")]

    def add_staff(self, f, who):
        name = clean(f.get("name"), "Name", 80)
        email = clean(f.get("email"), "E-mail", 120).lower()
        if not EMAIL.fullmatch(email):
            raise StoreError("Please enter a valid e-mail.")
        role = f.get("role") if f.get("role") in STAFF_ROLES else None
        if not role:
            raise StoreError("Please choose a role.")
        pw = check_password(f.get("password"))
        with self.s.connect() as c:
            if c.execute("SELECT 1 FROM staff WHERE email = ?", (email,)).fetchone():
                raise StoreError("A staff member with this e-mail already exists.")
            sid = c.execute("INSERT INTO staff (email, name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                            (email, name, role, generate_password_hash(pw), now())).lastrowid
        self.s.audit(who, "Staff added", f"{email} ({role})")
        return sid

    def update_staff(self, sid, f, me, who):
        st = self.staff_member(sid)
        if not st:
            raise StoreError("Staff member not found.")
        role = f.get("role") if f.get("role") in STAFF_ROLES else st["role"]
        active = 1 if f.get("active") in ("1", "on", 1, True) else 0
        if sid == me and (role != st["role"] or not active):
            raise StoreError("You cannot change your own role or switch yourself off.")
        with self.s.connect() as c:
            c.execute("UPDATE staff SET role = ?, active = ? WHERE id = ?", (role, active, sid))
            if f.get("password"):
                c.execute("UPDATE staff SET password_hash = ? WHERE id = ?",
                          (generate_password_hash(check_password(f.get("password"))), sid))
        self.s.audit(who, "Staff changed", st["email"], f"role {role}, {'active' if active else 'off'}")

    def staff_password(self, sid, old, new, new2):
        st = self.staff_member(sid)
        if not st or not check_password_hash(st["password_hash"], old or ""):
            raise StoreError("Your present password is wrong.")
        check_password(new)
        if new != new2:
            raise StoreError("The two new passwords are not the same.")
        with self.s.connect() as c:
            c.execute("UPDATE staff SET password_hash = ? WHERE id = ?", (generate_password_hash(new), sid))
        self.s.audit(st["email"], "Own password changed", st["email"], staff_id=sid)

    def staff_totp(self, sid, secret, code):
        if secret and not totp_code_check(secret, code):
            raise StoreError("The code is not right. Scan the QR code again and type the 6 digits.")
        st = self.staff_member(sid)
        with self.s.connect() as c:
            c.execute("UPDATE staff SET totp_secret = ? WHERE id = ?", (secret or "", sid))
        self.s.audit(st["email"], "Two-step sign-in " + ("on" if secret else "off"), st["email"], staff_id=sid)

    def finish_two_step(self, table, uid, code):
        """Second step of a sign-in: the password was right before, now check the 6-digit code.
        The password is never put in the page again."""
        if table not in ("users", "staff"):
            raise ValueError(table)
        with self.s.connect() as c:
            row = c.execute(f"SELECT * FROM {table} WHERE id = ?", (uid,)).fetchone()  # nosec B608 - fixed names
        if not row or not row["totp_secret"]:
            raise StoreError("Please sign in again.")
        if not totp_code_check(row["totp_secret"], code):
            raise StoreError("The 6-digit code is not right. Look at your authenticator app again.")
        with self.s.connect() as c:
            c.execute(f"UPDATE {table} SET last_login = ? WHERE id = ?", (now(), uid))  # nosec B608
        return dict(row)

    # ------------------------------------------------------------------ version 1.3: everyone's details, managed fully
    PHONE = re.compile(r"\+?[0-9 ()-]{6,20}")

    def _email_free(self, c, table, email, own_id):
        r = c.execute(f"SELECT id FROM {table} WHERE email = ?", (email,)).fetchone()  # nosec B608 - fixed names
        if r and r["id"] != own_id:
            raise StoreError("This e-mail is already used by another account.")

    def staff_profile(self, sid, f, who, own=False):
        """Name, e-mail, phone, job title, language, notes of a staff member.
        own=True: the person changes his own details, and a new e-mail needs his present password."""
        st = self.staff_member(sid)
        if not st:
            raise StoreError("Staff member not found.")
        name = clean(f.get("name"), "Name", 80)
        email = clean(f.get("email"), "E-mail", 120).lower()
        if not EMAIL.fullmatch(email):
            raise StoreError("Please enter a valid e-mail.")
        phone = clean(f.get("phone"), "Phone", 25, required=False)
        if phone and not self.PHONE.fullmatch(phone):
            raise StoreError("Please type a phone number with digits only, e.g. +250788123456.")
        title = clean(f.get("job_title"), "Job title", 80, required=False)
        lang = f.get("lang") if f.get("lang") in LANGS else st.get("lang", "en")
        notes = clean(f.get("notes"), "Notes", 500, required=False) if "notes" in f else st.get("notes", "")
        if own and email != st["email"] and not check_password_hash(st["password_hash"], f.get("password") or ""):
            raise StoreError("Type your present password to change your e-mail.")
        with self.s.connect() as c:
            self._email_free(c, "staff", email, sid)
            c.execute("UPDATE staff SET name = ?, email = ?, phone = ?, job_title = ?, lang = ?, notes = ? WHERE id = ?",
                      (name, email, phone, title, lang, notes, sid))
        self.s.audit(who, "Own details changed" if own else "Staff details changed", email)

    def staff_photo(self, sid, data, who):
        """A square photo of 256 x 256 pixels kept in the database (no files on the server)."""
        with self.s.connect() as c:
            c.execute("UPDATE staff SET photo = ? WHERE id = ?", (data or "", sid))
        self.s.audit(who, "Photo changed" if data else "Photo removed", f"staff #{sid}")

    def staff_delete(self, sid, me, who):
        st = self.staff_member(sid)
        if not st:
            raise StoreError("Staff member not found.")
        if sid == me:
            raise StoreError("You cannot delete your own staff account.")
        with self.s.connect() as c:
            admins = c.execute("SELECT COUNT(*) FROM staff WHERE role = 'admin' AND active = 1").fetchone()[0]
            if st["role"] == "admin" and admins <= 1:
                raise StoreError("The last administrator cannot be deleted.")
            c.execute("DELETE FROM staff WHERE id = ?", (sid,))
        self.s.audit(who, "Staff deleted", st["email"])

    def staff_reset_2fa(self, sid, who):
        with self.s.connect() as c:
            c.execute("UPDATE staff SET totp_secret = '' WHERE id = ?", (sid,))
        self.s.audit(who, "Two-step sign-in removed", f"staff #{sid}")

    def bump_session(self, table, uid):
        """Signs the person out on every device: old sessions keep an old number and are refused."""
        if table not in ("users", "staff"):
            raise ValueError(table)
        with self.s.connect() as c:
            c.execute(f"UPDATE {table} SET session_ver = session_ver + 1 WHERE id = ?", (uid,))  # nosec B608

    def admin_update_user(self, uid, f, who):
        """The administrator changes a visitor's account (name, e-mail, language, currency, alerts by e-mail, note)."""
        u = self.user(uid)
        if not u:
            raise StoreError("Account not found.")
        name = clean(f.get("name"), "Name", 80)
        email = clean(f.get("email"), "E-mail", 120).lower()
        if not EMAIL.fullmatch(email):
            raise StoreError("Please enter a valid e-mail.")
        from currencies import CURRENCY_LIST
        lang = f.get("lang") if f.get("lang") in LANGS else u["lang"]
        cur = f.get("currency") if f.get("currency") in {x["code"] for x in CURRENCY_LIST} else u["currency"]
        note = clean(f.get("admin_note"), "Note", 500, required=False)
        alerts = 1 if f.get("email_alerts") in ("1", "on") else 0
        with self.s.connect() as c:
            self._email_free(c, "users", email, uid)
            c.execute("UPDATE users SET name = ?, email = ?, lang = ?, currency = ?, admin_note = ?, email_alerts = ? WHERE id = ?",
                      (name, email, lang, cur, note, alerts, uid))
        self.s.audit(who, "Account changed", email)

    def admin_set_password(self, table, uid, password, who):
        check_password(password)
        if table not in ("users", "staff"):
            raise ValueError(table)
        with self.s.connect() as c:
            c.execute(f"UPDATE {table} SET password_hash = ?, session_ver = session_ver + 1 WHERE id = ?",  # nosec B608
                      (generate_password_hash(password), uid))
            if table == "users":                         # version 1.4: an account made with Google & co has one now
                c.execute("UPDATE users SET password_set = 1 WHERE id = ?", (uid,))
        self.s.audit(who, "Password set by the administrator", f"{table} #{uid}")

    def admin_reset_user_2fa(self, uid, who):
        with self.s.connect() as c:
            c.execute("UPDATE users SET totp_secret = '' WHERE id = ?", (uid,))
        self.s.audit(who, "Two-step sign-in removed", f"user #{uid}")

    def admin_delete_user(self, uid, who):
        u = self.user(uid)
        if not u:
            raise StoreError("Account not found.")
        with self.s.connect() as c:
            c.execute("DELETE FROM saved WHERE owner = ?", (owner_of(uid),))
            c.execute("DELETE FROM qr_codes WHERE owner = ?", (owner_of(uid),))
            c.execute("DELETE FROM rate_alerts WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM user_logins WHERE user_id = ?", (uid,))
            c.execute("DELETE FROM users WHERE id = ?", (uid,))
        self.s.audit(who, "Account deleted", u["email"])

    def set_email_alerts(self, uid, on):
        with self.s.connect() as c:
            c.execute("UPDATE users SET email_alerts = ? WHERE id = ?", (1 if on else 0, uid))

    def find_for_reset(self, table, email):
        if table not in ("users", "staff"):
            raise ValueError(table)
        with self.s.connect() as c:
            r = c.execute(f"SELECT * FROM {table} WHERE email = ?", ((email or "").strip().lower(),)).fetchone()  # nosec B608
        return dict(r) if r else None

    def reset_password(self, table, uid, new, new2):
        check_password(new)
        if new != new2:
            raise StoreError("The two new passwords are not the same.")
        if table not in ("users", "staff"):
            raise ValueError(table)
        with self.s.connect() as c:
            c.execute(f"UPDATE {table} SET password_hash = ?, session_ver = session_ver + 1 WHERE id = ?",  # nosec B608
                      (generate_password_hash(new), uid))
            if table == "users":
                c.execute("UPDATE users SET password_set = 1 WHERE id = ?", (uid,))

    def ensure_admin(self, email, password, name="Administrator"):
        """The first administrator (demo data, or ADMIN_EMAIL / ADMIN_PASSWORD online).

        Version 1.5: the secrets are also the way back in. When ADMIN_EMAIL or ADMIN_PASSWORD changes (fly secrets set ...),
        the next start gives that administrator the new password, switches the account on again and signs it out
        everywhere. Only a salted hash of the secrets is kept, so an unchanged secret never overwrites a password that
        the administrator chose later in the back office. Returns "created", "reset" or "".
        """
        email = (email or "").strip().lower()
        if not email or not password:
            return ""
        with self.s.connect() as c:
            if not c.execute("SELECT COUNT(*) FROM staff").fetchone()[0]:
                c.execute("INSERT INTO staff (email, name, role, password_hash, created_at) VALUES (?, ?, 'admin', ?, ?)",
                          (email, name, generate_password_hash(password), now()))
                done = "created"
            else:
                seen = c.execute("SELECT value FROM settings WHERE key = 'admin.secret_fp'").fetchone()
                if seen and check_password_hash(seen["value"], email + "\n" + password):
                    return ""
                if seen is None and c.execute("SELECT COUNT(*) FROM staff WHERE email = ? AND role = 'admin' AND active = 1",
                                              (email,)).fetchone()[0] and self._password_is(c, email, password):
                    done = "same"                       # first start of 1.5: the secret is already the password
                else:
                    st = c.execute("SELECT id FROM staff WHERE email = ?", (email,)).fetchone()
                    if st:
                        c.execute("UPDATE staff SET password_hash = ?, role = 'admin', active = 1, "
                                  "session_ver = session_ver + 1 WHERE id = ?", (generate_password_hash(password), st["id"]))
                    else:
                        c.execute("INSERT INTO staff (email, name, role, password_hash, created_at) VALUES (?, ?, 'admin', ?, ?)",
                                  (email, name, generate_password_hash(password), now()))
                    done = "reset"
            c.execute("DELETE FROM settings WHERE key = 'admin.secret_fp'")
            c.execute("INSERT INTO settings (key, value) VALUES ('admin.secret_fp', ?)",
                      (generate_password_hash(email + "\n" + password),))
        if done == "reset":
            self.s.audit("server", "Administrator password set from the ADMIN_PASSWORD secret", email)
        return "" if done == "same" else done

    @staticmethod
    def _password_is(c, email, password):
        r = c.execute("SELECT password_hash FROM staff WHERE email = ?", (email,)).fetchone()
        return bool(r and check_password_hash(r["password_hash"], password))


def new_totp_secret():
    return new_secret(20)


def totp_code_check(secret, code):
    """True when the 6-digit code of the authenticator app is right (one step of clock drift allowed)."""
    try:
        return totp_verify({"secret": secret, "code": code})["valid"]
    except GenError:
        return False


def random_token():
    return secrets.token_hex(16)
