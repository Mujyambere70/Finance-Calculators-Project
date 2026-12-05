"""
tools/phone_check.py - is any page wider than a phone? (CalcWise version 1.5)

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
os.environ.update(AT_USERNAME="sandbox", AT_API_KEY="check", GOOGLE_CLIENT_ID="check", GOOGLE_CLIENT_SECRET="check")
logging.disable(logging.CRITICAL)

GUEST = ["/", "/calculator/investment", "/calculator/loan", "/calculator/bond", "/calculator/debt-payoff", "/calculator/budget",
         "/calculator/vat", "/calculator/rent-vs-buy", "/calculator/retirement", "/calculator/tax-ke", "/calculator/tax-in",
         "/converter", "/qr", "/generators", "/compare/loan", "/what-if/loan", "/scientific", "/about", "/faq", "/developers",
         "/login", "/register", "/offline", "/embed/loan", "/saved", "/status"]
USER = ["/account", "/saved", "TRACK"]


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
            check(url)
        page.goto(base + "/login")
        page.fill("input[name=email]", "demo@calcwise.example")
        page.fill("input[name=password]", "demo2026")
        with page.expect_navigation():
            page.press("input[name=password]", "Enter")
        for url in USER:
            check(f"/saved/{sid}/track" if url == "TRACK" else url)
        browser.close()
    srv.shutdown()
    print(f"\n{n} pages checked on a 390-pixel phone, {bad} too wide")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
