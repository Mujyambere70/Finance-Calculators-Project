"""
social.py - CalcWise version 1.4: sign in or make an account with Google, Microsoft, Apple, Facebook, Yandex or GitHub.

  /auth/<provider>             sends the browser to the provider (a random state, a nonce and PKCE are kept in the session)
  /auth/<provider>/callback    the provider sends the person back here; sso.py checks the answer
  /auth/complete               a new person: name and language, then the account is made (no password needed)
  /account/sign-in             the sign-in methods of an account: link or remove a provider, choose a first password

Rules
  * A button is shown only when the keys of that provider are set as server secrets (see sso.py).
  * A known provider account signs in at once. Two-step sign-in, when it is on, is still asked.
  * An existing CalcWise account is linked only when the provider says that it checked the e-mail; the owner gets an
    e-mail about it. An e-mail that the provider did not check never links to anybody.
  * An account made with a provider has no password (password_set = 0). The person can choose one later; until then
    the last way in can not be removed.
"""

import os
import secrets
import time

from flask import abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

import i18n
import mailer
import sso
from accounts import check_password
from i18n import T
from store import LANGS, StoreError, now


class Social:
    def __init__(self, store, env=None):
        self.s = store
        self.env = env if env is not None else os.environ
        self.http = None                       # tests put a fake HTTP opener here

    # ------------------------------------------------------------------ providers
    def providers(self):
        return sso.enabled(self.env)

    def config(self, provider):
        cfg = sso.config(self.env, provider)
        if not cfg:
            raise StoreError("This way of signing in is not switched on.")
        return cfg

    def finish(self, provider, saved, args, redirect_uri):
        try:
            return sso.finish(self.config(provider), saved, args, redirect_uri, self.http)
        except sso.SignInError as e:
            raise StoreError(str(e))
        except OSError:
            raise StoreError("The sign-in service cannot be reached right now. Please try again.")

    # ------------------------------------------------------------------ who is it?
    def resolve(self, provider, who):
        """("user", id) for a known provider account; ("link", id) when the provider checked the e-mail of an existing
        account (it is linked now and the owner gets an e-mail); ("new", None) otherwise."""
        with self.s.connect() as c:
            r = c.execute("SELECT user_id FROM user_logins WHERE provider = ? AND subject = ?",
                          (provider, who["subject"])).fetchone()
            if r:
                c.execute("UPDATE user_logins SET last_used = ?, email = ? WHERE provider = ? AND subject = ?",
                          (now(), who.get("email", "")[:120], provider, who["subject"]))
                return "user", r["user_id"]
            if who.get("verified") and who.get("email"):
                u = c.execute("SELECT id, email, lang FROM users WHERE email = ?", (who["email"].lower(),)).fetchone()
                if u:
                    self._add(c, u["id"], provider, who)
                    linked = dict(u)
                else:
                    linked = None
            else:
                linked = None
        if linked:
            self._tell_owner(linked, provider)
            return "link", linked["id"]
        return "new", None

    def _add(self, c, user_id, provider, who):
        c.execute("INSERT INTO user_logins (user_id, provider, subject, email, name, created_at, last_used) "
                  "VALUES (?, ?, ?, ?, ?, ?, ?)", (user_id, provider, who["subject"], who.get("email", "")[:120],
                                                   who.get("name", "")[:80], now(), now()))

    def _tell_owner(self, user, provider):
        name, lang = sso.PROVIDERS[provider]["name"], user.get("lang") or "en"
        subject = i18n.translate_text("{0} was linked to your CalcWise account", lang).replace("{0}", name)
        body = i18n.translate_text("You can now sign in with {0}. If this was not you, open My account, remove {0} "
                                   "under Sign-in methods and change your password.", lang).replace("{0}", name)
        mailer.send(self.s, user["email"], subject, body, "signin")

    def link(self, user_id, provider, who):
        with self.s.connect() as c:
            r = c.execute("SELECT user_id FROM user_logins WHERE provider = ? AND subject = ?",
                          (provider, who["subject"])).fetchone()
            if r and r["user_id"] != user_id:
                raise StoreError("This {0} account is already used by another CalcWise account.".replace(
                    "{0}", sso.PROVIDERS[provider]["name"]))
            if r:
                return False
            self._add(c, user_id, provider, who)
        return True

    def register(self, provider, who, name="", lang="en"):
        """A new account from a provider. It gets a random password that nobody knows (password_set = 0)."""
        if not who or not who.get("subject"):
            raise StoreError("Please start the sign-in again.")
        email = (who.get("email") or "").lower()
        if not email:
            raise StoreError("{0} did not give an e-mail address. Please make the account with your e-mail."
                             .replace("{0}", sso.PROVIDERS[provider]["name"]))
        name = (name or who.get("name") or email.split("@")[0]).strip()[:80]
        if not name:
            raise StoreError("Please write your name.")
        lang = lang if lang in LANGS else "en"
        with self.s.connect() as c:
            if c.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
                raise StoreError("An account with this e-mail already exists. Please sign in with your password, "
                                 "then link {0} under My account.".replace("{0}", sso.PROVIDERS[provider]["name"]))
            uid = c.execute("INSERT INTO users (email, name, password_hash, lang, created_at, password_set) "
                            "VALUES (?, ?, ?, ?, ?, 0)", (email, name, generate_password_hash(secrets.token_urlsafe(32)),
                                                          lang, now())).lastrowid
            self._add(c, uid, provider, who)
        return uid

    # ------------------------------------------------------------------ the account page
    def methods(self, user_id):
        with self.s.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT id, provider, email, created_at, last_used FROM user_logins "
                                               "WHERE user_id = ? ORDER BY id", (user_id,))]
            u = c.execute("SELECT password_set FROM users WHERE id = ?", (user_id,)).fetchone()
            keys = c.execute("SELECT COUNT(*) FROM user_passkeys WHERE user_id = ?", (user_id,)).fetchone()[0]
        for r in rows:
            r["name"] = sso.PROVIDERS.get(r["provider"], {}).get("name", r["provider"])
        return {"logins": rows, "password": bool(u and u["password_set"]), "passkeys": keys}

    def unlink(self, user_id, login_id):
        m = self.methods(user_id)
        if not any(r["id"] == int(login_id) for r in m["logins"]):
            raise StoreError("This sign-in method is not yours.")
        if not m["password"] and len(m["logins"]) <= 1 and not m["passkeys"]:      # version 1.5: a passkey is a way in too
            raise StoreError("Choose a password first, so you can still sign in.")
        with self.s.connect() as c:
            c.execute("DELETE FROM user_logins WHERE id = ? AND user_id = ?", (int(login_id), user_id))

    def first_password(self, user_id, password, password2):
        if self.methods(user_id)["password"]:
            raise StoreError("Your account already has a password. Use Change the password.")
        pw = check_password(password)
        if pw != password2:
            raise StoreError("The two passwords are not the same.")
        with self.s.connect() as c:
            c.execute("UPDATE users SET password_hash = ?, password_set = 1 WHERE id = ?", (generate_password_hash(pw), user_id))


def register(app, store, acc, limited, current_user, login_required):
    social = Social(store)
    app.social = social

    @app.context_processor
    def sso_buttons():
        return {"SSO": social.providers}

    def base_url():
        """The public address. Behind Fly.io the app itself is reached over http, but the providers need https."""
        site = os.environ.get("SITE_URL", "").rstrip("/")
        if site:
            return site
        root = request.host_url.rstrip("/")
        if os.environ.get("FLY_APP_NAME") and root.startswith("http://"):
            root = "https://" + root[len("http://"):]
        return root

    def redirect_uri(provider):
        return base_url() + url_for("auth_callback", provider=provider)

    @app.route("/auth/<provider>")
    def auth_start(provider):
        if provider not in sso.PROVIDERS:
            abort(404)
        if limited("login"):
            flash(T("Too many sign-in attempts from this network. Please wait 10 minutes."), "error")
            return redirect(url_for("login"))
        try:
            cfg = social.config(provider)
        except StoreError as e:
            flash(T(str(e)), "error")
            return redirect(url_for("login"))
        url, saved = sso.start(cfg, redirect_uri(provider))
        saved["link"] = bool(current_user() and request.args.get("link"))
        nxt = request.args.get("next", "")
        saved["next"] = nxt if nxt.startswith("/") and not nxt.startswith("//") else ""
        session["sso"] = saved
        return redirect(url)

    @app.route("/auth/<provider>/callback", methods=["GET", "POST"])
    def auth_callback(provider):
        if provider not in sso.PROVIDERS:
            abort(404)
        if request.method == "POST":
            # Apple sends the answer with a POST from its own site. The session cookie (SameSite=Lax) does not come with
            # it, so the answer goes on as a normal GET of this site, where the session and its state are known.
            keep = {k: request.form[k] for k in ("code", "state", "user", "error") if k in request.form}
            return redirect(url_for("auth_callback", provider=provider, **keep), code=303)
        saved = session.pop("sso", None)
        try:
            who = social.finish(provider, saved, request.args, redirect_uri(provider))
        except StoreError as e:
            store.audit("visitor", "Sign-in failed", provider, str(e)[:120])
            flash(T(str(e)), "error")
            return redirect(url_for("account", _anchor="sign-in") if saved and saved.get("link") and current_user()
                            else url_for("login"))
        name = sso.PROVIDERS[provider]["name"]
        user = current_user()
        if saved.get("link") and user:
            try:
                if social.link(user["id"], provider, who):
                    flash(T("{0} is linked. You can now sign in with it.", name), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("account", _anchor="sign-in"))
        kind, uid = social.resolve(provider, who)
        if kind == "new":
            if not store.site("registration_open"):
                flash(T("New accounts are closed for now. You can still use every calculator."), "error")
                return redirect(url_for("login"))
            session["sso_new"] = {"provider": provider, "who": who, "at": time.time(), "next": saved.get("next", "")}
            return redirect(url_for("auth_complete"))
        if kind == "link":
            flash(T("{0} is now linked to your account (the e-mail is the same).", name), "info")
        return finish_login(acc.user(uid), saved.get("next", ""))

    def finish_login(user, nxt=""):
        if not user or user["disabled"]:
            flash(T("This account is switched off. Please write to us with the contact form."), "error")
            return redirect(url_for("login"))
        if user["totp_secret"]:                               # two-step sign-in is still asked
            session["pending_login"] = {"uid": user["id"], "t": time.time()}
            return render_template("login.html", need_code=True, email="")
        start_session(user)
        flash(T("Welcome back, {0}!", user["name"]), "success")
        return redirect(nxt or url_for("saved_list"))

    def start_session(user):
        moved = acc.adopt(user["id"], g.owner_cookie)
        lang = session.get("lang")
        session.clear()
        session["uid"], session["csrf"] = user["id"], secrets.token_hex(16)
        session["uv"] = user.get("session_ver", 1)
        if lang:
            session["lang"] = lang
        with store.connect() as c:
            c.execute("UPDATE users SET last_login = ? WHERE id = ?", (now(), user["id"]))
        return moved

    app.base_url, app.start_session, app.finish_login = base_url, start_session, finish_login   # used by v15.py (passkeys)

    @app.route("/auth/complete", methods=["GET", "POST"])
    def auth_complete():
        data = session.get("sso_new")
        if not data or time.time() - data.get("at", 0) > 900:
            session.pop("sso_new", None)
            flash(T("Please start the sign-in again."), "info")
            return redirect(url_for("login"))
        who, provider = data["who"], data["provider"]
        pname = sso.PROVIDERS[provider]["name"]
        form = request.form if request.method == "POST" else {"name": who.get("name", ""), "lang": g.lang}
        if request.method == "POST":
            if limited("register"):
                flash(T("Too many new accounts from this network. Please try again later."), "error")
                return render_template("auth_complete.html", form=form, who=who, provider=pname), 429
            try:
                if request.form.get("agree") != "1":
                    raise StoreError("Please accept the privacy page to make an account.")
                uid = social.register(provider, who, request.form.get("name", ""), request.form.get("lang", g.lang))
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("auth_complete.html", form=form, who=who, provider=pname), 400
            session.pop("sso_new", None)
            store.audit("visitor", "Signed up", f"user {uid}", f"with {pname}")
            moved = start_session(acc.user(uid))
            flash(T("Welcome! Your account is ready.") + (" " + T("{0} saved calculation(s) moved into it.", moved) if moved else ""),
                  "success")
            return redirect(data.get("next") or url_for("account"))
        return render_template("auth_complete.html", form=form, who=who, provider=pname)

    @app.route("/account/sign-in", methods=["POST"])
    def account_sign_in():
        need = login_required()
        if need:
            return need
        uid = current_user()["id"]
        f = request.form
        try:
            if f.get("action") == "unlink":
                social.unlink(uid, int(f.get("id") or 0))
                flash(T("The sign-in method was removed."), "success")
            elif f.get("action") == "first_password":
                social.first_password(uid, f.get("password", ""), f.get("password2", ""))
                flash(T("Your password is saved. You can now also sign in with your e-mail."), "success")
        except (StoreError, ValueError) as e:
            flash(T(str(e)), "error")
        return redirect(url_for("account", _anchor="sign-in"))

    return social
