"""
tools/release_check.py - the check that runs before every release of CalcWise (version 1.2).

It makes a new temporary site with the demo data, opens it as a visitor, a signed-in visitor, the website
editor and the administrator, follows every link of every page and opens the pages again in Russian and
French. Every answer 500 and every 404 for a link that the site itself shows is a problem, and so is a
link to a back-office page that the role may not open (403).

    python tools/release_check.py

The exit code is 0 only when nothing was found. No internet is used.
"""

import collections
import logging
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
os.chdir(HERE)
os.environ.pop("DATABASE_URL", None)                   # never the real database
# version 1.4: fake keys, so the "Continue with Google / Microsoft" buttons and their pages are opened too
os.environ.update(GOOGLE_CLIENT_ID="check", GOOGLE_CLIENT_SECRET="check", MICROSOFT_CLIENT_ID="check",
                  MICROSOFT_CLIENT_SECRET="check")
# version 1.5: fake SMS and WhatsApp keys, so the phone part of My account is checked too
os.environ.update(AT_USERNAME="sandbox", AT_API_KEY="check", TWILIO_ACCOUNT_SID="AC0", TWILIO_AUTH_TOKEN="check",
                  TWILIO_FROM="+15005550006", TWILIO_WHATSAPP_FROM="+14155238886")
logging.disable(logging.CRITICAL)

from app import create_app  # noqa: E402

USERS = [("visitor", None, None),
         ("visitor with account", "/login", ("demo@calcwise.example", "demo2026")),
         ("website editor", "/admin/login", ("editor@calcwise.example", "editor2026")),
         ("administrator", "/admin/login", ("admin@calcwise.example", "admin2026"))]
SKIP = re.compile(r"/logout|/lang/|/delete|/restore|mailto:|tel:|javascript:|\.json$|/static/|/sw\.js|\.webmanifest|/i18n/")
LINK = re.compile(r'href="(/[^"#]*)"')


def no_net(*a, **k):
    raise OSError("no internet during the release check")


def main():
    app = create_app(os.path.join(tempfile.mkdtemp(), "release.db"), rate_fetch=no_net)
    problems, opened = [], collections.Counter()
    for who, login_url, cred in USERS:
        c = app.test_client()
        c.get("/")
        with c.session_transaction() as s:
            s["csrf"] = "t"
        if cred:
            r = c.post(login_url, data={"email": cred[0], "password": cred[1], "csrf_token": "t"})
            if r.status_code != 302:
                problems.append((who, login_url, r.status_code))
                continue
        start = ["/admin"] if login_url and login_url.startswith("/admin") else ["/account"] if cred else []
        todo, seen = start + ["/", "/faq", "/contact", "/status", "/developers", "/compare/bond", "/generators/qr"], set()
        while todo:
            url = todo.pop(0)
            if url in seen or SKIP.search(url):
                continue
            seen.add(url)
            r = c.get(url)
            opened[who] += 1
            if r.status_code >= 500 or r.status_code in (403, 404):
                problems.append((who, url, r.status_code))
                continue
            if r.mimetype == "text/html" and r.status_code == 200:
                for link in LINK.findall(r.get_data(as_text=True)):
                    link = link.split("?")[0]
                    if link not in seen and not SKIP.search(link):
                        todo.append(link)
        for lang in ("ru", "fr"):
            c.get(f"/lang/{lang}?next=/")
            for url in sorted(seen):
                r = c.get(url)
                opened[who] += 1
                if r.status_code >= 500:
                    problems.append((f"{who} [{lang}]", url, r.status_code))
        c.get("/lang/en?next=/")
    for who, n in opened.items():
        print(f"{who:24} {n:5} pages opened")
    print(f"\n{sum(opened.values())} pages opened, {len(problems)} problems")
    for p in problems:
        print("PROBLEM", *p)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
