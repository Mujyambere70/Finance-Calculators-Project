"""
tools/a11y_check.py - accessibility audit of CalcWise with axe-core (version 1.3).

    npm pack axe-core@4.10.2 && tar xzf axe-core-4.10.2.tgz         (once, outside the project)
    python tools/a11y_check.py path/to/package/axe.min.js [report.json]

It starts CalcWise on a free local port with the demo data, opens the pages below in Chromium (Playwright) as a
visitor (also in Russian and French), a signed-in visitor and the administrator, runs axe with the WCAG 2.1 A and AA rules and prints the problems of
every page. The exit code is 0 only when no page has a problem.
"""

import json
import logging
import os
import socket
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
os.environ.pop("DATABASE_URL", None)
# version 1.4: fake provider keys, so the sign-in buttons are checked too
os.environ.update(GOOGLE_CLIENT_ID="check", GOOGLE_CLIENT_SECRET="check", MICROSOFT_CLIENT_ID="check",
                  MICROSOFT_CLIENT_SECRET="check", APPLE_CLIENT_ID="", GITHUB_CLIENT_ID="check", GITHUB_CLIENT_SECRET="check")
# version 1.5: fake SMS and WhatsApp keys, so the phone part of My account is checked too
os.environ.update(AT_USERNAME="sandbox", AT_API_KEY="check", TWILIO_ACCOUNT_SID="AC0", TWILIO_AUTH_TOKEN="check",
                  TWILIO_FROM="+15005550006", TWILIO_WHATSAPP_FROM="+14155238886")
logging.disable(logging.CRITICAL)

PAGES = [("guest", u) for u in ("/", "/calculator/investment", "/calculator/bond", "/calculator/loan",
                                "/calculator/savings-goal", "/calculator/retirement", "/calculator/inflation",
                                "/calculator/tax-rw", "/calculator/tax-ru", "/compare/loan", "/compare/investment",
                                "/converter", "/scientific", "/generators", "/generators/password", "/generators/qr",
                                "/saved", "/about", "/faq", "/contact", "/status", "/developers", "/page/privacy",
                                "/login", "/register", "/calculator/tax-ke", "/calculator/tax-ug", "/calculator/tax-in",
                                "/qr", "/qr/vcard", "/qr/wifi", "/qr/event", "/qr/epc", "/what-if/loan", "/what-if/investment",
                                "/forgot", "/admin/forgot", "/calculator/debt-payoff", "/calculator/rent-vs-buy",
                                "/calculator/budget", "/calculator/vat", "/calculator/tax-tz", "/calculator/tax-ng",
                                "/embed/loan", "/offline", "/what-if/rent-vs-buy")] + \
        [("user", u) for u in ("/account", "/saved")] + \
        [("admin", u) for u in ("/admin", "/admin/texts", "/admin/pages", "/admin/pages/privacy", "/admin/faq",
                                "/admin/faq/1", "/admin/notices", "/admin/calculators", "/admin/calculators/bond",
                                "/admin/taxes", "/admin/taxes/RW", "/admin/messages", "/admin/rates", "/admin/usage",
                                "/admin/users", "/admin/staff", "/admin/backup", "/admin/audit", "/admin/me",
                                "/admin/settings", "/admin/translations", "/admin/outbox", "/admin/qr", "/admin/saved",
                                "/admin/users/1", "/admin/staff/2", "/admin/taxes/IN", "/admin/returns",
                                "/admin/returns/sp500", "/admin/returns/new", "/admin/review", "/admin/taxes/NG",
                                "/admin/launch")] + \
        [("guest-ru", u) for u in ("/", "/calculator/tax-ru")] + [("guest-fr", u) for u in ("/", "/faq", "/qr/whatsapp", "/calculator/debt-payoff")]
USERS = {"user": ("/login", "demo@calcwise.example", "demo2026"), "admin": ("/admin/login", "admin@calcwise.example", "admin2026")}


def no_net(*a, **k):
    raise OSError("no internet")


def main(axe_path, out=None):
    from werkzeug.serving import make_server
    from playwright.sync_api import sync_playwright
    from app import create_app
    app = create_app(os.path.join(tempfile.mkdtemp(), "a11y.db"), rate_fetch=no_net)
    with app.store.connect() as c:                       # version 1.5: a tracked plan of the demo visitor
        uid = c.execute("SELECT id FROM users WHERE email = 'demo@calcwise.example'").fetchone()[0]
        month = __import__("datetime").date.today().strftime("%Y-%m")
        sid = c.execute("INSERT INTO saved (owner, kind, name, inputs, summary, currency, created_at, updated_at, track_start) "
                        "VALUES (?, 'savings-goal', 'Car fund', ?, '{}', 'RWF', ?, ?, ?)",
                        (f"u:{uid}", '{"target": "1200000", "years": "2", "rate": "6"}', month, month, month)).lastrowid
        c.execute("INSERT INTO plan_entries (saved_id, month, deposit, created_at) VALUES (?, ?, 30000, ?)", (sid, month, month))
    PAGES.append(("user", f"/saved/{sid}/track"))
    # version 1.6: the super app pages, with an event, guests, a chat message and a price series
    import events as ev
    os.environ["CALCWISE_OFFLINE"] = "1"
    app.v16["markets"].upload_csv("demo", "date,close\n" + "\n".join(
        f"2026-{1 + i // 28:02d}-{1 + i % 28:02d},{100 + (i * 7) % 13}" for i in range(120)))
    eid = app.v16["events"].create(uid, {"title": "Graduation party", "starts": "2026-12-30T18:00", "capacity": "20", "tables": "3",
                                         "seats": "6", "open_signup": "1", "chat_on": "1"})
    e = app.v16["events"].get(eid)
    app.v16["events"].add_guests(e, ev.parse_guest_lines("Ana Uwase, , , Family\nBen Mugisha, , , Friends"))
    g0 = app.v16["events"].guests(eid)[0]
    app.v16["events"].post(e, "Ana Uwase", "See you there!", g0["id"])
    app.v16["events"].check_in(e, g0["token"])
    PAGES.extend([("guest", u) for u in ("/services", "/services/save", "/services/loans", "/services/budget", "/services/tax",
                                         "/services/markets", "/services/qr", "/services/events", "/services/tools", "/qr/read", "/tools/split-bill", "/tools/gpa", "/tools/bmi", "/tools/age",
                                         "/tools/break-even", "/tools/subnet", "/tools/home-price", "/tools/words",
                                         "/tools/equations", "/tools/matrix", "/tools/quadratic", "/money", "/markets",
                                         "/markets/news", "/markets/s/CSV:DEMO", "/scan", "/vision", "/events",
                                         f"/t/{g0['token']}", f"/e/{e['code']}", f"/checkin/{e['code']}/{e['checkin_key']}")]
                 + [("user", u) for u in ("/events", f"/events/{eid}")] + [("admin", "/admin/superapp")]
                 + [("guest-ru", u) for u in ("/", "/services", "/services/tools", "/tools/words", "/money")] + [("guest-fr", u) for u in ("/events", "/scan")])
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = make_server("127.0.0.1", port, app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    axe = open(axe_path, encoding="utf-8").read()
    report, bad = {}, 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        pages = {}
        for who in ("guest", "user", "admin", "guest-ru", "guest-fr"):
            page = browser.new_context(viewport={"width": 1280, "height": 900}, bypass_csp=True).new_page()  # only to add axe
            if who in USERS:
                url, login, password = USERS[who]
                page.goto(base + url)
                page.fill("input[name=email]", login)
                page.fill("input[name=password]", password)
                with page.expect_navigation():
                    page.press("input[name=password]", "Enter")
            if who.startswith("guest-"):
                page.goto(base + "/lang/" + who[-2:] + "?next=/")
            pages[who] = page
        for who, url in PAGES:
            page = pages[who]
            page.goto(base + url)
            page.wait_for_load_state("networkidle")
            page.add_script_tag(content=axe)
            res = page.evaluate("""async () => (await axe.run(document, {runOnly: {type: 'tag',
                values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']}})).violations.map(v => ({id: v.id,
                impact: v.impact, help: v.help, nodes: v.nodes.length,
                where: v.nodes.slice(0, 3).map(n => n.target.join(' '))}))""")
            report[who + " " + url] = res
            bad += bool(res)
            print(f"{who:8} {url:32} {len(res)} problems", "; ".join(f"{v['id']}({v['nodes']}) {v['where']}" for v in res))
        browser.close()
    srv.shutdown()
    if out:
        with open(out, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1)
    print(f"\n{len(PAGES)} pages checked, {bad} pages with problems")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None))
