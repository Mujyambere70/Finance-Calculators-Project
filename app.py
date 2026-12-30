"""
CalcWise - finance calculators web app (Flask), version 1.5.

Run:  pip install -r requirements.txt
      python app.py      ->  http://127.0.0.1:5000        back office: /admin

The maths is in calculators.py and taxes.py. The page sends the form to /api/calc/<kind> while you type
and draws the answer, the chart and the schedule. Version 1.2 adds: the website managed by staff (admin.py),
free accounts so saved calculations follow you, tax calculators for Rwanda and Russia, a comparison of two
plans, a range of outcomes for investments, an inflation calculator, PDF reports, a QR code made on the
server, rate alerts, English / Russian / French, a public API with limits, a status page and PostgreSQL.
Version 1.3 adds: site settings, maintenance mode, forgotten-password links, e-mail (mailer.py), the QR code maker
with 37 kinds (qrcodes.py), What if?, tax for Kenya, Uganda and India, unique visitors, and a back office where the
administrator manages everything, also his own profile.
Version 1.4 adds: a background worker (jobs.py) that sends e-mails and Telegram alerts with retries, Tanzania and
Nigeria tax, India's old regime and surcharge, allowances and benefits in kind, real past returns for investments,
debt payoff, rent-or-buy, budget and VAT calculators, dynamic QR codes, notes, tags and share links, embeddable
calculators, developer API keys, near-live free exchange rates, translation review, dark mode, an offline page,
gzip compression and browser caching (v4.py).
"""

import base64
import hashlib
import json
import logging
import os
import secrets
import time
from datetime import datetime

import segno
from flask import (Flask, Response, abort, flash, g, jsonify, redirect, render_template, request, session,
                   url_for)

import gzip

import i18n
from accounts import Accounts, new_totp_secret, owner_of
from calculators import COMPARABLE, CalcError, calculate, compare
from countries import COUNTRY_LIST
from forms import CURRENCIES, CURRENCY_GROUPS, CURRENCY_INFO, CURRENCY_LOCALES, SUMMARY, calcs_with
from generators import (EMAIL_TYPES, PASSPORT_FORMATS, GenError, generate, phonenumbers as PHONE_LIB,
                        totp_state, totp_verify)
from i18n import T
import mailer
import qrcodes
from pdfreport import calc_pdf
from rates import RatesUnavailable, RateService
from scientific import SciError, convert, evaluate
from store import LANGS, Store, StoreError, now
from taxes import income_tax
import jobs
import sms
import social
import telegram
import v4
import v15
import v16

BASE = os.path.dirname(os.path.abspath(__file__))
OWNER_COOKIE = "cw_owner"
VERSION = "1.6"
ASSET_VERSION = "1.6.2"          # changes when the files change, so browsers do not keep old styles and scripts
LIMITS = {"api": (120, 60), "login": (10, 600), "register": (5, 3600), "contact": (5, 3600), "pdf": (20, 60),
          "api_key": (600, 60),
          # version 1.6
          "scan": (20, 600), "market": (60, 60), "event_signup": (10, 3600), "chat": (20, 60), "checkin": (300, 60)}
GZIP_TYPES = ("text/html", "text/css", "application/javascript", "application/json", "image/svg+xml", "text/csv",
              "application/manifest+json", "text/plain")
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'")
CSP_EMBED = CSP.replace("frame-ancestors 'none'", "frame-ancestors *")       # version 1.4: /embed/... may sit in an iframe
# version 1.6: OpenCV.js and Tesseract.js compile WebAssembly (and OpenCV's bindings make small functions when they
# start), and the camera pages need the camera. Only these pages get the wider rules.
WASM_PATHS = ("/scan", "/vision", "/checkin/", "/vendor/")
CAMERA_PATHS = ("/scan", "/vision", "/checkin/", "/qr/read")
CSP_WASM = CSP.replace("script-src 'self'", "script-src 'self' 'wasm-unsafe-eval' 'unsafe-eval'") \
    .replace("img-src 'self' data:", "img-src 'self' data: blob:").replace("connect-src 'self'", "connect-src 'self' data:") \
    + "; worker-src 'self' blob:"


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
    i18n.set_overrides(store.ui_overrides)               # translations changed by the staff (version 1.3)
    fx = RateService(store.db, **({"fetch": rate_fetch} if rate_fetch else {}))
    if "FX_TTL" not in os.environ:                    # the administrator chooses it on the Settings page
        fx.ttl = store.site_int("rates_minutes") * 60

    def alerts_fired(rates):
        """New rates arrived: mark the alerts that crossed their target and e-mail their owners (version 1.3)."""
        for a in acc.check_alerts(rates):
            u = acc.user(a["user_id"])
            if u and not u["disabled"]:
                body = i18n.translate_text("Your rate alert was reached: 1 {0} = {1} {2} ({3} {4}).", u["lang"])
                body = body.replace("{0}", a["src"]).replace("{1}", f"{a['last_rate']:,.4f}").replace("{2}", a["dst"]) \
                    .replace("{3}", i18n.translate_text(a["direction"], u["lang"])).replace("{4}", f"{a['target']:,.4f}")
                subject = i18n.translate_text("Rate alert", u["lang"]) + f": {a['src']} → {a['dst']}"
                channel = u.get("alert_channel") or "email"
                to_tg = channel in ("telegram", "both") and u.get("telegram_chat") and store.site("telegram_alerts")
                if to_tg:                                      # version 1.4: Telegram, through the same outbox
                    telegram.queue(store, u["telegram_chat"], subject, body)
                phone = u.get("phone") if u.get("phone_verified") else ""          # version 1.5: SMS and WhatsApp
                to_sms = bool(phone and u.get("sms_alerts") and store.site("sms_alerts") and sms.sms_configured())
                to_wa = bool(phone and u.get("whatsapp_alerts") and store.site("whatsapp_alerts") and sms.whatsapp_configured())
                if to_sms:
                    sms.queue(store, phone, subject, body, "sms")
                if to_wa:
                    sms.queue(store, phone, subject, body, "whatsapp")
                if u.get("email_alerts", 1) and u.get("email_verified", 1) and \
                        (channel in ("email", "both") or not (to_tg or to_sms or to_wa)):
                    mailer.send(store, u["email"], subject, body, "alert")
        return True

    fx.on_new_rates = alerts_fired
    fx.live = lambda: bool(store.site("live_rates"))          # version 1.4: near-live free rates (Coinbase)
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
        n = store.site_int("limit_" + kind) if "limit_" + kind in store.site() else n   # set on the Settings page
        return not store.rate_ok(f"{kind}:{client_ip()}", n, seconds)

    def calcs():
        if "calcs" not in g:
            g.calcs = calcs_with(store.calc_settings())
            sets = store.return_sets(True)                   # version 1.4: the data sets the administrator keeps
            for f in g.calcs["investment"]["fields"]:
                if f["name"] == "returns_set" and sets:
                    f["options"] = [(r["code"], r["name"]) for r in sets]
                    if f["default"] not in {r["code"] for r in sets}:
                        f["default"] = sets[0]["code"]
        return g.calcs

    def visible_calcs():
        return {k: c for k, c in calcs().items() if not c["hidden"]}

    def run(kind, data):
        try:
            if kind.startswith("tax-"):
                return tax_result(kind, data), None
            if kind == "investment" and data.get("model") == "history":     # version 1.4: real past returns
                data = dict(data, _history=store.return_set(data.get("returns_set") or "sp500"))
            return calculate(kind, data), None
        except CalcError as e:
            return None, {e.field: T(e.message)}

    def tax_result(kind, data):
        """One tax calculator. India (version 1.4) has two regimes: the chosen one is worked out, and the other one
        for the same gross salary, so the page can say which regime leaves more money."""
        calc, tables = calcs()[kind], store.tax_tables()
        regimes = {k: v for k, v in (calc.get("regimes") or {}).items() if v in tables}
        if not regimes:
            return income_tax(data, tables.get(calc["tax"]))
        regime = data.get("regime") if data.get("regime") in regimes else next(iter(regimes))
        res = income_tax(data, tables[regimes[regime]])
        res["summary"]["regime"] = regime
        for name, code in regimes.items():
            if name != regime:
                other = income_tax(dict(data, amount=res["summary"]["gross"], amount_type="gross"), tables[code])["summary"]
                res["summary"]["other_regime"] = {"regime": name, "tax": other["tax"], "net": other["net"],
                                                  "better": "this" if res["summary"]["net"] >= other["net"] else name}
        return res

    def current_user():
        if "user" not in g:
            g.user = acc.user(session["uid"]) if session.get("uid") else None
            if g.user and (g.user["disabled"] or session.get("uv", 1) != g.user.get("session_ver", 1)):
                session.pop("uid", None)                 # switched off, or "sign out everywhere" was used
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
        on = store.site("langs_enabled").split(",")
        lang = session.get("lang") or (user["lang"] if user else None)
        if not lang:
            lang = request.accept_languages.best_match(on) or store.site("default_lang") or "en"
        g.lang = lang if lang in LANGS and lang in on else "en"
        g.staff_here = bool(session.get("staff_id"))
        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(16)
        # Telegram is checked by its secret; Apple's sign-in answer (a POST from its own site) by the state in sso.py
        if request.method == "POST" and not request.path.startswith(("/api/v1/", "/telegram/", "/auth/apple/callback")):
            token = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token")
            if not token or not secrets.compare_digest(token, session["csrf"]):
                if request.path.startswith("/api/"):
                    return jsonify(error=T("Page expired - please reload.")), 400
                abort(400)
        g.api_key = None
        if request.path.startswith("/api/v1/") and request.headers.get("X-API-Key"):     # version 1.4: developer keys
            g.api_key = store.check_api_key(request.headers["X-API-Key"].strip())
            if not g.api_key:
                return jsonify(error=T("This API key is not valid or was revoked.")), 401
            if not store.rate_ok(f"key:{g.api_key['id']}", store.site_int("limit_api_key"), 60):
                return jsonify(error=T("Too many requests. Please wait a minute.")), 429
        elif request.path.startswith("/api/") and request.path not in ("/api/rates", "/api/openapi.json") and limited("api"):
            return jsonify(error=T("Too many requests. Please wait a minute.")), 429
        free = request.path.startswith(("/admin", "/static", "/health", "/brand", "/i18n", "/lang"))
        if store.site("maintenance") and not free and not g.staff_here:          # maintenance mode (version 1.3)
            if request.path.startswith("/api/"):
                return jsonify(error=store.site("maintenance_text")), 503
            return render_template("maintenance.html", text=store.site("maintenance_text")), 503
        if request.method == "GET" and not free and not request.path.startswith("/api/"):   # unique visitors a day, no personal data
            store.count_visitor(hashlib.sha256((g.owner_cookie + app.config["SECRET_KEY"][:8]).encode()).hexdigest()[:20])

    @app.after_request
    def after(resp):
        if g.get("new_owner"):
            resp.set_cookie(OWNER_COOKIE, g.owner_cookie, max_age=3 * 365 * 24 * 3600, httponly=True, samesite="Lax",
                            secure=app.config["SESSION_COOKIE_SECURE"])
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        embed = request.path.startswith("/embed/")
        resp.headers["Content-Security-Policy"] = CSP_EMBED if embed else CSP_WASM if request.path.startswith(WASM_PATHS) else CSP
        if not embed:
            resp.headers["X-Frame-Options"] = "DENY"
        camera = "(self)" if request.path.startswith(CAMERA_PATHS) else "()"
        resp.headers["Permissions-Policy"] = f"camera={camera}, microphone=(), geolocation=()"
        if app.config["SESSION_COOKIE_SECURE"]:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000"
        if resp.mimetype == "text/html" and g.get("lang", "en") != "en" and not resp.direct_passthrough:
            # version 1.3: the back office is translated too
            resp.set_data(i18n.translate_html(resp.get_data(as_text=True), g.lang))
        return speed_up(resp)

    def speed_up(resp):
        """Version 1.4: static files are cached for a week (the ?v= in their address changes with every version),
        and text answers over 1 KB are compressed with gzip when the browser accepts it (about 4 times smaller)."""
        if request.path.startswith("/static/") and resp.status_code == 200:
            resp.headers["Cache-Control"] = "public, max-age=604800" if request.args.get("v") else "public, max-age=3600"
        if (resp.status_code == 200 and not resp.direct_passthrough and resp.mimetype in GZIP_TYPES
                and "gzip" in request.headers.get("Accept-Encoding", "") and "Content-Encoding" not in resp.headers):
            data = resp.get_data()
            if len(data) > 1024:
                resp.set_data(gzip.compress(data, compresslevel=6))
                resp.headers["Content-Encoding"] = "gzip"
                resp.headers["Content-Length"] = str(len(resp.get_data()))
                resp.vary.add("Accept-Encoding")
        return resp

    @app.url_defaults
    def static_version(endpoint, values):
        """/static/app.js?v=4.0 - a new version gets new addresses, so the week-long browser cache is safe."""
        if endpoint == "static" and "v" not in values:
            values["v"] = ASSET_VERSION

    @app.context_processor
    def globals_():
        with store.connect() as con:
            n = con.execute("SELECT COUNT(*) FROM saved WHERE owner = ?", (g.owner,)).fetchone()[0]
        texts = store.texts(g.lang)
        cfg = store.site()
        return {"CFG": cfg, "SOCIAL": store.social_links(), "LANGS_ON": {k: v for k, v in LANGS.items() if k in cfg["langs_enabled"].split(",")},
                "QR_ON": len([c for c in cfg["qr_categories_off"].split(",") if c.strip() in qrcodes.CATEGORIES]) < len(qrcodes.CATEGORIES),
                "cur_name": lambda code: i18n.currency_name(code, g.lang),
                "country_name": lambda code, name: i18n.country_name(code, name, g.lang), "CALCS": visible_calcs(), "ALL_CALCS": calcs(), "CURRENCIES": CURRENCIES,
                "CURRENCY_GROUPS": CURRENCY_GROUPS, "CURRENCY_LOCALES": CURRENCY_LOCALES,
                "csrf_token": session.get("csrf", ""), "saved_count": n, "year": datetime.now().year,
                "SITE": texts, "LANG": g.lang, "LANGS": LANGS, "USER": current_user(),
                "NOTICES": store.notices(g.lang), "FOOTER_PAGES": [p for p in store.pages(True) if p["in_footer"]],
                "DEFAULT_CURRENCY": (current_user() or {}).get("currency") or texts.get("default_currency", "RWF"),
                "COMPARABLE": COMPARABLE, "VERSION": VERSION, "T": T, "EMBED": g.get("embed", False),
                "TG_ON": telegram.configured() and bool(cfg.get("telegram_alerts")),
                "TAX_KINDS": [k for k in calcs() if k.startswith("tax-")]}

    # ---------------------------------------------------------------- pages
    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/lang/<code>")
    def set_lang(code):
        if code in LANGS and code in store.site("langs_enabled").split(","):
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
                saved_inputs = json.loads(row["inputs"])
                values.update(saved_inputs)
                if kind == "tax-rw" and not saved_inputs.get("payroll_year"):
                    year = str(row["created_at"])[:4]
                    if year in ("2025", "2026"):
                        values["payroll_year"] = year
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
        info = {k: dict(v, name=i18n.currency_name(k, g.lang)) for k, v in CURRENCY_INFO.items()}
        return render_template("converter.html", INFO=info, PAIRS=store.quick_pairs())

    @app.route("/scientific")
    def scientific():
        return render_template("scientific.html")

    GEN_TOOLS = {"otp": "OTP & authenticator", "password": "Password", "email": "Email",
                 "phone": "Phone number", "passport": "Passport number"}

    @app.route("/generators")
    @app.route("/generators/<tool>")
    def generators(tool="otp"):
        if tool == "qr":                                  # one place for QR codes: the QR section
            return redirect(url_for("qr_page"), 301)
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
        name = store.site("site_name") or "CalcWise"
        icon = [{"src": url_for("static", filename="img/logo.png"), "sizes": "512x512", "type": "image/png"}]
        data = {"name": name, "short_name": name[:12], "start_url": "/?source=app", "scope": "/", "display": "standalone",
                "background_color": "#f6f8fb", "theme_color": "#0f172a", "id": "/", "lang": "en",
                "description": store.site("meta_description"),
                "icons": icon + [{"src": url_for("static", filename="img/logo.png"), "sizes": "512x512", "type": "image/png",
                                  "purpose": "maskable"}],
                # version 1.4: long-press the app icon to open these at once
                "shortcuts": [{"name": T("Currency converter"), "url": "/converter", "icons": icon},
                              {"name": T("Home loan calculator"), "url": "/calculator/bond", "icons": icon},
                              {"name": T("Debt payoff planner"), "url": "/calculator/debt-payoff", "icons": icon},
                              {"name": T("My calculations"), "url": "/saved", "icons": icon}]}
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
        if not store.site("registration_open"):
            flash(T("New accounts are closed for now. You can still use every calculator."), "error")
            return redirect(url_for("login"))
        if request.method == "POST":
            if limited("register"):
                flash(T("Too many new accounts from this network. Please try again later."), "error")
                return render_template("register.html", form=request.form), 429
            try:
                uid, moved = acc.register(request.form, g.owner_cookie)
                if store.site("email_verify"):                     # version 1.5: confirm the e-mail address
                    with store.connect() as c:
                        c.execute("UPDATE users SET email_verified = 0 WHERE id = ?", (uid,))
                    app.send_verify(acc.user(uid))
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("register.html", form=request.form), 400
            session.clear()
            session["uid"], session["csrf"], session["uv"] = uid, secrets.token_hex(16), 1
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
            session["uv"] = user.get("session_ver", 1)
            if lang:
                session["lang"] = lang
            flash(T("Welcome back, {0}!", user["name"]) + (" " + T("{0} saved calculation(s) moved into your account.", moved) if moved else ""), "success")
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("saved_list"))
        pending = session.get("pending_login")             # version 1.5: a passkey without fingerprint still asks the code
        need = bool(request.args.get("code") and pending and time.time() - pending["t"] < 300)
        return render_template("login.html", need_code=need, email="")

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
                    if not acc.confirms(user, request.form.get("password", "")):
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
                elif action == "email_alerts":
                    acc.set_email_alerts(user["id"], request.form.get("on") == "1")
                    flash(T("Your e-mail choice was saved."), "success")
                elif action == "telegram_code":                         # version 1.4
                    session["tg_code"] = store.telegram_code(user["id"])
                elif action == "telegram_unlink":
                    store.unlink_telegram(user["id"])
                    flash(T("Telegram is disconnected."), "success")
                elif action == "alert_channel":
                    store.set_alert_channel(user["id"], request.form.get("channel"))
                    flash(T("Your choice was saved."), "success")
                elif action == "api_key_new":
                    session["new_api_key"] = store.create_api_key(user["id"], request.form.get("name"))
                elif action == "api_key_revoke":
                    store.revoke_api_key(user["id"], int(request.form.get("id", 0) or 0))
                    flash(T("The API key was revoked. Programs that use it stop working."), "success")
                elif action == "sign_out_all":
                    acc.bump_session("users", user["id"])
                    session.clear()
                    flash(T("You are signed out on every device."), "success")
                    return redirect(url_for("login"))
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
        tg = {"on": telegram.configured() and bool(store.site("telegram_alerts")), "bot": telegram.bot_name(),
              "code": session.pop("tg_code", None)}
        return render_template("account.html", user=user, alerts=acc.alerts(user["id"]), totp=totp, n_saved=n_saved,
                               tg=tg, keys=store.api_keys(user["id"]), new_key=session.pop("new_api_key", None),
                               INFO=CURRENCY_INFO, signin=app.social.methods(user["id"]))

    @app.route("/account/my-data.json")
    def my_data():
        need = login_required()
        if need:
            return need
        resp = Response(json.dumps(acc.export(current_user()["id"]), ensure_ascii=False, indent=1),
                        mimetype="application/json")
        resp.headers["Content-Disposition"] = "attachment; filename=calcwise-my-data.json"
        return resp

    # ---------------------------------------------------------------- forgotten password (version 1.3)
    def send_reset(table, email, endpoint):
        person = acc.find_for_reset(table, email)
        if person and not person.get("disabled") and person.get("active", 1):
            token = store.new_reset_token(table, person["id"])
            link = url_for(endpoint, token=token, _external=True)
            lang = person.get("lang") or g.lang
            body = i18n.translate_text("Open this link within one hour to choose a new password:", lang) + "\n" + link + "\n\n" + \
                i18n.translate_text("If you did not ask for it, do nothing - your password stays the same.", lang)
            mailer.send(store, person["email"], i18n.translate_text("A new password for {0}", lang).replace("{0}", store.site("site_name")),
                        body, "reset")

    @app.route("/forgot", methods=["GET", "POST"])
    def forgot():
        if request.method == "POST":
            if limited("login"):
                flash(T("Too many sign-in attempts from this network. Please wait 10 minutes."), "error")
                return render_template("forgot.html", staff=False), 429
            send_reset("users", request.form.get("email", ""), "reset_password")
            flash(T("If an account uses this e-mail, a link to choose a new password was sent to it."), "success")
            return redirect(url_for("login"))
        return render_template("forgot.html", staff=False)

    @app.route("/reset/<token>", methods=["GET", "POST"])
    def reset_password(token):
        found = store.use_reset_token(token, consume=False)
        if not found or found[0] != "users":
            flash(T("This link is not valid any more. Please ask for a new one."), "error")
            return redirect(url_for("forgot"))
        if request.method == "POST":
            try:
                acc.reset_password("users", found[1], request.form.get("new"), request.form.get("new2"))
            except StoreError as e:
                flash(T(str(e)), "error")
                return render_template("reset.html", staff=False), 400
            store.use_reset_token(token)
            flash(T("Your new password is saved. Please sign in."), "success")
            return redirect(url_for("login"))
        return render_template("reset.html", staff=False)

    app.send_reset = send_reset

    @app.route("/brand/logo.png")
    def brand_logo():
        data = store.site("logo")
        if not data:
            return redirect(url_for("static", filename="img/logo.png"))
        resp = Response(base64.b64decode(data), mimetype="image/png")
        resp.headers["Cache-Control"] = "public, max-age=300"
        return resp

    # ---------------------------------------------------------------- QR codes (version 1.3: 37 kinds, styles, saving)
    def qr_off():
        return {c.strip() for c in store.site("qr_categories_off").split(",") if c.strip()}

    @app.route("/qr")
    @app.route("/qr/<category>")
    def qr_page(category="url"):
        off = qr_off()
        if category not in qrcodes.CATEGORIES or category in off:
            abort(404)
        group, icon, label, fields = qrcodes.CATEGORIES[category]
        saved = store.qr_list(g.owner)
        values, style, name = {f["name"]: f["default"] for f in fields}, dict(qrcodes.STYLE_DEFAULTS, dark=store.site("qr_default_color")), ""
        load = request.args.get("load", type=int)
        item = next((q for q in saved if q["id"] == load and q["category"] == category), None)
        if item:                                           # open a saved QR code again
            values.update({k: str(v) for k, v in item["data"].items() if k in values})
            style.update({k: str(v) for k, v in item["style"].items() if k in style})
            name = item["name"]
        return render_template("qr.html", category=category, icon=icon, label=label, fields=fields, group=group,
                               values=values, style=style, name=name, CATS=qrcodes.CATEGORIES,
                               GROUPS=qrcodes.categories(off), n_categories=len(qrcodes.CATEGORIES) - len(off),
                               saved=saved, default_color=store.site("qr_default_color"), calc_list=visible_calcs())

    def qr_request():
        body = request.get_json(silent=True) if request.is_json else None
        if body is None:
            body = {k: v for k, v in request.form.items()}
            body = {"category": body.get("category"), "data": {k[2:]: v for k, v in body.items() if k.startswith("d_")},
                    "style": {k[2:]: v for k, v in body.items() if k.startswith("s_")}, "format": body.get("format", "png"),
                    "logo": body.get("logo", "")}
        category = body.get("category")
        if category in qr_off():
            raise qrcodes.QRError("category", "This kind of QR code is switched off.")
        text = qrcodes.payload(category, body.get("data") or {}, request.host_url, calcs())
        st = qrcodes.style_of(body.get("style") or {})
        logo = None
        if body.get("logo"):
            try:
                logo = base64.b64decode(str(body["logo"]).split(",", 1)[-1], validate=True)
            except (ValueError, TypeError):
                raise qrcodes.QRError("logo", "The logo must be a PNG or JPG picture.")
            if len(logo) > 300_000:
                raise qrcodes.QRError("logo", "The logo is too big (300 KB at most).")
        return body, category, text, st, logo

    @app.route("/api/qr/preview", methods=["POST"])
    def api_qr_preview():
        try:
            body, category, text, st, logo = qr_request()
            out = qrcodes.preview(text, st, logo)
        except qrcodes.QRError as e:
            return jsonify(error=T(str(e)), field=e.field), 400
        if body.get("count"):
            store.count_use("qr-" + category)
        out["text"] = text
        return jsonify(out)

    @app.route("/api/qr/download", methods=["POST"])
    def api_qr_download():
        try:
            body, category, text, st, logo = qr_request()
            data, mime, ext = qrcodes.render(text, st, body.get("format", "png"), logo)
        except qrcodes.QRError as e:
            return jsonify(error=T(str(e)), field=e.field), 400
        store.count_use("qr-download")
        resp = Response(data, mimetype=mime)
        resp.headers["Content-Disposition"] = f"attachment; filename=qr_{category}.{ext}"
        return resp

    @app.route("/api/qr/batch", methods=["POST"])
    def api_qr_batch():
        category = request.form.get("category") if request.form.get("category") in ("url", "text") else "url"
        try:
            data, n = qrcodes.batch_zip(request.form.get("lines", ""), category,
                                        qrcodes.style_of({k[2:]: v for k, v in request.form.items() if k.startswith("s_")}))
        except qrcodes.QRError as e:
            flash(T(str(e)), "error")
            return redirect(url_for("qr_page", category=category))
        store.count_use("qr-batch")
        resp = Response(data, mimetype="application/zip")
        resp.headers["Content-Disposition"] = f"attachment; filename=qr_codes_{n}.zip"
        return resp

    @app.route("/api/qr/save", methods=["POST"])
    def api_qr_save():
        try:
            body, category, text, st, logo = qr_request()
            qid = store.qr_save(g.owner, body.get("name"), category, body.get("data") or {}, st)
        except qrcodes.QRError as e:
            return jsonify(error=T(str(e)), field=e.field), 400
        except StoreError as e:
            return jsonify(error=T(str(e))), 400
        return jsonify(ok=True, id=qid)

    @app.route("/qr/saved/<int:qid>/delete", methods=["POST"])
    def qr_delete(qid):
        if not store.qr_delete(g.owner, qid):
            abort(404)
        flash(T("QR code deleted."), "success")
        return redirect(request.referrer if (request.referrer or "").startswith(request.host_url) else url_for("qr_page"))

    # ---------------------------------------------------------------- what if? (version 1.3)
    WHATIF = {"investment": ["rate", "years", "monthly_deposit", "principal", "inflation"],
              "bond": ["rate", "term", "deposit", "extra"], "loan": ["rate", "months", "amount", "fee"],
              "savings-goal": ["rate", "years", "target"], "retirement": ["return_before", "retire_age", "monthly"],
              "inflation": ["rate", "years"], "rent-vs-buy": ["rate", "horizon", "price_growth", "invest_return", "rent"],
              "debt-payoff": ["extra"]}

    @app.route("/what-if")
    @app.route("/what-if/<kind>")
    def what_if(kind="loan"):
        if kind not in WHATIF or calcs()[kind]["hidden"]:
            abort(404)
        calc = calcs()[kind]
        values = {f["name"]: f.get("default", "") for f in calc["fields"]}
        values.update({k: v for k, v in request.args.items() if k in values})
        by_name = {f["name"]: f for f in calc["fields"]}
        fields = [by_name[n] for n in WHATIF[kind] if n in by_name]          # the most useful value first
        main = {"investment": "final_value", "bond": "monthly_payment", "loan": "monthly_payment", "savings-goal": "monthly_saving",
                "retirement": "at_retirement", "inflation": "future_price", "rent-vs-buy": "buy_worth", "debt-payoff": "total_interest"}
        return render_template("whatif.html", kind=kind, calc=calc, values=values, fields=fields, KINDS=WHATIF, SUMMARY=SUMMARY, MAIN=main)

    @app.route("/api/whatif/<kind>", methods=["POST"])
    def api_whatif(kind):
        if kind not in WHATIF:
            return jsonify(error=T("Unknown calculator.")), 404
        body = request.get_json(silent=True) or {}
        field = body.get("field")
        if field not in WHATIF[kind]:
            return jsonify(error=T("Please choose a value to change.")), 400
        try:
            lo, hi = float(body.get("from")), float(body.get("to"))
        except (TypeError, ValueError):
            return jsonify(errors={"from": T("Numbers only.")}), 400
        if not lo < hi:
            return jsonify(errors={"to": T("'To' must be bigger than 'from'.")}), 400
        steps = 12
        inputs = clean_inputs(kind, body.get("inputs") or {})
        points = []
        for i in range(steps + 1):
            v = lo + (hi - lo) * i / steps
            if field in ("years", "term", "months", "retire_age", "horizon"):
                v = round(v)
            data = dict(inputs, **{field: v})
            if kind == "investment":
                data["volatility"] = 0                       # the plain line: fast and comparable
                data["model"] = "normal"
            result, errors = run(kind, data)
            if errors:
                continue
            points.append({"x": v, "summary": {k: val for k, val in result["summary"].items() if isinstance(val, (int, float)) and not isinstance(val, bool)}})
        if not points:
            return jsonify(errors={"to": T("No value in this range gives a result.")}), 400
        return jsonify(points=points)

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
        inputs = clean_inputs(kind, request.form.to_dict())
        currency = request.form.get("currency") if request.form.get("currency") in CURRENCY_INFO else "RWF"
        result, errors = run(kind, inputs)
        if errors:
            flash(next(iter(errors.values())), "error")
            return redirect(url_for("calculator", kind=kind))
        pdf = calc_pdf(kind, all_c[kind], inputs, result, currency, g.lang, store.site("site_name"), store.site("pdf_footer"))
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
        """A QR code made on the server (segno), so the page needs no outside library (version 1.2)."""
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
        sizes = {f["name"]: 2000 if f["type"] == "textarea" else 40 for f in calcs()[kind]["fields"]}   # version 1.4: the debts list
        return {k: str(v)[:sizes[k]] for k, v in (data or {}).items() if k in sizes}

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
        if kind == "tax-rw":
            inputs["payroll_year"] = str(summary["payroll_year"])
        with store.connect() as con:
            n = con.execute("SELECT COUNT(*) FROM saved WHERE owner = ?", (g.owner,)).fetchone()[0]
            if body.get("id") and str(body["id"]).isdigit():         # update my existing calculation
                cur = con.execute("UPDATE saved SET name = ?, inputs = ?, summary = ?, currency = ?, updated_at = ? "
                                  "WHERE id = ? AND owner = ?", (name, json.dumps(inputs), json.dumps(summary),
                                                                 currency, now(), int(body["id"]), g.owner))
                if cur.rowcount == 0:
                    return jsonify(error=T("Calculation not found.")), 404
                return jsonify(ok=True, id=int(body["id"]), name=name, updated=True)
            if n >= store.site_int("max_saved"):
                return jsonify(error=T("You can keep up to {0} calculations. Delete some old ones first.", store.site_int("max_saved"))), 400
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
            con.execute("DELETE FROM plan_entries WHERE saved_id = ?", (sid,))         # version 1.5
        flash(T("Calculation deleted."), "success")
        return redirect(url_for("saved_list"))

    @app.route("/saved/delete-all", methods=["POST"])
    def saved_delete_all():
        with store.connect() as con:
            con.execute("DELETE FROM plan_entries WHERE saved_id IN (SELECT id FROM saved WHERE owner = ?)", (g.owner,))
            n = con.execute("DELETE FROM saved WHERE owner = ?", (g.owner,)).rowcount
        flash(T("{0} calculations deleted.", n), "success")
        return redirect(url_for("saved_list"))

    # ---------------------------------------------------------------- public API v1 (for other programs)
    import api
    api.register(app, store, calcs, run, fx)

    import admin
    admin.register(app, store, acc, fx, calcs)

    v4.register(app, store, acc, calcs, run, visible_calcs)                # version 1.4 pages
    social.register(app, store, acc, limited, current_user, login_required)  # version 1.4: Google, Microsoft & co
    v15.register(app, store, acc, limited, current_user, login_required, calcs)  # version 1.5
    app.visible_calcs = visible_calcs                                            # sections.py needs the switched-on calculators
    v16.register(app, store, acc, limited, current_user, login_required)  # version 1.6: one site, eight sections
    app.scheduled = [("plan_emails", app.monthly_plan_emails, 3600),       # version 1.5: monthly e-mails of tracked plans
                     ("event_reminders", app.event_reminders, 600)]         # version 1.6: EventPass reminders
    app.worker = jobs.start(store, fx, app.scheduled)                      # e-mails, Telegram, SMS, weekly report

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
