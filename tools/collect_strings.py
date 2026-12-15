"""
tools/collect_strings.py - find English texts of CalcWise that have no translation yet.

It opens every page (as a visitor, a signed-in visitor and the administrator), cuts each page into texts
exactly like i18n.py does, and reads the messages of the code: StoreError / CalcError / GenError /
SciError / T("...") in Python, T('...') in JavaScript, and the labels of forms.py.

    python tools/collect_strings.py --lang=ru > missing_ru.txt
"""

import html
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
os.environ.pop("DATABASE_URL", None)

import i18n  # noqa: E402

SKIP = re.compile(r"^[\s\d.,:;%₹₽$€£¥/+\-–—()&#*·|@×→←↗▾✓✗★=]*$|^https?://|^/|^[\w.+-]+@[\w.-]+$|^[A-Z]{3}( → [A-Z]{3})?$")


def texts_of_page(page):
    out, skip = [], None
    page = i18n._CODE.sub("", page)
    for part in i18n._TOKEN.split(page):
        if not part:
            continue
        if part.startswith("<"):
            if part.startswith("<!--"):
                continue
            tag = re.match(r"</?\s*([a-zA-Z0-9]+)", part)
            name = tag.group(1).lower() if tag else ""
            if skip:
                if part.startswith("</") and name == skip:
                    skip = None
                continue
            if name in i18n.SKIP_TAGS and not part.startswith("</") and not part.endswith("/>"):
                skip = name
            if 'translate="no"' in part and not part.startswith("</") and name not in ("input", "img", "br"):
                skip = name
            out += [html.unescape(m.group(2)) for m in i18n._ATTR.finditer(part)]
        elif not skip:
            out.append(html.unescape(part))
    return [" ".join(t.split()) for t in out if t.strip()]


def code_messages():
    out = []
    py = re.compile(r'(?:StoreError|CalcError|GenError|SciError|QRError|SmsError|PasskeyError|MoneyError|MarketError|EventError|ScanError|WordsError|MathError|\bT|\bdone|translate_text|\btr)\(\s*(?:"[a-z_:]+",\s*)?(f?)"((?:[^"\\]|\\.)+)"')
    js = re.compile(r"\bT\(\s*'((?:[^'\\]|\\.)+)'")
    for name in sorted(os.listdir(HERE)):
        if name.endswith(".py") and name != "demo_data.py":
            src = open(os.path.join(HERE, name), encoding="utf-8").read()
            for f, text in py.findall(src):
                if f:
                    continue                       # f-strings are filled at run time; written as patterns in the TSV
                out.append(text.replace('\\"', '"'))
    for name in sorted(os.listdir(os.path.join(HERE, "static"))):
        if name.endswith(".js"):
            src = open(os.path.join(HERE, "static", name), encoding="utf-8").read()
            out += [t.replace("\\'", "'") for t in js.findall(src)]
            # labels of the CONFIG tables: ['Label', value] and ['key', 'Label', 'm']
            out += re.findall(r"\[\s*'([A-Z][^']{2,})',", src)
            out += re.findall(r"\[\s*'\w+',\s*'([^']+)'(?:,\s*'\w')?\]", src)
            out += re.findall(r"(?:title|label|name|explain):\s*'([A-Z][^']+)'", src)
    from forms import SUMMARY
    out += [v[0] for v in SUMMARY.values()]
    import qrcodes                                                     # version 1.3: QR kinds, fields, help
    out += qrcodes.GROUPS
    for group, icon, label, fields in qrcodes.CATEGORIES.values():
        out.append(label)
        for f in fields:
            out += [f["label"], f["help"]] + [o[1] for o in f["options"]]
    from store import SITE_SETTINGS, TAX_RULES
    for group, label, typ, default, help_ in SITE_SETTINGS.values():
        out += [group, label, help_]
    for label, meaning in TAX_RULES.values():
        out += [label, meaning]
    from calculators import calculate as calc
    from taxes import income_tax
    from store import DEFAULT_TAXES
    examples = [("investment", {"principal": 1000, "rate": 5, "years": 3}), ("bond", {"price": 100000, "rate": 10, "term": 20}),
                ("bond", {"price": 100000, "rate": 10, "term": 20, "extra": 100}), ("loan", {"amount": 1000, "rate": 10, "months": 12}),
                ("savings-goal", {"target": 1000, "years": 2}), ("savings-goal", {"target": 10, "current": 100, "years": 2}),
                ("retirement", {"age": 30, "retire_age": 60, "life_expectancy": 85, "monthly": 100, "return_before": 8, "return_after": 5}),
                ("inflation", {"amount": 100, "rate": 5, "years": 3})]
    for kind, data in examples:
        try:
            out.append(calc(kind, data)["sentence"])
        except Exception as e:                                     # pragma: no cover
            print("example failed", kind, e, file=sys.stderr)
    out.append(income_tax({"amount": 1}, DEFAULT_TAXES["RW"])["sentence"])
    import money                                                       # version 1.6: the super app
    import quick
    out += [c[1] for c in money.CATEGORIES] + [n for _, n in quick.BMI_GROUPS] + [t for _, t in quick.US_CLASSES]
    out += [s["name"] for s in quick.SCALES.values()]
    for bars, income, left in (([{"kind": "needs", "ok": False}, {"kind": "wants", "ok": True}, {"kind": "savings", "ok": True}], 1, 1),
                               ([{"kind": "needs", "ok": True}, {"kind": "wants", "ok": False}, {"kind": "savings", "ok": True}], 1, 1),
                               ([{"kind": "needs", "ok": True}, {"kind": "wants", "ok": True}, {"kind": "savings", "ok": False}], 1, 1),
                               ([{"kind": "needs", "ok": True}, {"kind": "wants", "ok": True}, {"kind": "savings", "ok": True}], 1, -1),
                               ([{"kind": "needs", "ok": True}, {"kind": "wants", "ok": True}, {"kind": "savings", "ok": True}], 1, 1),
                               ([], 0, None)):
        out.append(money.advice(bars, income, left))
    import tracking                                                    # version 1.5: the monthly plan e-mail
    seen = []
    for st in ("ahead", "behind", "on_track"):
        tracking.reminder_text("x", {"status": st, "difference": 1, "monthly_needed": 1, "planned_balance": 1, "balance": 1},
                               "RWF", "l", lambda t: seen.append(t) or t)
    out += seen
    return out


def _owner(app):
    with app.store.connect() as c:
        return c.execute("SELECT owner FROM saved ORDER BY id DESC LIMIT 1").fetchone()[0]


def _first_saved(app):
    with app.store.connect() as c:
        return c.execute("SELECT id FROM saved ORDER BY id DESC LIMIT 1").fetchone()[0]


def crawl():
    os.environ.update(TELEGRAM_BOT_TOKEN="1:x", TELEGRAM_BOT_NAME="CalcWiseBot", CALCWISE_WORKER="0",
                      GOOGLE_CLIENT_ID="g", GOOGLE_CLIENT_SECRET="s", MICROSOFT_CLIENT_ID="m", MICROSOFT_CLIENT_SECRET="s",
                      AT_USERNAME="sandbox", AT_API_KEY="k", TWILIO_ACCOUNT_SID="AC1", TWILIO_AUTH_TOKEN="t",
                      TWILIO_FROM="+15005550006", TWILIO_WHATSAPP_FROM="+14155238886")       # version 1.5: SMS and WhatsApp
    from app import create_app
    tmp = tempfile.mkdtemp()
    app = create_app(os.path.join(tmp, "c.db"), rate_fetch=lambda *a, **k: {})
    seen, found = set(), []

    def walk(client, start, prefix, limit):
        todo = list(start)
        while todo and limit:
            url = todo.pop(0)
            if url in seen:
                continue
            seen.add(url)
            limit -= 1
            r = client.get(url)
            if r.status_code != 200 or r.mimetype != "text/html":
                continue
            page = r.get_data(as_text=True)
            found.extend(texts_of_page(page))
            for link in re.findall(r'href="(/[^"#?]*)', page):
                if link.startswith(prefix) and not link.startswith(("/logout", "/lang/", "/static/")) \
                        and not re.search(r"\.(csv|pdf|json|js|webmanifest)$", link):
                    todo.append(link)

    tok = lambda c: re.search(r'name="csrf-token" content="([^"]+)"', c.get("/").get_data(as_text=True)).group(1)
    c = app.test_client()
    import qrcodes
    walk(c, ["/", "/faq", "/contact", "/status", "/developers", "/login", "/register", "/compare/bond", "/compare/investment",
             "/compare/savings-goal", "/compare/retirement", "/generators/qr", "/error-page-404", "/forgot", "/admin/forgot",
             "/admin/login"] + [f"/qr/{k}" for k in qrcodes.CATEGORIES] + ["/what-if/" + k for k in
             ("investment", "bond", "loan", "savings-goal", "retirement", "inflation", "rent-vs-buy", "debt-payoff")]
         + ["/offline", "/embed/loan", "/embed/tax-in", "/compare/rent-vs-buy"], "/", 260)
    t = tok(c)
    c.post("/login", data={"csrf_token": t, "email": "demo@calcwise.example", "password": "demo2026"})
    seen.discard("/saved")
    t = tok(c)                                                         # version 1.4: notes, share links, dynamic QR codes
    h = {"X-CSRF-Token": t}
    c.post("/api/saved", json={"kind": "loan", "name": "Car", "inputs": {"amount": "5000000", "rate": "16", "months": "36"}}, headers=h)
    sid = app.store.saved_by_token(app.store.saved_share(app.accounts.users()[0] and _owner(app), _first_saved(app), True))
    qid = c.post("/api/qr/save", json={"category": "url", "name": "Menu", "data": {"url": "https://cafe.example"}}, headers=h).get_json()["id"]
    c.post(f"/qr/saved/{qid}/dynamic", data={"csrf_token": t, "target": "https://cafe.example"})
    c.post("/account", data={"csrf_token": t, "action": "telegram_code"})
    c.post("/account", data={"csrf_token": t, "action": "api_key_new", "name": "App"})
    walk(c, ["/account", "/saved", f"/qr/saved/{qid}/dynamic", f"/s/{sid['share_token']}" if sid else "/saved"], "/account", 12)
    # version 1.5: goal tracking, phone states, passkeys, e-mail check
    gid = c.post("/api/saved", json={"kind": "savings-goal", "name": "Car fund", "inputs": {"target": "1200000", "years": "2", "rate": "6"}},
                 headers=h).get_json()["id"]
    seen.discard("/saved")
    walk(c, [f"/saved/{gid}/track", "/saved"], "/saved", 3)
    c.post(f"/saved/{gid}/track", data={"csrf_token": t, "action": "start", "month": __import__("datetime").date.today().strftime("%Y-%m")})
    seen.discard(f"/saved/{gid}/track")
    walk(c, [f"/saved/{gid}/track"], "/saved", 1)
    demo = app.accounts.users()[-1]["id"]
    for state in ("UPDATE users SET phone = '+250788123456', email_verified = 0 WHERE id = ?",
                  "UPDATE users SET phone_verified = 1 WHERE id = ?"):
        with app.store.connect() as con:
            con.execute(state, (demo,))
            con.execute("INSERT INTO user_passkeys (user_id, cred_id, public_key, alg, created_at) VALUES (?, ?, 'x', -7, '2026-12-06') "
                        "ON CONFLICT (cred_id) DO NOTHING", (demo, "cred-1"))
        os.environ.update(SMTP_HOST="smtp.example", MAIL_FROM="no-reply@calcwise.example")
        seen.discard("/account")
        walk(c, ["/account"], "/account", 1)
        os.environ.pop("SMTP_HOST"); os.environ.pop("MAIL_FROM")
    s = app.test_client()                                              # version 1.4: an account made with Google
    uid = app.social.register("google", {"subject": "g-1", "email": "new.google@calcwise.example", "verified": True,
                                         "name": "New Person"})
    with s.session_transaction() as sess:
        sess["sso_new"] = {"provider": "microsoft", "who": {"subject": "m-1", "email": "m@calcwise.example", "name": "M"},
                           "at": __import__("time").time(), "next": ""}
    walk(s, ["/auth/complete"], "/auth", 2)
    with s.session_transaction() as sess:
        sess["uid"], sess["uv"] = uid, 1
    seen.discard("/account")
    walk(s, ["/account"], "/account", 2)
    # version 1.6: the super app pages, also with data in them
    import v16
    walk(c, ["/services", "/services/save", "/services/loans", "/services/budget", "/services/tax", "/services/markets",
             "/services/qr", "/services/events", "/services/tools", "/qr/read", "/money", "/markets", "/markets/news", "/scan", "/vision", "/events"] +
         ["/tools/" + k for k in v16.TOOL_PAGES], "/tools", 40)
    t = tok(c)
    c.post("/money", data={"csrf_token": t, "action": "profile", "income": "1000", "currency": "USD", "needs_pct": "50", "wants_pct": "30", "savings_pct": "20"})
    for amount, cat in (("700", "housing"), ("100", "savings")):
        c.post("/money", data={"csrf_token": t, "action": "add", "amount": amount, "currency": "USD", "category": cat})
    for url in ("/money", "/money?amount=5&source=receipt", "/tools/equations?m=1+1+|+2%0A1+1+|+3", "/tools/equations?m=1+1+|+2%0A2+2+|+4",
                "/tools/matrix?op=det&m=1+2%0A3+4", "/tools/matrix?m=1+2%0A2+4", "/tools/quadratic?a=1&b=0&c=1",
                "/tools/quadratic?a=1&b=2&c=1", "/tools/quadratic?a=0&b=2&c=1", "/tools/gpa?scale=in10&courses=A,+3,+O",
                "/tools/bmi?weight=abc", "/tools/home-price?size=90&sales=80,2,96000%0A100,3,121000"):
        seen.discard(url.split("?")[0])
        walk(c, [url], "/x", 1)
    app.v16["markets"].upload_csv("demo", "date,close\n" + "\n".join(f"2026-0{1 + i // 28}-{1 + i % 28:02d},{100 + i % 7}" for i in range(60)))
    app.v16["markets"].upload_csv("short", "date,close\n2026-01-01,1\n2026-01-02,2")
    walk(c, ["/markets/s/CSV:DEMO", "/markets/s/CSV:SHORT", "/markets/s/BTC-USD"], "/x", 3)
    eid = int(c.post("/events", data={"csrf_token": t, "title": "Party", "starts": "2026-12-30T18:00", "capacity": "10", "tables": "2",
                                      "seats": "5", "open_signup": "1", "chat_on": "1"}).headers["Location"].split("/")[-1])
    c.post(f"/events/{eid}", data={"csrf_token": t, "action": "guests", "lines": "Ana Test, a@calcwise.example, , Family\nBen Test"})
    ev_ = app.v16["events"].get(eid)
    g0 = app.v16["events"].guests(eid)[0]
    c.post(f"/t/{g0['token']}", data={"csrf_token": t, "action": "say", "body": "Hello"})
    app.v16["events"].check_in(ev_, g0["token"])
    walk(c, [f"/events/{eid}", f"/t/{g0['token']}", f"/e/{ev_['code']}", f"/checkin/{ev_['code']}/{ev_['checkin_key']}", "/events"], "/x", 6)
    a = app.test_client()                                              # version 1.3: the back office is translated too
    t = tok(a)
    a.post("/admin/login", data={"csrf_token": t, "email": "admin@calcwise.example", "password": "admin2026"})
    uid = app.accounts.users()[0]["id"]
    walk(a, ["/admin", "/admin/me", "/admin/settings", "/admin/translations", "/admin/outbox", "/admin/qr", "/admin/saved",
             f"/admin/users/{uid}", "/admin/staff/2", "/admin/taxes/KE", "/admin/taxes/IN", "/admin/taxes/NG",
             "/admin/taxes/IN-OLD", "/admin/returns", "/admin/returns/sp500", "/admin/returns/new", "/admin/review",
             "/admin/launch", "/admin/superapp"], "/admin", 200)
    return found


def main():
    lang = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--lang=")), "ru")
    i18n.catalog.cache_clear()
    texts = crawl() + code_messages()
    missing, done = [], set()
    for t in texts:
        t = " ".join(t.split())
        if t in done or SKIP.match(t) or len(t) < 2 or not re.search(r"[A-Za-z]{2}", t):
            continue
        done.add(t)
        if i18n.translate_text(t, lang) == t:
            missing.append(t)
    for t in missing:
        print(t)
    print(f"# {len(missing)} texts without a {lang} translation", file=sys.stderr)


if __name__ == "__main__":
    main()
