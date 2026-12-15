"""
tools/phone_check.py - is any page wider than a phone? (CalcWise versions 1.5 and 1.6)

Opens the pages on an iPhone 13 screen (390 pixels) with Playwright and compares the width of the page with the width
of the screen. A page that is wider can be moved sideways and hides parts (in version 1.4 the menu button was outside
the screen). Prints the elements that stick out.

    python tools/phone_check.py
"""

import logging
import os
import sys
import tempfile
import threading
from datetime import date

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "tests"))
os.chdir(HERE)
os.environ.pop("DATABASE_URL", None)
os.environ["CALCWISE_WORKER"] = "0"
os.environ["CALCWISE_OFFLINE"] = "1"
os.environ.update(AT_USERNAME="sandbox", AT_API_KEY="check", GOOGLE_CLIENT_ID="check", GOOGLE_CLIENT_SECRET="check")
logging.disable(logging.CRITICAL)

GUEST = ["/", "/calculator/investment", "/calculator/loan", "/calculator/bond", "/calculator/debt-payoff", "/calculator/budget",
         "/calculator/vat", "/calculator/rent-vs-buy", "/calculator/retirement", "/calculator/tax-ke", "/calculator/tax-in",
         "/converter", "/qr", "/generators", "/compare/loan", "/what-if/loan", "/scientific", "/about", "/faq", "/developers",
         "/login", "/register", "/offline", "/embed/loan", "/saved", "/status",
         # version 1.6
         "/services", "/services/loans", "/services/tools", "/services/events", "/qr/read", "/tools/split-bill", "/tools/gpa", "/tools/subnet", "/tools/home-price", "/tools/words",
         "/tools/equations", "/tools/matrix", "/money", "/markets", "/markets/news", "/markets/s/CSV:DEMO", "/scan", "/vision",
         "/events", "TICKET", "SIGNUP", "DOOR"]
USER = ["/account", "/saved", "TRACK", "/events", "EVENT"]


def main():
    from playwright.sync_api import sync_playwright
    from werkzeug.serving import make_server
    from app import create_app
    from support import fake_fetch
    app = create_app(os.path.join(tempfile.mkdtemp(), "phone.db"), rate_fetch=fake_fetch, demo=True)
    month = date.today().strftime("%Y-%m")
    with app.store.connect() as c:
        uid = c.execute("SELECT id FROM users WHERE email = 'demo@calcwise.example'").fetchone()[0]
        sid = c.execute("INSERT INTO saved (owner, kind, name, inputs, summary, currency, created_at, updated_at, track_start) "
                        "VALUES (?, 'savings-goal', 'Car fund', ?, '{}', 'RWF', ?, ?, ?)",
                        (f"u:{uid}", '{"target": "1200000", "years": "2", "rate": "6"}', month, month, month)).lastrowid
    import events as ev
    app.v16["markets"].upload_csv("demo", "date,close\n" + "\n".join(
        f"2026-{1 + i // 28:02d}-{1 + i % 28:02d},{100 + (i * 7) % 13}" for i in range(120)))
    eid = app.v16["events"].create(uid, {"title": "Graduation party", "starts": "2026-12-30T18:00", "capacity": "20",
                                         "tables": "3", "seats": "6", "open_signup": "1", "chat_on": "1"})
    e = app.v16["events"].get(eid)
    app.v16["events"].add_guests(e, ev.parse_guest_lines("Ana Uwase, , , Family\nBen Mugisha, , , Friends"))
    g0 = app.v16["events"].guests(eid)[0]
    app.v16["events"].post(e, "Ana Uwase", "See you there!", g0["id"])
    links = {"TICKET": f"/t/{g0['token']}", "SIGNUP": f"/e/{e['code']}", "DOOR": f"/checkin/{e['code']}/{e['checkin_key']}",
             "EVENT": f"/events/{eid}", "TRACK": f"/saved/{sid}/track"}
    srv = make_server("127.0.0.1", 0, app, threaded=True)
    base = f"http://127.0.0.1:{srv.server_port}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bad = n = 0
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(**p.devices["iPhone 13"])
        page = ctx.new_page()

        def check(url):
            nonlocal bad, n
            page.goto(base + url)
            page.wait_for_load_state("networkidle")
            sw, cw = page.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]")
            out = page.evaluate("""() => { const w = document.documentElement.clientWidth;
                return [...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > w + 1
                  && e.children.length === 0 && !e.closest('.table-wrap, .chart')).slice(0, 4)
                  .map(e => e.tagName + '.' + e.className + ' ' + Math.round(e.getBoundingClientRect().right)) }""")
            n += 1
            ok = sw <= cw
            bad += not ok
            print(f"{url:32} {sw:4} / {cw:4}  {'ok' if ok else 'TOO WIDE ' + ', '.join(out)}")

        for url in GUEST:
            check(links.get(url, url))
        page.goto(base + "/login")
        page.fill("input[name=email]", "demo@calcwise.example")
        page.fill("input[name=password]", "demo2026")
        with page.expect_navigation():
            page.press("input[name=password]", "Enter")
        for url in USER:
            check(links.get(url, url))
        browser.close()
    srv.shutdown()
    print(f"\n{n} pages checked on a 390-pixel phone, {bad} too wide")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
