"""
admin.py - the back office of CalcWise (new in version 1.2): the staff manage the website without code.

Two roles:
  editor  - website texts, pages, FAQ, notices, calculator labels / help / default values / titles,
            hiding a calculator, tax tables, quick currency pairs, translations, contact messages,
            exchange-rate status, usage numbers
  admin   - everything above, plus visitor accounts, staff, site settings, e-mails, saved data, backups,
            the audit log and server errors

Version 1.3: the administrator can change everything, also his own details (name, e-mail, phone, job title,
language, photo, notes), every visitor account (details, password, 2-step, sign-out, delete, their saved
calculations, alerts and QR codes), the site settings (name, logo, colour, languages, limits, maintenance),
the words of the interface in Russian and French, and the QR categories.

Every change is written in the audit log, and texts, pages, FAQ and tax tables keep a history, so an
old version can be restored with one click.
"""

import base64
import io
import json
import os
import time
from datetime import datetime, timedelta
from functools import wraps

import segno
from flask import Response, abort, flash, g, redirect, render_template, request, session, url_for

import i18n
import jobs
import mailer
import sms
import telegram
import qrcodes
from accounts import new_totp_secret, owner_of
from forms import CALC_ATTRS, CURRENCY_INFO, EDITABLE_ATTRS
from generators import totp_state
from i18n import T
from rates import RatesUnavailable, source_names
from store import LANGS, NOTICE_STYLES, SITE_SETTINGS, STAFF_ROLES, TAX_RULES, TEXTS, StoreError, contributions_text, surcharge_text, now

BACKUP_TABLES = ("site_texts", "pages", "faqs", "notices", "calc_settings", "tax_tables", "content_tr")
PHOTO_TYPES = ("image/png", "image/jpeg", "image/webp", "image/gif")
MENU = [  # (endpoint, label, admin only)
    ("admin_home", "Dashboard", False), ("admin_texts", "Website texts", False), ("admin_pages", "Pages", False),
    ("admin_faq", "FAQ", False), ("admin_notices", "Notices", False), ("admin_calcs", "Calculators", False),
    ("admin_taxes", "Tax tables", False), ("admin_returns", "Past returns", False), ("admin_translations", "Translations", False),
    ("admin_review", "Translation review", True), ("admin_qr", "QR codes", False), ("admin_superapp", "Super app", False),
    ("admin_messages", "Messages", False), ("admin_rates", "Exchange rates", False), ("admin_usage", "Usage", False),
    ("admin_users", "Accounts", True), ("admin_saved", "Saved data", True), ("admin_staff", "Staff", True),
    ("admin_settings", "Settings", True), ("admin_outbox", "E-mails", True), ("admin_backup", "Backup", True),
    ("admin_audit", "Audit log", True), ("admin_launch", "Launch checklist", True),
]


def register(app, store, acc, fx, calcs):

    def me():
        if "staff" not in g:
            sid = session.get("staff_id")
            g.staff = acc.staff_member(sid) if sid else None
            if g.staff and (not g.staff["active"] or session.get("sv", 1) != g.staff.get("session_ver", 1)):
                session.pop("staff_id", None)          # switched off, or signed out everywhere
                g.staff = None
        return g.staff

    def who():
        return me()["email"]

    def editor():
        """Version 1.4: translations written by an editor (not an administrator) wait for a check."""
        return (me() or {}).get("role") != "admin"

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
        alias = {"admin_page": "admin_pages", "admin_faq_edit": "admin_faq", "admin_calc": "admin_calcs", "admin_tax": "admin_taxes",
                 "admin_return": "admin_returns",
                 "admin_user": "admin_users", "admin_staff_edit": "admin_staff"}
        return render_template("admin/" + template, STAFF=st, MENU=menu, KIND=kind_label, ACTIVE=alias.get(request.endpoint, request.endpoint), ROLES=STAFF_ROLES, NEW_MSGS=new_msgs,
                               REVIEW=store.review_count() if st["role"] == "admin" else 0,
                               ALANGS={k: v for k, v in LANGS.items() if k != "en"}, **kw)

    app.admin_staff_only, app.admin_view = staff_only, view       # version 1.6: v16.py adds the Super app page

    def kind_label(k):
        """A readable name for a usage count: 'qr-wifi' -> 'QR: Wi-Fi network', 'pdf' -> 'PDF reports' ..."""
        all_c = calcs()
        if k in all_c:
            return T(all_c[k]["short"])
        if k.startswith("tool-"):                                  # version 1.6: the everyday tools
            import v16
            page = v16.TOOL_PAGES.get(k[5:])
            return T("Tool: {0}", T(page["title"])) if page else k
        if k.startswith("qr-") and k[3:] in qrcodes.CATEGORIES:
            return T("QR: {0}", T(qrcodes.CATEGORIES[k[3:]][2]))
        if k.startswith("gen-"):
            return T("Generator: {0}", k[4:])
        return T({"qr-download": "QR downloads", "qr-batch": "QR batches (ZIP)", "pdf": "PDF reports", "compare": "Comparisons",
                  "api": "API calls", "scientific": "Scientific calculator"}.get(k, k))

    def done(text, endpoint, **kw):
        flash(T(text), "success")
        return redirect(url_for(endpoint, **kw))

    # ---------------------------------------------------------------- sign in
    @app.route("/admin/login", methods=["GET", "POST"])
    def admin_login():
        if request.method == "POST":
            ip = (request.headers.get("Fly-Client-IP") or request.remote_addr or "?")
            if not store.rate_ok("staff-login:" + ip, store.site_int("limit_login"), 600):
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
            session["staff_id"], session["sv"] = st["id"], st.get("session_ver", 1)
            if st.get("lang") in LANGS:
                session["lang"] = st["lang"]
            session["csrf"] = __import__("secrets").token_hex(16)
            store.audit(st["email"], "Signed in", "", "", st["id"])
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/admin") else url_for("admin_home"))
        return render_template("admin/login.html", need_code=False, email="")

    @app.route("/admin/forgot", methods=["GET", "POST"])
    def admin_forgot():
        if request.method == "POST":
            ip = (request.headers.get("Fly-Client-IP") or request.remote_addr or "?")
            if not store.rate_ok("staff-login:" + ip, store.site_int("limit_login"), 600):
                flash(T("Too many sign-in attempts from this network. Please wait 10 minutes."), "error")
                return render_template("forgot.html", staff=True), 429
            app.send_reset("staff", request.form.get("email", ""), "admin_reset")
            flash(T("If an account uses this e-mail, a link to choose a new password was sent to it."), "success")
            return redirect(url_for("admin_login"))
        return render_template("forgot.html", staff=True)

    @app.route("/admin/reset/<token>", methods=["GET", "POST"])
    def admin_reset(token):
        found = store.use_reset_token(token, consume=False)
        if not found or found[0] != "staff":
            flash(T("This link is not valid any more. Please ask for a new one."), "error")
            return redirect(url_for("admin_forgot"))
        if request.method == "POST":
            try:
                acc.reset_password("staff", found[1], request.form.get("new"), request.form.get("new2"))
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("reset.html", staff=True), 400
            store.use_reset_token(token)
            store.audit(f"staff #{found[1]}", "Password reset by e-mail link")
            flash(T("Your new password is saved. Please sign in."), "success")
            return redirect(url_for("admin_login"))
        return render_template("reset.html", staff=True)

    def read_photo(field="photo", size=256, square=True):
        """An uploaded picture -> base64 PNG of size x size (or None). Checked with Pillow, never kept as a file."""
        f = request.files.get(field)
        if not f or not f.filename:
            return None
        raw = f.read(3 * 1024 * 1024 + 1)
        if len(raw) > 3 * 1024 * 1024:
            raise StoreError("The picture is too big (3 MB at most).")
        from PIL import Image, ImageOps, UnidentifiedImageError
        try:
            img = Image.open(io.BytesIO(raw))
            img.load()
        except (UnidentifiedImageError, OSError, ValueError):
            raise StoreError("Please choose a PNG, JPG, WEBP or GIF picture.")
        img = ImageOps.exif_transpose(img).convert("RGBA")
        if square:
            img = ImageOps.fit(img, (size, size), Image.LANCZOS)
        else:
            img.thumbnail((size, size), Image.LANCZOS)
        out = io.BytesIO()
        img.save(out, "PNG", optimize=True)
        return base64.b64encode(out.getvalue()).decode()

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
                if a == "profile":
                    acc.staff_profile(st["id"], request.form, who(), own=True)
                    if request.form.get("lang") in LANGS:
                        session["lang"] = request.form["lang"]
                    flash(T("Your details were saved."), "success")
                elif a == "photo":
                    data = read_photo()
                    if not data:
                        raise StoreError("Please choose a picture.")
                    acc.staff_photo(st["id"], data, who())
                    flash(T("Your photo was saved."), "success")
                elif a == "photo_off":
                    acc.staff_photo(st["id"], "", who())
                    flash(T("Your photo was removed."), "success")
                elif a == "sign_out_all":
                    acc.bump_session("staff", st["id"])
                    store.audit(who(), "Signed out on every device")
                    session.pop("staff_id", None)
                    flash(T("You are signed out on every device. Please sign in again."), "success")
                    return redirect(url_for("admin_login"))
                elif a == "password":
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

    @app.route("/admin/photo/<int:sid>.png")
    @staff_only()
    def admin_photo(sid):
        st = acc.staff_member(sid)
        if not st or not st.get("photo"):
            abort(404)
        resp = Response(base64.b64decode(st["photo"]), mimetype="image/png")
        resp.headers["Cache-Control"] = "private, max-age=60"
        return resp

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
        days = [(datetime.now().date() - timedelta(days=29 - i)).isoformat() for i in range(30)]
        vis = store.visitors(30)
        chart = {"days": days, "calcs": [use["by_day"].get(d, 0) for d in days], "visitors": [vis.get(d, 0) for d in days]}
        return view("home.html", use=use, counts=counts, rates=rates, messages=store.messages("New")[:5],
                    audit=store.audit_log(8), errors=store.errors(5) if me()["role"] == "admin" else [],
                    calcs=calcs(), chart=chart, mail=store.outbox_stats(), week=store.week_report(),
                    mail_ok=mailer.configured())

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
                            store.save_translation("text", k, lang, {"value": request.form[name]}, who(), review=editor())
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
                                           {"title": request.form.get("title", ""), "body": request.form.get("body", "")}, who(), review=editor())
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
                                           {"question": request.form.get("question", ""), "answer": request.form.get("answer", "")}, who(), review=editor())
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
                                           {"title": request.form.get("title", ""), "body": request.form.get("body", "")}, who(), review=editor())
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
                return view("tax_edit.html", t=tables[country], form=request.form, hist=store.history("tax", country),
                            RULES=TAX_RULES), 400
            return done("Tax table saved. The calculator uses it now.", "admin_tax", country=country)
        t = tables[country]
        form = {"bands": bands_text(t["bands"]), "contributions": contributions_text(t["contributions"]),
                "valid_from": t["valid_from"], "source": t["source"], "notes": t["notes"], "name": t["name"]}
        for k in TAX_RULES:
            form["rule_" + k] = surcharge_text(t["rules"].get(k)) if k == "surcharge" else t["rules"].get(k, "")
        form["rule_marginal_relief"] = "1" if t["rules"].get("marginal_relief") else ""
        return view("tax_edit.html", t=t, form=form, hist=store.history("tax", country), RULES=TAX_RULES)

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
            mid = int(request.form.get("id", 0) or 0)
            try:
                a = request.form.get("action")
                if a == "delete":
                    store.delete_message(mid, who())
                    flash(T("Message deleted."), "success")
                elif a == "reply":
                    m = next((x for x in store.messages() if x["id"] == mid), None)
                    body = (request.form.get("reply") or "").strip()
                    if not m:
                        raise StoreError("Message not found.")
                    if len(body) < 5:
                        raise StoreError("Please write the answer.")
                    status = mailer.send(store, m["email"], "Re: " + m["topic"] + " - " + store.site("site_name"),
                                         body[:6000] + "\n\n> " + m["body"][:1500].replace("\n", "\n> "), "reply")
                    store.update_message(mid, "Answered", (m.get("note") or "") + f"\n[{now()[:16]}] {T('Answer')}: {body[:300]}", who())
                    flash(T("Answer kept in the outbox: {0}", T(status)), "success")
                else:
                    store.update_message(mid, request.form.get("status"), request.form.get("note"), who())
                    flash(T("Message updated."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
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
        vis = store.visitors(days)
        return view("usage.html", use=use, days=days, top=top, calcs=calcs(), visitors=vis,
                    vtop=max(vis.values()) if vis else 1, vtotal=sum(vis.values()))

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

    @app.route("/admin/users/<int:uid>", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_user(uid):
        u = acc.user(uid)
        if not u:
            abort(404)
        owner = owner_of(uid)
        if request.method == "POST":
            a = request.form.get("action")
            try:
                if a == "details":
                    acc.admin_update_user(uid, request.form, who())
                    flash(T("Account updated."), "success")
                elif a == "password":
                    if request.form.get("password") != request.form.get("password2"):
                        raise StoreError("The two new passwords are not the same.")
                    acc.admin_set_password("users", uid, request.form.get("password"), who())
                    flash(T("New password set. The person is signed out everywhere."), "success")
                elif a == "reset_link":
                    app.send_reset("users", u["email"], "reset_password")
                    store.audit(who(), "Password link sent", u["email"])
                    flash(T("A link to choose a new password was put in the outbox."), "success")
                elif a == "no_2fa":
                    acc.admin_reset_user_2fa(uid, who())
                    flash(T("Two-step sign-in is off for this account."), "success")
                elif a == "sign_out":
                    acc.bump_session("users", uid)
                    store.audit(who(), "Signed out everywhere", u["email"])
                    flash(T("The person is signed out on every device."), "success")
                elif a == "toggle":
                    acc.set_disabled(uid, not u["disabled"], who())
                    flash(T("Account updated."), "success")
                elif a == "del_saved":
                    with store.connect() as c:
                        c.execute("DELETE FROM saved WHERE id = ? AND owner = ?", (int(request.form.get("sid", 0)), owner))
                    store.audit(who(), "Saved calculation deleted", u["email"])
                    flash(T("Deleted."), "success")
                elif a == "del_alert":
                    acc.delete_alert(uid, int(request.form.get("aid", 0)))
                    store.audit(who(), "Rate alert deleted", u["email"])
                    flash(T("Deleted."), "success")
                elif a == "del_qr":
                    store.qr_delete(owner, int(request.form.get("qid", 0)))
                    store.audit(who(), "Saved QR code deleted", u["email"])
                    flash(T("Deleted."), "success")
                elif a == "delete":
                    if request.form.get("confirm", "").strip().lower() != u["email"]:
                        raise StoreError("Type the e-mail of the account to delete it.")
                    acc.admin_delete_user(uid, who())
                    return done("The account and all its data were deleted.", "admin_users")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_user", uid=uid))
        with store.connect() as c:
            saved = [dict(r) for r in c.execute("SELECT id, kind, name, updated_at FROM saved WHERE owner = ? ORDER BY updated_at DESC",
                                                (owner,))]
        from currencies import CURRENCY_LIST
        return view("user_edit.html", u=u, saved=saved, alerts=acc.alerts(uid), qrs=store.qr_list(owner),
                    LANGS=LANGS, CURRENCIES=[x["code"] for x in CURRENCY_LIST], calcs=calcs(),
                    signin=app.social.methods(uid))                       # version 1.4: Google, Microsoft & co

    # ---------------------------------------------------------------- everything visitors saved (admin)
    @app.route("/admin/saved", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_saved():
        if request.method == "POST":
            table = "qr_codes" if request.form.get("what") == "qr" else "saved"
            ids = [int(x) for x in request.form.getlist("id") if x.isdigit()][:500]
            if ids:
                with store.connect() as c:
                    for i in ids:
                        c.execute(f"DELETE FROM {table} WHERE id = ?", (i,))  # nosec B608 - fixed names
                store.audit(who(), "Saved data deleted", table, f"{len(ids)} rows")
            return done("{0} deleted.".replace("{0}", str(len(ids))), "admin_saved", kind=request.args.get("kind", ""))
        kind = request.args.get("kind", "")
        with store.connect() as c:
            q = "SELECT id, owner, kind, name, updated_at FROM saved"
            rows = [dict(r) for r in (c.execute(q + " WHERE kind = ? ORDER BY updated_at DESC LIMIT 500", (kind,)) if kind
                                      else c.execute(q + " ORDER BY updated_at DESC LIMIT 500"))]
            qrs = [dict(r) for r in c.execute("SELECT id, owner, name, category, created_at FROM qr_codes ORDER BY id DESC LIMIT 300")]
            users = {owner_of(r["id"]): r for r in c.execute("SELECT id, name, email FROM users")}
            per_kind = {r["kind"]: r["n"] for r in c.execute("SELECT kind, COUNT(*) AS n FROM saved GROUP BY kind")}
        return view("saved.html", rows=rows, qrs=qrs, users=users, kind=kind, per_kind=per_kind, calcs=calcs(),
                    QRCATS=qrcodes.CATEGORIES)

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

    @app.route("/admin/staff/<int:sid>", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_staff_edit(sid):
        st = acc.staff_member(sid)
        if not st:
            abort(404)
        if sid == me()["id"]:
            return redirect(url_for("admin_me"))
        if request.method == "POST":
            a = request.form.get("action")
            try:
                if a == "details":
                    acc.staff_profile(sid, request.form, who())
                    acc.update_staff(sid, {"role": request.form.get("role"), "active": request.form.get("active")}, me()["id"], who())
                    flash(T("Staff member updated."), "success")
                elif a == "password":
                    if request.form.get("password") != request.form.get("password2"):
                        raise StoreError("The two new passwords are not the same.")
                    acc.admin_set_password("staff", sid, request.form.get("password"), who())
                    flash(T("New password set. The person is signed out everywhere."), "success")
                elif a == "reset_link":
                    app.send_reset("staff", st["email"], "admin_reset")
                    store.audit(who(), "Password link sent", st["email"])
                    flash(T("A link to choose a new password was put in the outbox."), "success")
                elif a == "no_2fa":
                    acc.staff_reset_2fa(sid, who())
                    flash(T("Two-step sign-in is off for this account."), "success")
                elif a == "sign_out":
                    acc.bump_session("staff", sid)
                    store.audit(who(), "Signed out everywhere", st["email"])
                    flash(T("The person is signed out on every device."), "success")
                elif a == "photo":
                    data = read_photo()
                    acc.staff_photo(sid, data or "", who())
                    flash(T("Photo saved.") if data else T("Photo removed."), "success")
                elif a == "delete":
                    acc.staff_delete(sid, me()["id"], who())
                    return done("Staff member deleted.", "admin_staff")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_staff_edit", sid=sid))
        return view("staff_edit.html", s_=st, LANGS=LANGS)

    # ---------------------------------------------------------------- site settings (admin, version 1.3)
    @app.route("/admin/settings", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_settings():
        if request.method == "POST":
            try:
                values = {}
                for key, (_, _, typ, _, _) in SITE_SETTINGS.items():
                    if typ == "image":
                        continue
                    if typ.startswith("multi:"):
                        values[key] = ",".join(request.form.getlist(key))
                    elif typ == "bool":
                        values[key] = request.form.get(key, "")
                    elif key in request.form:
                        values[key] = request.form.get(key)
                logo = read_photo("logo", 256, square=False)
                if logo:
                    values["logo"] = logo
                elif request.form.get("logo_off"):
                    values["logo"] = ""
                n = store.save_site(values, who())
                fx.ttl = store.site_int("rates_minutes") * 60
            except StoreError as e:
                flash(T(str(e)), "error")
                return redirect(url_for("admin_settings"))
            return done("{0} change(s) saved.".replace("{0}", str(n)), "admin_settings")
        groups = {}
        for key, row in SITE_SETTINGS.items():
            groups.setdefault(row[0], []).append((key,) + row[1:])
        return view("settings.html", groups=groups, CFGV=store.site(), LANGS=LANGS, QRCATS=qrcodes.CATEGORIES)

    # ---------------------------------------------------------------- words of the interface (version 1.3)
    @app.route("/admin/translations", methods=["GET", "POST"])
    @staff_only()
    def admin_translations():
        lang = request.values.get("lang", "fr")
        lang = lang if lang in LANGS and lang != "en" else "fr"
        if request.method == "POST":
            try:
                store.save_ui_override(request.form.get("english"), lang, request.form.get("value"), who(), review=editor())
                flash(T("Translation saved. It waits for an administrator to check it.") if editor() and store.site("review_translations")
                      else T("Translation saved. Visitors see it now."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_translations", lang=lang, q=request.form.get("q", ""), only=request.form.get("only", "")))
        q = " ".join(request.args.get("q", "").split())[:80].lower()
        only = request.args.get("only", "")
        catalog = i18n.catalog(lang)[0]
        changed = store.ui_overrides(lang)
        rows = []
        for en, tr in catalog.items():
            if only == "changed" and en not in changed:
                continue
            if q and q not in en.lower() and q not in (tr or "").lower() and q not in changed.get(en, "").lower():
                continue
            rows.append((en, tr, changed.get(en, "")))
            if len(rows) >= 60:
                break
        return view("translations.html", lang=lang, q=q, only=only, rows=rows, total=len(catalog), n_changed=len(changed))

    # ---------------------------------------------------------------- e-mails the website wrote (admin, version 1.3)
    @app.route("/admin/outbox", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_outbox():
        if request.method == "POST":
            action = request.form.get("action", "test")
            if action == "retry" and request.form.get("id", "").isdigit():       # version 1.4
                store.retry_now(int(request.form["id"]), who())
                jobs.process_outbox(store)
                return done("The e-mail was queued again.", "admin_outbox")
            if action == "process":
                n = jobs.process_outbox(store)
                return done("{0} message(s) handled.".replace("{0}", str(n)), "admin_outbox")
            if action == "weekly":
                n = jobs.send_weekly_report(store, force=True)
                return done("Weekly report queued for {0} administrator(s).".replace("{0}", str(n)), "admin_outbox")
            to = (request.form.get("to") or "").strip()
            status = mailer.send(store, to, store.site("site_name") + " - test", T("This is a test e-mail from the back office."), "test")
            jobs.process_outbox(store)
            store.audit(who(), "Test e-mail", to, status)
            return done("Test e-mail: {0}".replace("{0}", T(status)), "admin_outbox")
        return view("outbox.html", rows=store.outbox(200), smtp=mailer.configured(), stats=store.outbox_stats(),
                    telegram=telegram.configured())

    # ---------------------------------------------------------------- launch checklist (version 1.5)
    def launch_checks():
        """Everything a real launch needs, each with ok / warn / bad and what to do. Nothing secret is shown."""
        env = os.environ
        site = store.site()
        out = []

        def add(state, title, how=""):
            out.append({"state": state, "title": title, "how": how})
        add("ok" if env.get("ADMIN_EMAIL") and env.get("ADMIN_PASSWORD") else "warn", "Administrator from the secrets ADMIN_EMAIL and ADMIN_PASSWORD",
            "If you forget the password: fly secrets set ADMIN_PASSWORD=\"a-new-one\" - the next start gives you the new password.")
        add("ok" if env.get("CALCWISE_DEMO", "1") == "0" else "bad", "Demo data switched off (CALCWISE_DEMO=0)",
            "The demo staff accounts and messages must not exist on the real website.")
        with store.connect() as c:
            demo_staff = c.execute("SELECT COUNT(*) FROM staff WHERE email LIKE '%.example' AND active = 1").fetchone()[0]
        add("ok" if not demo_staff else "bad", "No demo staff accounts are active",
            f"{demo_staff} staff account(s) with a .example address - switch them off on the Staff page." if demo_staff else "")
        add("ok" if env.get("SECRET_KEY") else "warn", "SECRET_KEY secret set",
            "Without it the key is kept in the database; a secret is safer: fly secrets set SECRET_KEY=\"long-random-text\".")
        add("ok" if store.db.is_postgres else "warn", "Data in PostgreSQL (DATABASE_URL)",
            "With SQLite on Fly.io the data is lost when the machine is replaced.")
        add("ok" if env.get("SITE_URL") else "warn", "SITE_URL secret set", "Used in e-mail links, the sitemap and passkeys, e.g. https://calcwise.fly.dev")
        mail_ok = mailer.configured()
        add("ok" if mail_ok else "bad", "Mail server (SMTP_* and MAIL_FROM)",
            "Without it nobody gets password-reset links, alerts or e-mail checks. Brevo has a free plan." if not mail_ok else "")
        stats = store.outbox_stats()
        add("ok" if not stats.get("failed") else "warn", "No failed e-mails", f"{stats.get('failed', 0)} failed - see the E-mails page." if stats.get("failed") else "")
        add("ok" if telegram.configured() else "info", "Telegram bot (optional)", "TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_NAME, TELEGRAM_WEBHOOK_SECRET")
        add("ok" if sms.sms_configured() else "info", "SMS provider (optional)", "Africa's Talking (AT_USERNAME, AT_API_KEY) or Twilio (TWILIO_*)")
        add("ok" if sms.whatsapp_configured() else "info", "WhatsApp (optional)", "Twilio with TWILIO_WHATSAPP_FROM")
        n_sso = len(app.social.providers())
        add("ok" if n_sso else "info", f"Sign-in with other accounts: {n_sso} provider(s)", "e.g. GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET")
        beat = (store.setting("worker.beat") or "0|").split("|")
        age = time.time() - float(beat[0] or 0)
        add("ok" if age < 900 else "warn", "Background worker is running" + (f" ({beat[1]})" if beat[1] else ""),
            "It last reported " + (f"{int(age // 60)} minutes ago." if beat[0] != "0" else "never.") +
            " On Fly.io a stopped machine sends e-mails when it wakes; see worker.py for an always-on worker.")
        with store.connect() as c:
            errs = c.execute("SELECT COUNT(*) FROM error_log WHERE at >= ?",
                             ((datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),)).fetchone()[0]
            pages = {r["slug"]: r for r in c.execute("SELECT slug, body, visible FROM pages WHERE slug IN ('privacy', 'terms')")}
        add("ok" if not errs else "warn", "No server errors in the last 24 hours", f"{errs} error(s) - see the dashboard." if errs else "")
        legal = all(p in pages and pages[p]["visible"] and len(pages[p]["body"]) > 200 for p in ("privacy", "terms"))
        add("ok" if legal else "bad", "Privacy notice and terms of use are published", "Pages -> privacy and terms; read them once and add your name.")
        add("ok" if site.get("contact_phone") or site.get("contact_address") else "info", "Contact details on the contact page", "Settings -> Contact")
        add("ok" if site.get("meta_description") else "warn", "Description for search engines", "Settings -> Brand")
        last = store.setting("backup.last")
        add("ok" if last and last >= (datetime.now() - timedelta(days=31)).strftime("%Y-%m-%d") else "warn",
            "Content backup downloaded in the last month", ("Last: " + last) if last else "Backup -> Download. Neon also keeps 7 days of history.")
        add("ok" if site.get("email_verify") else "info", "New accounts confirm their e-mail", "Settings -> Accounts")
        add("ok" if site.get("registration_open") else "info", "New visitors can make an account", "Settings -> Accounts")
        return out

    @app.route("/admin/launch", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_launch():
        if request.method == "POST":
            status = mailer.send(store, me()["email"], store.site("site_name") + " - test", T("This is a test e-mail from the back office."), "test")
            jobs.process_outbox(store)
            store.audit(who(), "Test e-mail", me()["email"], status)
            return done("Test e-mail: {0}".replace("{0}", T(status)), "admin_launch")
        checks = launch_checks()
        return view("launch.html", checks=checks, jobs_state=store.jobs_state(),
                    score=sum(1 for c in checks if c["state"] == "ok"), total=len(checks))

    # ---------------------------------------------------------------- QR categories (version 1.3)
    @app.route("/admin/qr", methods=["GET", "POST"])
    @staff_only()
    def admin_qr():
        if request.method == "POST":
            on = set(request.form.getlist("on"))
            off = [c for c in qrcodes.CATEGORIES if c not in on]
            if me()["role"] != "admin":
                abort(403)
            store.save_site({"qr_categories_off": ",".join(off), "qr_default_color": request.form.get("color", "#0f172a")}, who())
            return done("QR settings saved.", "admin_qr")
        off = {x.strip() for x in store.site("qr_categories_off").split(",") if x.strip()}
        use = store.usage(90)
        with store.connect() as c:
            saved = {r["category"]: r["n"] for r in c.execute("SELECT category, COUNT(*) AS n FROM qr_codes GROUP BY category")}
        made = {k[3:]: v for k, v in use.get("by_kind", {}).items() if k.startswith("qr-")}
        return view("qr.html", GROUPS=qrcodes.GROUPS, CATS=qrcodes.CATEGORIES, off=off, saved=saved, made=made,
                    color=store.site("qr_default_color"))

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
            counts["site_settings"] = c.execute("SELECT COUNT(*) FROM settings WHERE key LIKE 'site.%'").fetchone()[0]
        return view("backup.html", counts=counts)

    @app.route("/admin/backup.json")
    @staff_only(admin=True)
    def admin_backup_download():
        tables = {}
        with store.connect() as c:
            for t in BACKUP_TABLES:
                tables[t] = [dict(r) for r in c.execute(f"SELECT * FROM {t}")]  # nosec B608 - fixed names
            tables["site_settings"] = [dict(r) for r in c.execute("SELECT key, value FROM settings WHERE key LIKE 'site.%'")]
        store.audit(who(), "Backup downloaded")
        store.set_setting("backup.last", now())                          # version 1.5: shown on the launch checklist
        body = json.dumps({"app": "CalcWise", "version": 3, "made": now(), "tables": tables}, ensure_ascii=False, indent=1)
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
                               "notes", "rules", "updated_at"),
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
            site = tables.get("site_settings")
            if isinstance(site, list):
                c.execute("DELETE FROM settings WHERE key LIKE 'site.%'")
                for r in site:
                    if str(r.get("key", "")).startswith("site.") and r["key"][5:] in SITE_SETTINGS:
                        c.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (r["key"], str(r.get("value", ""))))
                        n += 1
        return n

    # ---------------------------------------------------------------- audit and errors (admin)
    @app.route("/admin/audit")
    @staff_only(admin=True)
    def admin_audit():
        return view("audit.html", rows=store.audit_log(300), errors=store.errors(50))


    # ---------------------------------------------------------------- past returns for the investment calculator (version 1.4)
    @app.route("/admin/returns")
    @staff_only()
    def admin_returns():
        return view("returns.html", sets=store.return_sets())

    @app.route("/admin/returns/new", methods=["GET", "POST"])
    @app.route("/admin/returns/<code>", methods=["GET", "POST"])
    @staff_only()
    def admin_return(code=None):
        current = next((r for r in store.return_sets() if r["code"] == code), None) if code else None
        if code and not current:
            abort(404)
        if request.method == "POST":
            try:
                if request.form.get("action") == "delete" and current:
                    store.delete_return_set(code, who())
                    return done("Data set deleted.", "admin_returns")
                saved = store.save_return_set(code, request.form, who(), new=code is None)
            except StoreError as e:
                flash(T(str(e)), "error")
                return view("return_edit.html", r=current, form=request.form), 400
            return done("Data set saved. The investment calculator uses it now.", "admin_return", code=saved)
        form = {"code": "", "name": "", "source": "", "notes": "", "visible": "1", "returns": ""} if not current else \
            {"code": current["code"], "name": current["name"], "source": current["source"], "notes": current["notes"],
             "visible": "1" if current["visible"] else "", "returns": "\n".join(f"{y} {v:g}" for y, v in current["returns"].items())}
        stats = None
        if current:
            vals = list(current["returns"].values())
            import math
            stats = {"years": len(vals), "first": min(current["returns"]), "last": max(current["returns"]),
                     "mean": sum(vals) / len(vals), "geo": (math.prod(1 + v / 100 for v in vals) ** (1 / len(vals)) - 1) * 100,
                     "worst": min(current["returns"].items(), key=lambda x: x[1]), "best": max(current["returns"].items(), key=lambda x: x[1]),
                     "down": sum(1 for v in vals if v < 0)}
        return view("return_edit.html", r=current, form=form, stats=stats)

    # ---------------------------------------------------------------- translation review (version 1.4)
    @app.route("/admin/review", methods=["GET", "POST"])
    @staff_only(admin=True)
    def admin_review():
        if request.method == "POST":
            f = request.form
            keys = f.getlist("item") or [f.get("one", "")]
            n = 0
            for key in keys:
                parts = key.split("\x1f")
                if len(parts) == 4:
                    n += store.review_decide(*parts, approve=f.get("action") != "reject", who=who())
            return done("{0} translation(s) checked.".replace("{0}", str(n)), "admin_review")
        rows = store.review_list()
        for r in rows:
            r["english"] = english_of(r)
            r["key"] = "\x1f".join((r["kind"], r["ref"], r["field"], r["lang"]))
        return view("review.html", rows=rows)

    def english_of(r):
        """The English text a translation belongs to (for the reviewer)."""
        kind, ref, field = r["kind"], r["ref"], r["field"]
        if kind == "ui":
            return ref
        if kind == "text":
            return store.texts().get(ref, "")
        if kind == "page":
            p = store.page(ref) if hasattr(store, "page") else None
            return (p or {}).get(field, "")
        with store.connect() as c:
            if kind == "faq" and ref.isdigit():
                row = c.execute("SELECT * FROM faqs WHERE id = ?", (int(ref),)).fetchone()
                return row[field] if row and field in row.keys() else ""
            if kind == "notice" and ref.isdigit():
                row = c.execute("SELECT * FROM notices WHERE id = ?", (int(ref),)).fetchone()
                return row[field] if row and field in row.keys() else ""
        return ""



def bands_text(bands):
    """[[60000, 0], [100000, 10], [None, 30]] -> lines '60000 0' ... 'above 30' for the editor."""
    num = lambda v: int(v) if float(v).is_integer() else v
    return "\n".join(f"{'above' if up is None else num(up)} {num(rate)}" for up, rate in bands)
