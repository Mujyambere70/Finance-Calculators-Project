"""
v15.py - the pages and actions added in CalcWise version 1.5.

  /account/phone               phone number with a 6-digit SMS code; alerts by SMS and WhatsApp
  /saved/<id>/track            goal tracking: the real monthly deposits of a saved plan against the plan
  /passkeys/...                sign-in with a passkey (fingerprint, face or screen lock)
  /verify/<token>              confirm the e-mail address of a new account
  /widget.js                   a calculator inside another website without a frame (Shadow DOM + public API)
  /tax-tables.json             the tax tables, kept by the service worker so tax calculators work without internet
  /robots.txt, /sitemap.xml    for search engines; /.well-known/security.txt for security researchers
  /admin/launch                the launch checklist of the administrator

Also: an e-mail when an account is used on a new device, and the scheduled jobs (monthly plan e-mails).
"""

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timedelta, timezone

from flask import Response, abort, flash, g, jsonify, redirect, render_template, request, send_from_directory, session, url_for

import i18n
import mailer
import passkeys as pk
import sms
import tracking
from i18n import T
from store import StoreError, now
from taxes import rw_pension_schedule

VERIFY_DAYS = 7
NO_INDEX = ("/admin", "/api/", "/account", "/auth/", "/s/", "/q/", "/embed/", "/saved", "/reset/", "/verify/", "/passkeys/")


def verify_token(secret, uid, email, ts=None):
    ts = int(ts or time.time())
    sig = hmac.new(secret.encode(), f"verify|{uid}|{email}|{ts}".encode(), hashlib.sha256).hexdigest()[:32]
    return f"{uid}.{ts}.{sig}"


def check_verify_token(secret, token, email_of):
    try:
        uid, ts, sig = token.split(".")
        uid, ts = int(uid), int(ts)
    except ValueError:
        return None
    if time.time() - ts > VERIFY_DAYS * 86400:
        return None
    email = email_of(uid)
    if not email or not hmac.compare_digest(verify_token(secret, uid, email, ts), token):
        return None
    return uid


def register(app, store, acc, limited, current_user, login_required, calcs):

    def owner_user():
        u = current_user()
        if not u:
            abort(403)
        return u

    def rp_id():
        return app.base_url().split("://", 1)[1].split("/")[0].split(":")[0]

    def base():
        return app.base_url()

    # ---------------------------------------------------------------- what the templates need
    @app.context_processor
    def v15_context():
        return {"V15": {"sms_on": sms.sms_configured() and bool(store.site("sms_alerts")),
                        "wa_on": sms.whatsapp_configured() and bool(store.site("whatsapp_alerts")),
                        "passkeys_on": bool(store.site("passkeys")), "tracking_on": bool(store.site("goal_tracking")),
                        "trackable": tracking.KINDS, "masked": sms.masked,
                        "verify_on": bool(store.site("email_verify")) and mailer.configured()},
                "PASSKEYS": store.passkeys, "BASE_URL": base(), "JSONLD_APP": jsonld_app, "JSONLD_FAQ": jsonld_faq}

    # ---------------------------------------------------------------- structured data for search engines
    def jsonld_app():
        return {"@context": "https://schema.org", "@type": "WebApplication", "name": store.site("site_name"), "url": base() + "/",
                "description": store.site("meta_description"), "applicationCategory": "FinanceApplication",
                "operatingSystem": "Any", "inLanguage": ["en", "ru", "fr"],
                "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}}

    def jsonld_faq(items):
        strip = lambda t: re.sub(r"<[^>]+>", " ", str(t or "")).strip()
        return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": strip(f["question"]), "acceptedAnswer": {"@type": "Answer", "text": strip(f["answer"])}}
            for f in items[:50]]}

    # ---------------------------------------------------------------- e-mail check of new accounts
    def send_verify(user):
        link = base() + url_for("verify_email", token=verify_token(app.config["SECRET_KEY"], user["id"], user["email"]))
        body = i18n.translate_text("Please confirm your e-mail address for CalcWise by opening this link:", user.get("lang", "en"))
        return mailer.send(store, user["email"], i18n.translate_text("Confirm your e-mail", user.get("lang", "en")),
                           f"{body}\n\n{link}\n", "verify")

    app.send_verify = send_verify

    @app.route("/verify/<token>")
    def verify_email(token):
        def email_of(uid):
            u = acc.user(uid)
            return u["email"] if u else None
        uid = check_verify_token(app.config["SECRET_KEY"], token, email_of)
        if not uid:
            flash(T("This link is not valid any more. Sign in and ask for a new one on My account."), "error")
            return redirect(url_for("login"))
        with store.connect() as c:
            c.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (uid,))
        flash(T("Thank you - your e-mail address is confirmed."), "success")
        return redirect(url_for("account") if current_user() else url_for("login"))

    # ---------------------------------------------------------------- a notice when the account is used on a new device
    @app.before_request
    def new_device():
        uid = session.get("uid")
        if not uid or session.get("dev_ok") == uid or request.path.startswith("/static/"):
            return
        session["dev_ok"] = uid
        dev = request.cookies.get("cw_dev") or g.setdefault("new_dev", secrets.token_hex(16))
        h = hashlib.sha256((dev + app.config["SECRET_KEY"][:8]).encode()).hexdigest()[:16]
        if store.remember_device(uid, h) and store.site("signin_notice"):
            u = acc.user(uid)
            if u:
                agent = (request.user_agent.string or "")[:120]
                lang = u.get("lang", "en")
                body = "\n".join([i18n.translate_text("Your CalcWise account was just used on a new device or browser.", lang),
                                  "", f"{now()} UTC · {agent}", "",
                                  i18n.translate_text("If this was not you, change your password and press \"Sign out everywhere\" on My account.", lang)])
                mailer.send(store, u["email"], i18n.translate_text("New sign-in to your CalcWise account", lang), body, "notice")

    @app.after_request
    def device_cookie(resp):
        if g.get("new_dev"):
            resp.set_cookie("cw_dev", g.new_dev, max_age=3 * 365 * 86400, httponly=True, samesite="Lax",
                            secure=bool(os.environ.get("FLY_APP_NAME")))
        return resp

    # ---------------------------------------------------------------- phone, SMS and WhatsApp
    @app.route("/account/phone", methods=["POST"])
    def account_phone():
        need = login_required()
        if need:
            return need
        user = owner_user()
        action = request.form.get("action")
        try:
            if action == "set":
                if not (sms.sms_configured() or sms.whatsapp_configured()):
                    raise StoreError("SMS are not switched on for this website yet.")
                number = sms.normalize(request.form.get("phone"), request.form.get("region") or "RW")
                store.set_phone(user["id"], number)
                code = store.new_phone_code(user["id"])
                sms.queue(store, number, "", i18n.translate_text("Your CalcWise code is {0}. It is valid 10 minutes.", user["lang"])
                          .replace("{0}", code), "sms", "code")
                flash(T("We sent a 6-digit code to your phone. Type it here."), "success")
            elif action == "code":
                if not user.get("phone"):
                    raise StoreError("Please type your phone number.")
                code = store.new_phone_code(user["id"])
                sms.queue(store, user["phone"], "", i18n.translate_text("Your CalcWise code is {0}. It is valid 10 minutes.", user["lang"])
                          .replace("{0}", code), "sms", "code")
                flash(T("A new code is on the way."), "success")
            elif action == "verify":
                store.verify_phone(user["id"], request.form.get("code"))
                flash(T("Your phone number is confirmed. Rate alerts will also come by SMS."), "success")
            elif action == "alerts":
                store.set_phone_alerts(user["id"], request.form.get("sms") == "1", request.form.get("whatsapp") == "1")
                flash(T("Your choice was saved."), "success")
            elif action == "remove":
                store.remove_phone(user["id"])
                flash(T("Your phone number was removed."), "success")
            elif action == "verify_email":
                if user.get("email_verified"):
                    raise StoreError("Your e-mail address is already confirmed.")
                if not store.rate_ok(f"verifymail:{user['id']}", 3, 3600):
                    raise StoreError("Too many e-mails were sent. Please wait an hour.")
                send_verify(user)
                flash(T("We sent you a new link. Please look in your e-mail."), "success")
        except (StoreError, sms.SmsError) as e:
            flash(T(str(e)), "error")
        return redirect(url_for("account") + "#alerts")

    # ---------------------------------------------------------------- goal tracking
    @app.route("/saved/<int:sid>/track", methods=["GET", "POST"])
    def track(sid):
        if not store.site("goal_tracking"):
            abort(404)
        item = store.track_get(g.owner, sid)
        if not item:
            abort(404)
        inputs = json.loads(item["inputs"] or "{}")
        plan = tracking.plan_of(item["kind"], inputs)
        if not plan:
            flash(T("Only savings goal, investment and retirement plans can be tracked."), "error")
            return redirect(url_for("saved_list"))
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "start":
                    store.track_start(g.owner, sid, request.form.get("month"))
                elif action == "entry":
                    store.track_entry(g.owner, sid, request.form.get("month"), request.form.get("deposit"),
                                      request.form.get("balance"), request.form.get("note", ""))
                    flash(T("Saved."), "success")
                elif action == "delete" and request.form.get("id", "").isdigit():
                    store.track_entry_delete(g.owner, sid, int(request.form["id"]))
                elif action == "remind":
                    if not current_user():
                        raise StoreError("Sign in to get a monthly e-mail.")
                    store.track_remind(g.owner, sid, request.form.get("on") == "1")
                    flash(T("Your choice was saved."), "success")
                elif action == "stop":
                    store.track_stop(g.owner, sid)
                    flash(T("Tracking stopped. The plan itself is still saved."), "success")
                    return redirect(url_for("saved_list"))
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("track", sid=sid))
        item = store.track_get(g.owner, sid)
        prog = tracking.progress(plan, item["track_start"], item["entries"]) if item["track_start"] else None
        this_month = date.today().strftime("%Y-%m")
        return render_template("track.html", item=item, plan=plan, prog=prog, this_month=this_month,
                               chart=tracking.chart_svg(prog["rows"]) if prog else "",
                               calc=calcs().get(item["kind"]), user=current_user())

    # ---------------------------------------------------------------- passkeys
    def passkeys_on():
        if not store.site("passkeys"):
            abort(404)

    @app.route("/passkeys/register/options", methods=["POST"])
    def passkey_reg_options():
        passkeys_on()
        user = current_user()
        if not user:
            return jsonify(error=T("Please sign in first.")), 403
        saved = pk.new_challenge()
        session["pk_reg"] = saved
        return jsonify(pk.registration_options(saved, rp_id(), store.site("site_name"), user["id"], user["email"],
                                               user["name"], store.passkey_ids(user["id"])))

    @app.route("/passkeys/register", methods=["POST"])
    def passkey_register():
        passkeys_on()
        user = current_user()
        if not user:
            return jsonify(error=T("Please sign in first.")), 403
        try:
            challenge = pk.check_challenge(session.pop("pk_reg", None))
            body = request.get_json(silent=True) or {}
            cred = pk.verify_registration(body.get("credential") or {}, challenge, base(), rp_id())
            store.passkey_add(user["id"], cred, (body.get("name") or "")[:60] or T("Passkey"))
        except (pk.PasskeyError, StoreError) as e:
            return jsonify(error=T(str(e))), 400
        store.audit(user["email"], "Passkey added", str(user["id"]))
        return jsonify(ok=True, message=T("Your passkey is saved. Next time, sign in with it."))

    @app.route("/passkeys/login/options", methods=["POST"])
    def passkey_login_options():
        passkeys_on()
        if limited("login"):
            return jsonify(error=T("Too many sign-in attempts from this network. Please wait 10 minutes.")), 429
        saved = pk.new_challenge()
        session["pk_login"] = saved
        return jsonify(pk.assertion_options(saved, rp_id()))

    @app.route("/passkeys/login", methods=["POST"])
    def passkey_login():
        passkeys_on()
        try:
            challenge = pk.check_challenge(session.pop("pk_login", None))
            body = request.get_json(silent=True) or {}
            cred = body.get("credential") or {}
            stored = store.passkey_by_cred(str(cred.get("id", "")))
            if not stored:
                raise pk.PasskeyError("This passkey is not known here. Sign in another way and add it on My account.")
            count, uv = pk.verify_assertion(cred, challenge, base(), rp_id(), stored)
        except pk.PasskeyError as e:
            return jsonify(error=T(str(e))), 400
        store.passkey_used(stored["id"], count)
        user = acc.user(stored["user_id"])
        if not user or user["disabled"]:
            return jsonify(error=T("This account is switched off. Please write to us with the contact form.")), 403
        if user["totp_secret"] and not uv:            # without fingerprint / face / PIN the two-step code is still asked
            session["pending_login"] = {"uid": user["id"], "t": time.time()}
            return jsonify(next=url_for("login", code=1))
        app.start_session(user)
        flash(T("Welcome back, {0}!", user["name"]), "success")
        nxt = body.get("next") or ""
        return jsonify(next=nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("saved_list"))

    @app.route("/account/passkeys/<int:pid>/delete", methods=["POST"])
    def passkey_delete(pid):
        need = login_required()
        if need:
            return need
        user = owner_user()
        m = app.social.methods(user["id"])
        if not m["password"] and not m["logins"] and m["passkeys"] <= 1:
            flash(T("Choose a password first, so you can still sign in."), "error")
        elif store.passkey_delete(user["id"], pid):
            flash(T("The passkey was removed."), "success")
        return redirect(url_for("account") + "#sign-in")

    # ---------------------------------------------------------------- a calculator in another website, without a frame
    @app.route("/widget.js")
    def widget_js():
        if not store.site("embed_widgets"):
            abort(404)
        resp = send_from_directory(os.path.join(app.root_path, "static"), "widget.js", mimetype="application/javascript")
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Cache-Control"] = "public, max-age=3600"
        return resp

    # ---------------------------------------------------------------- tax tables for the tax calculators without internet
    @app.route("/tax-tables.json")
    def tax_tables_json():
        if not store.site("offline_taxes"):
            abort(404)
        tables = store.tax_tables()
        if "RW" in tables:
            schedule = rw_pension_schedule(tables["RW"])
            if schedule:
                tables["RW"]["pension_schedule"] = schedule
        meta = {k: {"tax": c.get("tax"), "regimes": c.get("regimes") or {}} for k, c in calcs().items()
                if c.get("tax") and not c["hidden"]}
        body = json.dumps({"tables": tables, "calcs": meta}, sort_keys=True, default=str)
        resp = Response(body, mimetype="application/json")
        resp.headers["Cache-Control"] = "no-cache"                 # the browser asks again; the ETag avoids a download
        resp.set_etag(hashlib.sha256(body.encode()).hexdigest()[:20])
        return resp.make_conditional(request)

    # ---------------------------------------------------------------- search engines and security researchers
    def public_pages():
        out = ["/", "/about", "/faq", "/converter", "/qr", "/generators", "/scientific", "/what-if", "/compare",
               "/developers", "/contact", "/page/privacy", "/page/terms"]
        out += [url_for("calculator", kind=k) for k, c in calcs().items() if not c["hidden"]]
        return out

    @app.route("/robots.txt")
    def robots():
        lines = ["User-agent: *"] + [f"Disallow: {p}" for p in NO_INDEX] + ["", f"Sitemap: {base()}/sitemap.xml", ""]
        return Response("\n".join(lines), mimetype="text/plain")

    @app.route("/sitemap.xml")
    def sitemap():
        today = date.today().isoformat()
        rows = "".join(f"<url><loc>{base()}{p}</loc><lastmod>{today}</lastmod>"
                       f"<changefreq>{'weekly' if p == '/' else 'monthly'}</changefreq></url>" for p in public_pages())
        xml = f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'
        return Response(xml, mimetype="application/xml")

    @app.route("/.well-known/security.txt")
    def security_txt():
        contact = os.environ.get("SECURITY_CONTACT") or f"{base()}/contact"
        if "@" in contact and not contact.startswith("mailto:"):
            contact = "mailto:" + contact
        expires = (datetime.now(timezone.utc) + timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
        text = (f"Contact: {contact}\nExpires: {expires}\nPreferred-Languages: en, ru, fr\n"
                f"Canonical: {base()}/.well-known/security.txt\n")
        return Response(text, mimetype="text/plain")

    # ---------------------------------------------------------------- scheduled jobs (run by the worker, see jobs.py)
    def monthly_plan_emails(today=None):
        """On the 1st of a month (or later, if the server slept): one e-mail per tracked plan that asked for it."""
        today = today or date.today()
        if not store.site("goal_reminders"):
            return 0
        month = today.strftime("%Y-%m")
        n = 0
        for row in store.tracked_for_reminders(month):
            plan = tracking.plan_of(row["kind"], json.loads(row["inputs"] or "{}"))
            if not plan:
                continue
            with store.connect() as c:
                entries = [dict(e) for e in c.execute("SELECT * FROM plan_entries WHERE saved_id = ?", (row["id"],))]
            s = tracking.progress(plan, row["track_start"], entries, today)["summary"]
            link = (os.environ.get("SITE_URL") or "https://calcwise.fly.dev").rstrip("/") + f"/saved/{row['id']}/track"
            body = tracking.reminder_text(row["name"], s, row["currency"], link, lambda t: i18n.translate_text(t, row["lang"]))
            mailer.send(store, row["email"], i18n.translate_text("Your plan this month", row["lang"]) + f": {row['name']}", body, "plan")
            store.track_mailed(row["id"], month)
            n += 1
        return n

    app.monthly_plan_emails = monthly_plan_emails
    return {"send_verify": send_verify, "monthly_plan_emails": monthly_plan_emails}
