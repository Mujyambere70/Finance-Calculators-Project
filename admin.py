"""
admin.py - the back office of CalcWise (new in version 2): the staff manage the website without code.

Two roles:
  editor  - website texts, pages, FAQ, notices, calculator labels / help / default values / titles,
            hiding a calculator, tax tables, quick currency pairs, translations, contact messages,
            exchange-rate status, usage numbers
  admin   - everything above, plus visitor accounts, staff, backups, the audit log and server errors

Every change is written in the audit log, and texts, pages, FAQ and tax tables keep a history, so an
old version can be restored with one click.
"""

import json
from datetime import datetime
from functools import wraps

import segno
from flask import Response, abort, flash, g, redirect, render_template, request, session, url_for

from accounts import new_totp_secret
from forms import CALC_ATTRS, CURRENCY_INFO, EDITABLE_ATTRS
from generators import totp_state
from i18n import T
from rates import RatesUnavailable, source_names
from store import LANGS, NOTICE_STYLES, STAFF_ROLES, TEXTS, StoreError, now

BACKUP_TABLES = ("site_texts", "pages", "faqs", "notices", "calc_settings", "tax_tables", "content_tr")
MENU = [  # (endpoint, label, admin only)
    ("admin_home", "Dashboard", False), ("admin_texts", "Website texts", False), ("admin_pages", "Pages", False),
    ("admin_faq", "FAQ", False), ("admin_notices", "Notices", False), ("admin_calcs", "Calculators", False),
    ("admin_taxes", "Tax tables", False), ("admin_messages", "Messages", False), ("admin_rates", "Exchange rates", False),
    ("admin_usage", "Usage", False), ("admin_users", "Accounts", True), ("admin_staff", "Staff", True),
    ("admin_backup", "Backup", True), ("admin_audit", "Audit log", True),
]


def register(app, store, acc, fx, calcs):

    def me():
        if "staff" not in g:
            sid = session.get("staff_id")
            g.staff = acc.staff_member(sid) if sid else None
            if g.staff and not g.staff["active"]:
                session.pop("staff_id", None)
                g.staff = None
        return g.staff

    def who():
        return me()["email"]

    def staff_only(admin=False):
        def deco(fn):
            @wraps(fn)
            def wrapper(*a, **k):
                st = me()
                if not st:
                    return redirect(url_for("admin_login", next=request.path))
                if admin and st["role"] != "admin":
                    abort(403)
                return fn(*a, **k)
            return wrapper
        return deco

    def view(template, **kw):
        st = me()
        menu = [(e, label) for e, label, only in MENU if not only or st["role"] == "admin"]
        new_msgs = sum(1 for m in store.messages("New"))
        alias = {"admin_page": "admin_pages", "admin_faq_edit": "admin_faq", "admin_calc": "admin_calcs", "admin_tax": "admin_taxes"}
        return render_template("admin/" + template, STAFF=st, MENU=menu, ACTIVE=alias.get(request.endpoint, request.endpoint), ROLES=STAFF_ROLES, NEW_MSGS=new_msgs,
                               ALANGS={k: v for k, v in LANGS.items() if k != "en"}, **kw)

    def done(text, endpoint, **kw):
        flash(T(text), "success")
        return redirect(url_for(endpoint, **kw))

    # ---------------------------------------------------------------- sign in
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            ip = (request.headers.get("Fly-Client-IP") or request.remote_addr or "?")
            if not store.rate_ok("staff-login:" + ip, 10, 600):
                flash(T("Too many sign-in attempts from this network. Please wait 10 minutes."), "error")
                return render_template("admin/login.html", need_code=False, email=""), 429
            email = request.form.get("email", "")
            pending = session.get("pending_staff")
            try:
                if request.form.get("code") and pending and datetime.now().timestamp() - pending["t"] < 300:
                    st = acc.finish_two_step("staff", pending["sid"], request.form.get("code"))
                else:
                    st, need = acc.staff_login(email, request.form.get("password"))
                    if need:
                        session["pending_staff"] = {"sid": st["id"], "t": datetime.now().timestamp()}
                        return render_template("admin/login.html", need_code=True, email="")
            except StoreError as e:
                store.audit(email[:120] or "?", "Failed staff sign-in", ip)
                flash(T(str(e)), "error")
                return render_template("admin/login.html", need_code=bool(request.form.get("code") and pending), email=email), 400
            if not st["active"]:
                flash(T("This staff account is switched off."), "error")
                return redirect(url_for("admin_login"))
            keep = {k: session[k] for k in ("lang", "uid") if k in session}
            session.clear()
            session.update(keep)
            session["staff_id"] = st["id"]
            session["csrf"] = __import__("secrets").token_hex(16)
            store.audit(st["email"], "Signed in", "", "", st["id"])
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/admin") else url_for("admin_home"))
        return render_template("admin/login.html", need_code=False, email="")

    @app.route("/admin/logout", methods=["POST"])
    def admin_logout():
        session.pop("staff_id", None)
        flash(T("You are signed out of the back office."), "success")
        return redirect(url_for("admin_login"))

    @app.route("/admin/me", methods=["GET", "POST"])
    @staff_only()
    def admin_me():
        st = me()
        if request.method == "POST":
            try:
                a = request.form.get("action")
                if a == "password":
                    acc.staff_password(st["id"], request.form.get("old"), request.form.get("new"), request.form.get("new2"))
                    flash(T("Your password was changed."), "success")
                elif a == "totp_on":
                    acc.staff_totp(st["id"], session.get("staff_totp", ""), request.form.get("code"))
                    session.pop("staff_totp", None)
                    flash(T("Two-step sign-in is on."), "success")
                elif a == "totp_off":
                    acc.staff_totp(st["id"], "", "")
                    flash(T("Two-step sign-in is off."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_me"))
        totp = None
        if not st["totp_secret"]:
            session["staff_totp"] = session.get("staff_totp") or new_totp_secret()
            totp = totp_state({"secret": session["staff_totp"], "issuer": "CalcWise staff", "account": st["email"]})
            totp["svg"] = segno.make(totp["uri"], error="m").svg_inline(scale=4, border=2)
        return view("me.html", totp=totp)

    # ---------------------------------------------------------------- dashboard
    @app.route("/admin")
    @staff_only()
    def admin_home():
        use = store.usage(30)
        with store.connect() as c:
            counts = {"users": c.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                      "saved": c.execute("SELECT COUNT(*) FROM saved").fetchone()[0],
                      "alerts": c.execute("SELECT COUNT(*) FROM rate_alerts").fetchone()[0],
                      "pages": c.execute("SELECT COUNT(*) FROM pages").fetchone()[0],
                      "faqs": c.execute("SELECT COUNT(*) FROM faqs").fetchone()[0]}
        cached, fetched = fx._load("latest")
        rates = {"ok": bool(cached), "age": (datetime.now().timestamp() - fetched) / 3600 if cached else None,
                 "source": source_names(cached)}
        return view("home.html", use=use, counts=counts, rates=rates, messages=store.messages("New")[:5],
                    audit=store.audit_log(8), errors=store.errors(5) if me()["role"] == "admin" else [],
                    calcs=calcs())

    # ---------------------------------------------------------------- short texts
    @app.route("/admin/texts", methods=["GET", "POST"])
    @staff_only()
    def admin_texts():
        if request.method == "POST":
            try:
                values = {k: request.form.get(k, "") for k in list(TEXTS) + ["default_currency", "quick_pairs"]
                          if k in request.form}
                n = store.save_texts(values, who())
                for lang in LANGS:
                    if lang == "en":
                        continue
                    for k in TEXTS:
                        name = f"tr_{lang}_{k}"
                        if name in request.form and request.form[name].strip() != (store.translations("text", k).get(lang, {}).get("value", "")):
                            store.save_translation("text", k, lang, {"value": request.form[name]}, who())
                            n += 1
            except StoreError as e:
                flash(T(str(e)), "error")
                return redirect(url_for("admin_texts"))
            return done("{0} change(s) saved.".replace("{0}", str(n)), "admin_texts")
        values = store.texts()
        tr = {k: store.translations("text", k) for k in TEXTS}
        groups = {}
        for k, (group, label, _) in TEXTS.items():
            groups.setdefault(group, []).append((k, label))
        hist = {k: store.history("text", k, 5) for k in TEXTS}
        return view("texts.html", values=values, groups=groups, tr=tr, hist=hist, INFO=CURRENCY_INFO)

    # ---------------------------------------------------------------- pages
    @app.route("/admin/pages")
    @staff_only()
    def admin_pages():
        return view("pages.html", pages=store.pages())

    @app.route("/admin/pages/new", methods=["GET", "POST"])
    @app.route("/admin/pages/<slug>", methods=["GET", "POST"])
    @staff_only()
    def admin_page(slug=None):
        new = slug is None
        if request.method == "POST":
            action = request.form.get("action", "save")
            try:
                if action == "delete" and not new:
                    store.delete_page(slug, who())
                    return done("Page deleted.", "admin_pages")
                if action == "translate" and not new:
                    store.save_translation("page", slug, request.form.get("lang"),
                                           {"title": request.form.get("title", ""), "body": request.form.get("body", "")}, who())
                    return done("Translation saved.", "admin_page", slug=slug)
                saved = store.save_page(request.form.get("slug") if new else slug, request.form, who(), new=new)
                return done("Page saved.", "admin_page", slug=saved)
            except StoreError as e:
                flash(T(str(e)), "error")
                if new:
                    return view("page_edit.html", page=dict(request.form), new=True, tr={}, hist=[]), 400
                return redirect(url_for("admin_page", slug=slug))
        if new:
            return view("page_edit.html", page={"visible": 1, "in_footer": 1}, new=True, tr={}, hist=[])
        p = store.page(slug)
        if not p:
            abort(404)
        return view("page_edit.html", page=p, new=False, tr=store.translations("page", slug), hist=store.history("page", slug))

    # ---------------------------------------------------------------- FAQ
    @app.route("/admin/faq")
    @staff_only()
    def admin_faq():
        return view("faq.html", items=store.faqs("en", False))

    @app.route("/admin/faq/new", methods=["GET", "POST"])
    @app.route("/admin/faq/<int:fid>", methods=["GET", "POST"])
    @staff_only()
    def admin_faq_edit(fid=None):
        if request.method == "POST":
            action = request.form.get("action", "save")
            try:
                if action == "delete" and fid:
                    store.delete_faq(fid, who())
                    return done("Question deleted.", "admin_faq")
                if action == "translate" and fid:
                    store.save_translation("faq", fid, request.form.get("lang"),
                                           {"question": request.form.get("question", ""), "answer": request.form.get("answer", "")}, who())
                    return done("Translation saved.", "admin_faq_edit", fid=fid)
                new_id = store.save_faq(fid, request.form, who())
                return done("Question saved.", "admin_faq_edit", fid=new_id or fid)
            except StoreError as e:
                flash(T(str(e)), "error")
                return view("faq_edit.html", item=dict(request.form, id=fid), tr={}, hist=[]), 400
        item = store.faq(fid) if fid else {"visible": 1, "topic": "General", "position": len(store.faqs("en", False)) + 1}
        if item is None:
            abort(404)
        return view("faq_edit.html", item=item, tr=store.translations("faq", fid) if fid else {},
                    hist=store.history("faq", fid) if fid else [])

    # ---------------------------------------------------------------- notices
    @app.route("/admin/notices", methods=["GET", "POST"])
    @staff_only()
    def admin_notices():
        if request.method == "POST":
            action = request.form.get("action", "save")
            nid = int(request.form.get("id") or 0) or None
            try:
                if action == "delete" and nid:
                    store.delete_notice(nid, who())
                    return done("Notice deleted.", "admin_notices")
                if action == "translate" and nid:
                    store.save_translation("notice", nid, request.form.get("lang"),
                                           {"title": request.form.get("title", ""), "body": request.form.get("body", "")}, who())
                    return done("Translation saved.", "admin_notices")
                store.save_notice(nid, request.form, who())
                return done("Notice saved.", "admin_notices")
            except StoreError as e:
                flash(T(str(e)), "error")
                return redirect(url_for("admin_notices"))
        items = store.notices("en", False)
        tr = {n["id"]: store.translations("notice", n["id"]) for n in items}
        return view("notices.html", items=items, tr=tr, STYLES=NOTICE_STYLES)

    # ---------------------------------------------------------------- calculators
    @app.route("/admin/calculators")
    @staff_only()
    def admin_calcs():
        settings = store.calc_settings()
        use = store.usage(30)["by_kind"]
        return view("calcs.html", calcs=calcs(), changed={k: sum(len(v) for v in s.values()) for k, s in settings.items()}, use=use)

    @app.route("/admin/calculators/<kind>", methods=["GET", "POST"])
    @staff_only()
    def admin_calc(kind):
        from forms import CALCS
        if kind not in CALCS:
            abort(404)
        base = CALCS[kind]
        if request.method == "POST":
            values = {}
            for attr in CALC_ATTRS:
                if attr == "hidden":
                    values[("", "hidden")] = "1" if request.form.get("hidden") else ""
                else:
                    v = request.form.get("c_" + attr, "").strip()
                    values[("", attr)] = "" if v == base.get(attr, "") else v
            for f in base["fields"]:
                for attr in EDITABLE_ATTRS:
                    key = f"f_{f['name']}_{attr}"
                    if key in request.form:
                        v = request.form[key].strip()
                        if attr == "default" and v and f.get("type") in ("money", "percent", "number", "int"):
                            try:
                                float(v.replace(",", ""))
                            except ValueError:
                                flash(T("The default value of '{0}' must be a number.", f["label"]), "error")
                                return redirect(url_for("admin_calc", kind=kind))
                        if attr == "default" and v and f.get("options") and v not in [o[0] for o in f["options"]]:
                            flash(T("The default value of '{0}' must be one of the choices.", f["label"]), "error")
                            return redirect(url_for("admin_calc", kind=kind))
                        values[(f["name"], attr)] = "" if v == str(f.get(attr, "")) else v
            if request.form.get("reset"):
                values = {k: "" for k in values}
            n = store.save_calc_settings(kind, values, who())
            return done("{0} change(s) saved.".replace("{0}", str(n)), "admin_calc", kind=kind)
        return view("calc_edit.html", kind=kind, base=base, now_calc=calcs()[kind])

    # ---------------------------------------------------------------- tax tables
    @app.route("/admin/taxes")
    @staff_only()
    def admin_taxes():
        return view("taxes.html", tables=store.tax_tables())

    @app.route("/admin/taxes/<country>", methods=["GET", "POST"])
    @staff_only()
    def admin_tax(country):
        tables = store.tax_tables()
        if country not in tables:
            abort(404)
        if request.method == "POST":
            try:
                store.save_tax(country, request.form, who())
            except StoreError as e:
                flash(T(str(e)), "error")
                return view("tax_edit.html", t=tables[country], form=request.form, hist=store.history("tax", country)), 400
            return done("Tax table saved. The calculator uses it now.", "admin_tax", country=country)
        t = tables[country]
        form = {"bands": bands_text(t["bands"]), "contributions": "\n".join(f"{n}; {a}; {b}" for n, a, b in t["contributions"]),
                "valid_from": t["valid_from"], "source": t["source"], "notes": t["notes"], "name": t["name"]}
        return view("tax_edit.html", t=t, form=form, hist=store.history("tax", country))

    @app.route("/admin/history/<int:hid>/restore", methods=["POST"])
    @staff_only()
    def admin_restore(hid):
        try:
            kind, ref = store.restore(hid, who())
        except StoreError as e:
            flash(T(str(e)), "error")
            return redirect(request.referrer or url_for("admin_home"))
        flash(T("The old version was restored."), "success")
        target = {"text": url_for("admin_texts"), "page": url_for("admin_page", slug=ref),
                  "faq": url_for("admin_faq_edit", fid=int(ref)) if kind == "faq" else "", "tax": url_for("admin_tax", country=ref)}
        return redirect(target.get(kind) or url_for("admin_home"))

    # ---------------------------------------------------------------- messages
    @app.route("/admin/messages", methods=["GET", "POST"])
    @staff_only()
    def admin_messages():
        if request.method == "POST":
            try:
                store.update_message(int(request.form.get("id", 0)), request.form.get("status"), request.form.get("note"), who())
            except StoreError as e:
                flash(T(str(e)), "error")
            else:
                flash(T("Message updated."), "success")
            return redirect(url_for("admin_messages", status=request.args.get("status", "")))
        status = request.args.get("status", "")
        return view("messages.html", items=store.messages(status if status in ("New", "Answered", "Closed") else ""), status=status)

    # ---------------------------------------------------------------- exchange rates
    @app.route("/admin/rates", methods=["GET", "POST"])
    @staff_only()
    def admin_rates():
        if request.method == "POST":
            try:
                data = fx.latest(force=True)
                store.audit(who(), "Exchange rates refreshed", source_names(data))
                flash(T("Rates refreshed from {0}.", source_names(data) or "?"), "success")
            except RatesUnavailable as e:
                flash(T("No source answered: {0}", str(e)[:150]), "error")
            return redirect(url_for("admin_rates"))
        cached, fetched = fx._load("latest")
        with store.connect() as c:
            alerts = [dict(r) for r in c.execute("SELECT src, dst, direction, target, triggered_at, last_rate FROM rate_alerts ORDER BY id DESC LIMIT 50")]
        import os
        return view("rates.html", cached=cached, source=source_names(cached), fetched=datetime.fromtimestamp(fetched).strftime("%Y-%m-%d %H:%M") if cached else "",
                    pairs=store.quick_pairs(), alerts=alerts, paid=bool(os.environ.get("OXR_APP_ID")))

    # ---------------------------------------------------------------- usage
    @app.route("/admin/usage")
    @staff_only()
    def admin_usage():
        try:
            days = min(max(int(request.args.get("days", 30)), 7), 365)
        except ValueError:
            days = 30
        use = store.usage(days)
        top = max(use["by_day"].values()) if use["by_day"] else 1
        return view("usage.html", use=use, days=days, top=top, calcs=calcs())

    # ---------------------------------------------------------------- accounts of visitors (admin)
    @app.route("/admin/users", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_users():
        if request.method == "POST":
            try:
                acc.set_disabled(int(request.form.get("id", 0)), request.form.get("disabled") == "1", who())
                flash(T("Account updated."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_users", q=request.args.get("q", "")))
        q = request.args.get("q", "").strip()[:60]
        return view("users.html", users=acc.users(q), q=q)

    # ---------------------------------------------------------------- staff (admin)
    @app.route("/admin/staff", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_staff():
        if request.method == "POST":
            try:
                if request.form.get("action") == "add":
                    acc.add_staff(request.form, who())
                    flash(T("Staff member added."), "success")
                else:
                    acc.update_staff(int(request.form.get("id", 0)), request.form, me()["id"], who())
                    flash(T("Staff member updated."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_staff"))
        return view("staff.html", staff=acc.staff())

    # ---------------------------------------------------------------- backup (admin)
    @app.route("/admin/backup", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_backup():
        if request.method == "POST":
            f = request.files.get("file")
            try:
                data = json.loads(f.read().decode("utf-8")) if f else None
            except (ValueError, UnicodeDecodeError):
                data = None
            if not isinstance(data, dict) or data.get("app") != "CalcWise" or not isinstance(data.get("tables"), dict):
                flash(T("This is not a CalcWise backup file."), "error")
                return redirect(url_for("admin_backup"))
            try:
                n = restore_backup(data["tables"])
            except (KeyError, TypeError, ValueError) as e:
                flash(T("The backup could not be read: {0}", str(e)[:120]), "error")
                return redirect(url_for("admin_backup"))
            store._cache.clear()
            store.audit(who(), "Content restored from a backup", f.filename or "", f"{n} rows")
            return done("Backup restored: {0} rows.".replace("{0}", str(n)), "admin_backup")
        with store.connect() as c:
            counts = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in BACKUP_TABLES}  # nosec B608 - fixed names
        return view("backup.html", counts=counts)

    @app.route("/admin/backup.json")
    @staff_only(admin=True)
    def admin_backup_download():
        tables = {}
        with store.connect() as c:
            for t in BACKUP_TABLES:
                tables[t] = [dict(r) for r in c.execute(f"SELECT * FROM {t}")]  # nosec B608 - fixed names
        store.audit(who(), "Backup downloaded")
        body = json.dumps({"app": "CalcWise", "version": 2, "made": now(), "tables": tables}, ensure_ascii=False, indent=1)
        resp = Response(body, mimetype="application/json")
        resp.headers["Content-Disposition"] = f"attachment; filename=calcwise-content-{datetime.now():%Y-%m-%d}.json"
        return resp

    def restore_backup(tables):
        """Replace the website content with the backup (accounts and saved calculations are not touched)."""
        cols = {"site_texts": ("key", "value", "updated_at"),
                "pages": ("slug", "title", "body", "visible", "in_footer", "updated_at"),
                "faqs": ("question", "answer", "topic", "position", "visible", "updated_at"),
                "notices": ("title", "body", "style", "starts", "ends", "visible", "updated_at"),
                "calc_settings": ("kind", "field", "attr", "value", "updated_at"),
                "tax_tables": ("country", "name", "period", "currency", "bands", "contributions", "valid_from", "source",
                               "notes", "updated_at"),
                "content_tr": ("kind", "ref", "field", "lang", "value")}
        n = 0
        with store.connect() as c:
            for t, names in cols.items():
                rows = tables.get(t)
                if rows is None:
                    continue
                if not isinstance(rows, list):
                    raise ValueError(f"{t} is not a list")
                c.execute(f"DELETE FROM {t}")  # nosec B608 - fixed names
                for r in rows:
                    c.execute(f"INSERT INTO {t} ({', '.join(names)}) VALUES ({', '.join('?' for _ in names)})",  # nosec B608
                              tuple(r.get(k, "") if not isinstance(r.get(k), (dict, list)) else json.dumps(r[k]) for k in names))
                    n += 1
        return n

    # ---------------------------------------------------------------- audit and errors (admin)
    @app.route("/admin/audit")
    @staff_only(admin=True)
    def admin_audit():
        return view("audit.html", rows=store.audit_log(300), errors=store.errors(50))


def bands_text(bands):
    """[[60000, 0], [100000, 10], [None, 30]] -> lines '60000 0' ... 'above 30' for the editor."""
    num = lambda v: int(v) if float(v).is_integer() else v
    return "\n".join(f"{'above' if up is None else num(up)} {num(rate)}" for up, rate in bands)
