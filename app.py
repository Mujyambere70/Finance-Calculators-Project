"""
CalcWise - finance calculators web app (Flask), version 2.

Run:  pip install -r requirements.txt
      python app.py      ->  http://127.0.0.1:5000        back office: /admin

The maths is in calculators.py and taxes.py. The page sends the form to /api/calc/<kind> while you type
and draws the answer, the chart and the schedule. Version 2 adds: the website managed by staff (admin.py),
free accounts so saved calculations follow you, tax calculators for Rwanda and Russia, a comparison of two
plans, a range of outcomes for investments, an inflation calculator, PDF reports, a QR code made on the
server, rate alerts, English / Russian / French, a public API with limits, a status page and PostgreSQL.
"""

import json
import logging
import os
import secrets
import time
from datetime import datetime

import segno
from werkzeug.security import check_password_hash
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)

import i18n
from accounts import Accounts, new_totp_secret, owner_of
from calculators import COMPARABLE, CalcError, calculate, compare
from countries import COUNTRY_LIST
from forms import CURRENCIES, CURRENCY_GROUPS, CURRENCY_INFO, CURRENCY_LOCALES, SUMMARY, calcs_with
from generators import (EMAIL_TYPES, PASSPORT_FORMATS, GenError, generate, phonenumbers as PHONE_LIB,
                        totp_state, totp_verify)
from i18n import T
from pdfreport import calc_pdf
from rates import RatesUnavailable, RateService
from scientific import SciError, convert, evaluate
from store import LANGS, Store, StoreError, now
from taxes import income_tax

BASE = os.path.dirname(os.path.abspath(__file__))
OWNER_COOKIE = "cw_owner"
VERSION = "2.0"
LIMITS = {"api": (120, 60), "login": (10, 600), "register": (5, 3600), "contact": (5, 3600), "pdf": (20, 60)}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'")


def create_app(db_path=None, rate_fetch=None, demo=None):
    app = Flask(__name__)
    target = os.environ.get("DATABASE_URL") if db_path is None and os.environ.get("DATABASE_URL") else \
        (db_path or os.path.join(BASE, "calcwise.db"))
    store = Store(target)
    secret = os.environ.get("SECRET_KEY") or store.setting("secret_key")
    if not secret:                                   # one key for all machines, kept in the database
        secret = secrets.token_hex(32)
        store.set_setting("secret_key", secret)
    app.config.update(SECRET_KEY=secret, DB=target, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=os.environ.get("FLY_APP_NAME") is not None,
                      MAX_CONTENT_LENGTH=2 * 1024 * 1024)
    acc = Accounts(store)
    fx = RateService(store.db, **({"fetch": rate_fetch} if rate_fetch else {}))
    fx.on_new_rates = acc.check_alerts
    app.store, app.accounts, app.fx = store, acc, fx

    demo = (os.environ.get("CALCWISE_DEMO", "1") != "0") if demo is None else demo
    if os.environ.get("ADMIN_EMAIL") and os.environ.get("ADMIN_PASSWORD"):
        acc.ensure_admin(os.environ["ADMIN_EMAIL"], os.environ["ADMIN_PASSWORD"])
    elif demo:
        import demo_data
        demo_data.seed(store, acc)

    # ---------------------------------------------------------------- helpers
    def client_ip():
        return (request.headers.get("Fly-Client-IP") or request.remote_addr or "?").split(",")[0].strip()

    def limited(kind):
        n, seconds = LIMITS[kind]
        return not store.rate_ok(f"{kind}:{client_ip()}", n, seconds)

    def calcs():
        if "calcs" not in g:
            g.calcs = calcs_with(store.calc_settings())
        return g.calcs

    def visible_calcs():
        return {k: c for k, c in calcs().items() if not c["hidden"]}

    def run(kind, data):
        try:
            if kind.startswith("tax-"):
                table = store.tax_tables().get(calcs()[kind]["tax"])
                return income_tax(data, table), None
            return calculate(kind, data), None
        except CalcError as e:
            return None, {e.field: T(e.message)}

    def current_user():
        if "user" not in g:
            g.user = acc.user(session["uid"]) if session.get("uid") else None
            if g.user and g.user["disabled"]:
                session.pop("uid", None)
                g.user = None
        return g.user

    # ---------------------------------------------------------------- owner, language, CSRF
    @app.before_request
    def before():
        g.t0 = time.time()
        g.owner_cookie = request.cookies.get(OWNER_COOKIE)
        g.new_owner = not g.owner_cookie or len(g.owner_cookie) != 32
        if g.new_owner:
            g.owner_cookie = secrets.token_hex(16)
        user = current_user()
        g.owner = owner_of(user["id"]) if user else g.owner_cookie
        lang = session.get("lang") or (user["lang"] if user else None)
        if not lang:
            lang = request.accept_languages.best_match(list(LANGS)) or "en"
        g.lang = lang if lang in LANGS else "en"
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        if request.method == "POST" and not request.path.startswith("/api/v1/"):
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            if not token or not secrets.compare_digest(token, session["csrf"]):
                if request.path.startswith("/api/"):
                    return jsonify(error=T("Page expired - please reload.")), 400
                abort(400)
        if request.path.startswith("/api/") and request.path not in ("/api/rates", "/api/openapi.json") and limited("api"):
            return jsonify(error=T("Too many requests. Please wait a minute.")), 429

    @app.after_request
    def after(resp):
        if g.get("new_owner"):
            resp.set_cookie(OWNER_COOKIE, g.owner_cookie, max_age=3 * 365 * 24 * 3600, httponly=True, samesite="Lax",
                            secure=app.config["SESSION_COOKIE_SECURE"])
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Content-Security-Policy"] = CSP
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if resp.mimetype == "text/html" and g.get("lang", "en") != "en" and not resp.direct_passthrough \
                and not request.path.startswith("/admin"):          # the back office is in English
            resp.set_data(i18n.translate_html(resp.get_data(as_text=True), g.lang))
        return resp

    @app.context_processor
    def globals_():
        with store.connect() as con:
            n = con.execute("SELECT COUNT(*) FROM saved WHERE owner = ?", (g.owner,)).fetchone()[0]
        texts = store.texts(g.lang)
        return {"CALCS": visible_calcs(), "ALL_CALCS": calcs(), "CURRENCIES": CURRENCIES,
                "CURRENCY_GROUPS": CURRENCY_GROUPS, "CURRENCY_LOCALES": CURRENCY_LOCALES,
                "csrf_token": session.get("csrf", ""), "saved_count": n, "year": datetime.now().year,
                "SITE": texts, "LANG": g.lang, "LANGS": LANGS, "USER": current_user(),
                "NOTICES": store.notices(g.lang), "FOOTER_PAGES": [p for p in store.pages(True) if p["in_footer"]],
                "DEFAULT_CURRENCY": (current_user() or {}).get("currency") or texts.get("default_currency", "RWF"),
                "COMPARABLE": COMPARABLE, "VERSION": VERSION, "T": T}

    # ---------------------------------------------------------------- pages
    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/lang/<code>")
    def set_lang(code):
        if code in LANGS:
            session["lang"] = code
            user = current_user()
            if user:
                with store.connect() as c:
                    c.execute("UPDATE users SET lang = ? WHERE id = ?", (code, user["id"]))
        nxt = request.args.get("next", "/")
        return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")

    @app.route("/i18n/<lang>.js")
    def i18n_js(lang):
        if lang not in LANGS:
            abort(404)
        body = "window.I18N=" + (i18n.js_catalog(lang) if lang != "en" else "{}") + ";"
        resp = Response(body, mimetype="application/javascript")
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    @app.route("/calculator/<kind>")
    def calculator(kind):
        all_c = calcs()
        if kind not in all_c or all_c[kind]["hidden"]:
            abort(404)
        calc = all_c[kind]
        values = {f["name"]: f.get("default", "") for f in calc["fields"]}
        if "start" in values and not values["start"]:          # first repayment: next month
            today = datetime.now()
            values["start"] = f"{today.year + today.month // 12}-{today.month % 12 + 1:02d}"
        values.update({k: v for k, v in request.args.items() if k in values})   # shareable links
        saved_item = None
        if request.args.get("saved", "").isdigit():
            with store.connect() as con:
                row = con.execute("SELECT * FROM saved WHERE id = ? AND owner = ? AND kind = ?",
                                  (int(request.args["saved"]), g.owner, kind)).fetchone()
            if row:
                saved_item = dict(row)
                values.update(json.loads(row["inputs"]))
        table = store.tax_tables().get(calc["tax"]) if calc.get("tax") else None
        return render_template("calculator.html", kind=kind, calc=calc, values=values, saved=saved_item, tax_table=table)

    @app.route("/compare")
    @app.route("/compare/<kind>")
    def compare_page(kind="loan"):
        all_c = calcs()
        if kind not in COMPARABLE or all_c[kind]["hidden"]:
            abort(404)
        calc = all_c[kind]
        a = {f["name"]: f.get("default", "") for f in calc["fields"]}
        b = dict(a)
        for f in calc["fields"]:                     # a second plan that differs a little, as an example
            if f["name"] in ("rate",) and f.get("default") not in ("", None):
                b["rate"] = round(float(f["default"]) * 0.9, 2)
            if f["name"] in ("months", "years", "term") and str(f.get("default", "")).isdigit():
                b[f["name"]] = int(f["default"]) + (12 if f["name"] == "months" else 5 if f["name"] == "term" else 2)
        for k in a:
            if request.args.get("a_" + k) is not None:
                a[k] = request.args["a_" + k]
            if request.args.get("b_" + k) is not None:
                b[k] = request.args["b_" + k]
        return render_template("compare.html", kind=kind, calc=calc, a=a, b=b, SUMMARY=SUMMARY)

    @app.route("/saved")
    def saved_list():
        with store.connect() as con:
            rows = [dict(r) for r in con.execute("SELECT * FROM saved WHERE owner = ? ORDER BY updated_at DESC",
                                                 (g.owner,))]
        for r in rows:
            r["summary"] = json.loads(r["summary"])
        return render_template("saved.html", rows=rows, SUMMARY=SUMMARY)

    @app.route("/converter")
    def converter():
        return render_template("converter.html", INFO=CURRENCY_INFO, PAIRS=store.quick_pairs())

    @app.route("/scientific")
    def scientific():
        return render_template("scientific.html")

    GEN_TOOLS = {"otp": "OTP & authenticator", "password": "Password", "email": "Email",
                 "phone": "Phone number", "passport": "Passport number", "qr": "QR code"}

    @app.route("/generators")
    @app.route("/generators/<tool>")
    def generators(tool="otp"):
        if tool not in GEN_TOOLS:
            abort(404)
        groups = {}
        for c in COUNTRY_LIST:
            groups.setdefault(c["region"], []).append(c)
        order = [r for r in CURRENCY_GROUPS if r in groups]
        return render_template("generators.html", tool=tool, TOOLS=GEN_TOOLS, EMAIL_TYPES=EMAIL_TYPES,
                               COUNTRY_GROUPS={r: groups[r] for r in order}, n_countries=len(COUNTRY_LIST),
                               passport_known=sum(1 for v in PASSPORT_FORMATS.values() if v[1] == "known"),
                               phone_lib=PHONE_LIB is not None)

    @app.route("/about")
    def about():
        return render_template("about.html")

    @app.route("/faq")
    def faq():
        q = request.args.get("q", "").strip()[:80]
        items = store.faqs(g.lang, True, q)
        topics = []
        for f in items:
            if f["topic"] not in topics:
                topics.append(f["topic"])
        return render_template("faq.html", items=items, q=q, topics=topics)

    @app.route("/page/<slug>")
    def page(slug):
        p = store.page(slug, g.lang)
        if not p or (not p["visible"] and not session.get("staff_id")):
            abort(404)
        return render_template("page.html", page=p)

    @app.route("/contact", methods=["GET", "POST"])
    def contact():
        if request.method == "POST":
            if request.form.get("website"):                  # a hidden field only robots fill in
                flash(T("Thank you! Your message was sent."), "success")
                return redirect(url_for("contact"))
            if limited("contact"):
                flash(T("Too many messages from this network. Please try again later."), "error")
                return render_template("contact.html", form=request.form), 429
            try:
                store.add_message(request.form)
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("contact.html", form=request.form), 400
            flash(T("Thank you! Your message was sent."), "success")
            return redirect(url_for("contact"))
        user = current_user()
        return render_template("contact.html", form={"name": user["name"], "email": user["email"]} if user else {})

    @app.route("/status")
    def status():
        return render_template("status.html", h=health_data())

    @app.route("/health")
    def health():
        h = health_data()
        return jsonify(h), (200 if h["ok"] else 503)

    def health_data():
        checks = []
        t = time.time()
        try:
            with store.connect() as c:
                c.execute("SELECT 1").fetchone()
            checks.append({"name": "Database", "ok": True, "text": f"{store.db.describe()}, {(time.time() - t) * 1000:.0f} ms"})
        except Exception as e:                                   # pragma: no cover
            checks.append({"name": "Database", "ok": False, "text": str(e)[:120]})
        cached, fetched = fx._load("latest")
        age = (time.time() - fetched) / 3600 if cached else None
        checks.append({"name": "Exchange rates", "ok": bool(cached) and age < 48,
                       "text": (T("updated {0} hours ago", f"{age:.1f}") if cached else T("no rates saved yet"))})
        checks.append({"name": "Calculators", "ok": True, "text": T("{0} calculators", len(calcs()))})
        errors = store.errors(200)
        recent = [e for e in errors if e["at"] >= datetime.fromtimestamp(time.time() - 86400).strftime("%Y-%m-%d %H:%M:%S")]
        checks.append({"name": "Server errors", "ok": len(recent) < 10, "text": T("{0} in the last 24 hours", len(recent))})
        return {"ok": all(c["ok"] for c in checks if c["name"] != "Exchange rates") and checks[0]["ok"],
                "checks": checks, "version": VERSION, "time": now()}

    @app.route("/developers")
    def developers():
        return render_template("developers.html", kinds=list(visible_calcs()))

    @app.route("/manifest.webmanifest")
    def manifest():
        data = {"name": "CalcWise", "short_name": "CalcWise", "start_url": "/", "display": "standalone",
                "background_color": "#f6f8fb", "theme_color": "#0f172a",
                "icons": [{"src": url_for("static", filename="img/logo.png"), "sizes": "512x512", "type": "image/png"}]}
        return Response(json.dumps(data), mimetype="application/manifest+json")

    @app.route("/sw.js")
    def service_worker():
        resp = app.send_static_file("sw.js")
        resp.headers["Cache-Control"] = "no-cache"
        resp.headers["Service-Worker-Allowed"] = "/"
        return resp

    # ---------------------------------------------------------------- accounts
    @app.route("/register", methods=["GET", "POST"])
    def register():
        if current_user():
            return redirect(url_for("account"))
        if request.method == "POST":
            if limited("register"):
                flash(T("Too many new accounts from this network. Please try again later."), "error")
                return render_template("register.html", form=request.form), 429
            try:
                uid, moved = acc.register(request.form, g.owner_cookie)
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("register.html", form=request.form), 400
            session.clear()
            session["uid"], session["csrf"] = uid, secrets.token_hex(16)
            flash(T("Welcome! Your account is ready.") + (" " + T("{0} saved calculation(s) moved into it.", moved) if moved else ""), "success")
            return redirect(url_for("account"))
        return render_template("register.html", form={})

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            if limited("login"):
                flash(T("Too many sign-in attempts from this network. Please wait 10 minutes."), "error")
                return render_template("login.html", need_code=False, email=""), 429
            email = request.form.get("email", "")
            pending = session.get("pending_login")
            try:
                if request.form.get("code") and pending and time.time() - pending["t"] < 300:
                    user = acc.finish_two_step("users", pending["uid"], request.form.get("code"))
                else:
                    user, need_code = acc.login(email, request.form.get("password"))
                    if need_code:
                        session["pending_login"] = {"uid": user["id"], "t": time.time()}
                        return render_template("login.html", need_code=True, email="")
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("login.html", need_code=bool(request.form.get("code") and pending), email=email), 400
            moved = acc.adopt(user["id"], g.owner_cookie)
            lang = session.get("lang")
            session.clear()
            session["uid"], session["csrf"] = user["id"], secrets.token_hex(16)
            if lang:
                session["lang"] = lang
            flash(T("Welcome back, {0}!", user["name"]) + (" " + T("{0} saved calculation(s) moved into your account.", moved) if moved else ""), "success")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("saved_list"))
        return render_template("login.html", need_code=False, email="")

    @app.route("/logout", methods=["POST"])
    def logout():
        lang = session.get("lang")
        session.clear()
        if lang:
            session["lang"] = lang
        flash(T("You are signed out. Calculations you save now stay in this browser."), "success")
        return redirect(url_for("index"))

    def login_required():
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return None

    @app.route("/account", methods=["GET", "POST"])
    def account():
        need = login_required()
        if need:
            return need
        user = current_user()
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "profile":
                    acc.update_profile(user["id"], request.form)
                    session["lang"] = request.form.get("lang") if request.form.get("lang") in LANGS else "en"
                    flash(T("Your details were saved."), "success")
                elif action == "password":
                    acc.change_password(user["id"], request.form.get("old"), request.form.get("new"), request.form.get("new2"))
                    flash(T("Your password was changed."), "success")
                elif action == "totp_on":
                    acc.set_totp(user["id"], session.get("new_totp", ""), request.form.get("code"))
                    session.pop("new_totp", None)
                    flash(T("Two-step sign-in is on. You will need your authenticator app to sign in."), "success")
                elif action == "totp_off":
                    if not check_password_hash(user["password_hash"], request.form.get("password", "")):
                        raise StoreError("Your password is wrong.")
                    acc.set_totp(user["id"], "", "")
                    flash(T("Two-step sign-in is off."), "success")
                elif action == "alert":
                    acc.add_alert(user["id"], request.form.get("src"), request.form.get("dst"), request.form.get("direction"),
                                  request.form.get("target"), set(CURRENCY_INFO) | {"USD"})
                    try:
                        acc.check_alerts(fx.latest()["rates"])
                    except RatesUnavailable:
                        pass
                    flash(T("Rate alert saved. You will see it here when the rate crosses your target."), "success")
                elif action == "alert_delete":
                    acc.delete_alert(user["id"], int(request.form.get("id", 0)))
                    flash(T("Rate alert deleted."), "success")
                elif action == "delete":
                    acc.delete(user["id"], request.form.get("password"))
                    session.clear()
                    flash(T("Your account and all its calculations were deleted."), "success")
                    return redirect(url_for("index"))
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("account"))
        user = acc.user(user["id"])
        totp = None
        if not user["totp_secret"]:
            session["new_totp"] = session.get("new_totp") or new_totp_secret()
            totp = totp_state({"secret": session["new_totp"], "issuer": "CalcWise", "account": user["email"]})
            totp["svg"] = segno.make(totp["uri"], error="m").svg_inline(scale=4, border=2)
        with store.connect() as c:
            n_saved = c.execute("SELECT COUNT(*) FROM saved WHERE owner = ?", (owner_of(user["id"]),)).fetchone()[0]
        return render_template("account.html", user=user, alerts=acc.alerts(user["id"]), totp=totp, n_saved=n_saved,
                               INFO=CURRENCY_INFO)

    @app.route("/account/my-data.json")
    def my_data():
        need = login_required()
        if need:
            return need
        resp = Response(json.dumps(acc.export(current_user()["id"]), ensure_ascii=False, indent=1),
                        mimetype="application/json")
        resp.headers["Content-Disposition"] = "attachment; filename=calcwise-my-data.json"
        return resp

    # ---------------------------------------------------------------- JSON API used by the pages
    @app.route("/api/calc/<kind>", methods=["POST"])
    def api_calc(kind):
        all_c = calcs()
        if kind not in all_c:
            return jsonify(error=T("Unknown calculator.")), 404
        result, errors = run(kind, request.get_json(silent=True) or {})
        if errors:
            return jsonify(errors=errors), 400
        if request.headers.get("X-Count") == "1":                # only the first calculation of a page is counted
            store.count_use(kind)
        result["sentence"] = T(result["sentence"])
        return jsonify(result)

    @app.route("/api/compare/<kind>", methods=["POST"])
    def api_compare(kind):
        if kind not in COMPARABLE:
            return jsonify(error=T("Unknown calculator.")), 404
        body = request.get_json(silent=True) or {}
        try:
            out = compare(kind, body.get("a") or {}, body.get("b") or {})
        except CalcError as e:
            return jsonify(errors={e.field: T(e.message)}), 400
        if request.headers.get("X-Count") == "1":
            store.count_use("compare")
        return jsonify(out)

    @app.route("/api/pdf/<kind>", methods=["POST"])
    def api_pdf(kind):
        all_c = calcs()
        if kind not in all_c:
            abort(404)
        if limited("pdf"):
            return jsonify(error=T("Too many requests. Please wait a minute.")), 429
        names = {f["name"] for f in all_c[kind]["fields"]}
        inputs = {k: str(v)[:40] for k, v in request.form.items() if k in names}
        currency = request.form.get("currency") if request.form.get("currency") in CURRENCY_INFO else "RWF"
        result, errors = run(kind, inputs)
        if errors:
            flash(next(iter(errors.values())), "error")
            return redirect(url_for("calculator", kind=kind))
        pdf = calc_pdf(kind, all_c[kind], inputs, result, currency, g.lang)
        resp = Response(pdf, mimetype="application/pdf")
        resp.headers["Content-Disposition"] = f"attachment; filename=calcwise_{kind}_{datetime.now():%Y-%m-%d}.pdf"
        store.count_use("pdf")
        return resp

    @app.route("/api/rates")
    def api_rates():
        try:
            data = fx.latest(force=request.args.get("refresh") == "1" and app.config.get("TESTING", False))
        except RatesUnavailable as e:
            return jsonify(error=T("Live rates are not available right now. Please check your internet connection."),
                           detail=str(e)), 503
        resp = jsonify(data)
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.route("/api/rates/history")
    def api_rates_history():
        src, dst = request.args.get("from", "USD").upper(), request.args.get("to", "EUR").upper()
        try:
            days = min(max(int(request.args.get("days", 30)), 7), 365)
        except ValueError:
            days = 30
        if src not in CURRENCY_INFO and src != "USD" or dst not in CURRENCY_INFO and dst != "USD":
            return jsonify(error=T("Unknown currency.")), 400
        points = fx.history(src, dst, days)
        if not points:
            return jsonify(error=T("History is not available right now."), points=[]), 503
        return jsonify(points=points, source="currency-api (Fawaz Ahmed)")

    @app.route("/api/scientific", methods=["POST"])
    def api_scientific():
        body = request.get_json(silent=True) or {}
        variables = {}
        for name in ("ans", "Ans", "M"):
            try:
                variables[name] = float(body.get(name.lower() if name != "M" else "memory", 0) or 0)
            except (TypeError, ValueError):
                variables[name] = 0.0
        try:
            r = evaluate(str(body.get("expr", "")), str(body.get("angle", "deg")).lower(), variables)
        except SciError as e:
            return jsonify(error=T(str(e))), 400
        r["extras"] = convert(r["value"], body.get("angle"))
        if body.get("count"):
            store.count_use("scientific")
        return jsonify(r)

    @app.route("/api/generate/<tool>", methods=["POST"])
    def api_generate(tool):
        opts = request.get_json(silent=True) or {}
        try:
            if tool == "totp":
                out = totp_state(opts)
                out["svg"] = segno.make(out["uri"], error="m").svg_inline(scale=4, border=2)
                return jsonify(out)
            if tool == "totp-verify":
                return jsonify(totp_verify(opts))
            if tool == "qr":
                return jsonify(qr_code(opts))
            store.count_use("gen-" + tool) if tool in GEN_TOOLS else None
            return jsonify(generate(tool, opts))
        except GenError as e:
            status = 404 if e.field == "tool" else 400
            return jsonify(error=T(str(e)), field=e.field), status

    def qr_code(opts):
        """A QR code made on the server (segno), so the page needs no outside library (version 2)."""
        kind = opts.get("kind", "text")
        if kind == "wifi":
            ssid = str(opts.get("ssid", "")).strip()
            if not ssid:
                raise GenError("ssid", "Please type the name of the Wi-Fi network.")
            esc = lambda s: "".join("\\" + ch if ch in '\\;,:"' else ch for ch in s)
            sec = opts.get("security") if opts.get("security") in ("WPA", "WEP", "nopass") else "WPA"
            data = f"WIFI:T:{sec};S:{esc(ssid)};P:{esc(str(opts.get('password', '')))};;"
        else:
            data = str(opts.get("text", "")).strip()
            if not data:
                raise GenError("text", "Please type a text or a link.")
        if len(data) > 1200:
            raise GenError("text", "The text is too long for a QR code (maximum 1,200 characters).")
        level = opts.get("level") if opts.get("level") in ("l", "m", "q", "h") else "m"
        qr = segno.make(data, error=level)
        store.count_use("gen-qr")
        return {"svg": qr.svg_inline(scale=6, border=2, dark=str(opts.get("color") or "#0f172a")[:7]),
                "data_uri": qr.png_data_uri(scale=8, border=2), "version": qr.version, "error": qr.error,
                "characters": len(data)}

    def clean_inputs(kind, data):
        names = {f["name"] for f in calcs()[kind]["fields"]}
        return {k: str(v)[:40] for k, v in (data or {}).items() if k in names}

    @app.route("/api/saved", methods=["POST"])
    def api_save():
        body = request.get_json(silent=True) or {}
        kind = body.get("kind")
        if kind not in calcs():
            return jsonify(error=T("Unknown calculator.")), 400
        name = " ".join(str(body.get("name") or "").split())[:60] or f"{T(calcs()[kind]['title'])} {datetime.now():%d %b %H:%M}"
        inputs = clean_inputs(kind, body.get("inputs"))
        currency = body.get("currency") if body.get("currency") in CURRENCIES else "RWF"
        result, errors = run(kind, inputs)
        if errors:
            return jsonify(errors=errors), 400
        summary = {k: v for k, v in result["summary"].items() if not isinstance(v, dict)}
        with store.connect() as con:
            n = con.execute("SELECT COUNT(*) FROM saved WHERE owner = ?", (g.owner,)).fetchone()[0]
            if body.get("id") and str(body["id"]).isdigit():         # update my existing calculation
                cur = con.execute("UPDATE saved SET name = ?, inputs = ?, summary = ?, currency = ?, updated_at = ? "
                                  "WHERE id = ? AND owner = ?", (name, json.dumps(inputs), json.dumps(summary),
                                                                 currency, now(), int(body["id"]), g.owner))
                if cur.rowcount == 0:
                    return jsonify(error=T("Calculation not found.")), 404
                return jsonify(ok=True, id=int(body["id"]), name=name, updated=True)
            if n >= 200:
                return jsonify(error=T("You can keep up to 200 calculations. Delete some old ones first.")), 400
            cur = con.execute("INSERT INTO saved (owner, kind, name, inputs, summary, currency, created_at, updated_at) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (g.owner, kind, name, json.dumps(inputs),
                                                                  json.dumps(summary), currency, now(), now()))
            return jsonify(ok=True, id=cur.lastrowid, name=name, updated=False)

    @app.route("/saved/<int:sid>/rename", methods=["POST"])
    def saved_rename(sid):
        name = " ".join((request.form.get("name") or "").split())[:60]
        if len(name) < 2:
            flash(T("Name must have at least 2 characters."), "error")
        else:
            with store.connect() as con:
                if con.execute("UPDATE saved SET name = ?, updated_at = ? WHERE id = ? AND owner = ?",
                               (name, now(), sid, g.owner)).rowcount == 0:
                    abort(404)
            flash(T("Renamed."), "success")
        return redirect(url_for("saved_list"))

    @app.route("/saved/<int:sid>/delete", methods=["POST"])
    def saved_delete(sid):
        with store.connect() as con:
            if con.execute("DELETE FROM saved WHERE id = ? AND owner = ?", (sid, g.owner)).rowcount == 0:
                abort(404)
        flash(T("Calculation deleted."), "success")
        return redirect(url_for("saved_list"))

    @app.route("/saved/delete-all", methods=["POST"])
    def saved_delete_all():
        with store.connect() as con:
            n = con.execute("DELETE FROM saved WHERE owner = ?", (g.owner,)).rowcount
        flash(T("{0} calculations deleted.", n), "success")
        return redirect(url_for("saved_list"))

    # ---------------------------------------------------------------- public API v1 (for other programs)
    import api
    api.register(app, store, calcs, run, fx)

    import admin
    admin.register(app, store, acc, fx, calcs)

    # ---------------------------------------------------------------- errors
    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify(error=T("Not found.")), 404
        return render_template("error.html", code=404, text=T("This page does not exist.")), 404

    @app.errorhandler(400)
    def bad(e):
        return render_template("error.html", code=400, text=T("This form expired. Please go back and reload the page.")), 400

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("error.html", code=403, text=T("This page is not for your role.")), 403

    @app.errorhandler(413)
    def too_big(e):
        return render_template("error.html", code=413, text=T("The file is too big.")), 413

    @app.errorhandler(500)
    def server_error(e):
        store.log_error(request.path, repr(getattr(e, "original_exception", e)))
        return render_template("error.html", code=500, text=T("Something went wrong on our side. Please try again.")), 500

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    create_app().run(debug=os.environ.get("FLASK_DEBUG") == "1")
