"""
store.py - everything CalcWise keeps in the database (version 2).

Version 1 kept only the saved calculations. Version 2 keeps:
  - accounts of visitors (so saved calculations follow them to every device) and their rate alerts,
  - the staff of the back office (administrator / editor) and the audit log,
  - ALL the content of the website: short texts, pages, FAQ, notices, the labels, help texts and default
    values of every calculator, the tax tables, the quick currency pairs - with a history of every
    change and translations into Russian and French,
  - messages sent with the contact form, anonymous usage counts, rate limits and errors.

The same SQL runs on SQLite (computer) and PostgreSQL / Neon (online) through db.py.
"""

import html
import json
import re
import time
from datetime import date, datetime, timedelta

from db import Database

SCHEMA = """
CREATE TABLE IF NOT EXISTS saved (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL,
    inputs     TEXT NOT NULL,
    summary    TEXT NOT NULL,
    currency   TEXT NOT NULL DEFAULT 'RWF',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_saved_owner ON saved(owner, updated_at);
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    lang          TEXT NOT NULL DEFAULT 'en',
    currency      TEXT NOT NULL DEFAULT 'RWF',
    totp_secret   TEXT NOT NULL DEFAULT '',
    disabled      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    last_login    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS rate_alerts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    src          TEXT NOT NULL,
    dst          TEXT NOT NULL,
    direction    TEXT NOT NULL,
    target       REAL NOT NULL,
    created_at   TEXT NOT NULL,
    triggered_at TEXT NOT NULL DEFAULT '',
    last_rate    REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS staff (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    role          TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    totp_secret   TEXT NOT NULL DEFAULT '',
    active        INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL,
    last_login    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS audit (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    staff_id INTEGER NOT NULL DEFAULT 0,
    who      TEXT NOT NULL,
    action   TEXT NOT NULL,
    target   TEXT NOT NULL DEFAULT '',
    details  TEXT NOT NULL DEFAULT '',
    at       TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS site_texts (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pages (
    slug       TEXT PRIMARY KEY,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    visible    INTEGER NOT NULL DEFAULT 1,
    in_footer  INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS faqs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    question   TEXT NOT NULL,
    answer     TEXT NOT NULL,
    topic      TEXT NOT NULL DEFAULT 'General',
    position   INTEGER NOT NULL DEFAULT 0,
    visible    INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notices (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    body       TEXT NOT NULL,
    style      TEXT NOT NULL DEFAULT 'info',
    starts     TEXT NOT NULL DEFAULT '',
    ends       TEXT NOT NULL DEFAULT '',
    visible    INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS calc_settings (
    kind       TEXT NOT NULL,
    field      TEXT NOT NULL,
    attr       TEXT NOT NULL,
    value      TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (kind, field, attr)
);
CREATE TABLE IF NOT EXISTS tax_tables (
    country       TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    period        TEXT NOT NULL,
    currency      TEXT NOT NULL,
    bands         TEXT NOT NULL,
    contributions TEXT NOT NULL,
    valid_from    TEXT NOT NULL,
    source        TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    rules         TEXT NOT NULL DEFAULT '{}',
    updated_at    TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS content_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    kind       TEXT NOT NULL,
    ref        TEXT NOT NULL,
    data       TEXT NOT NULL,
    changed_by TEXT NOT NULL,
    at         TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS content_tr (
    kind  TEXT NOT NULL,
    ref   TEXT NOT NULL,
    field TEXT NOT NULL,
    lang  TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (kind, ref, field, lang)
);
CREATE TABLE IF NOT EXISTS messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    email      TEXT NOT NULL,
    topic      TEXT NOT NULL,
    body       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'New',
    note       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    handled_by TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS usage (
    day   TEXT NOT NULL,
    kind  TEXT NOT NULL,
    n     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, kind)
);
CREATE TABLE IF NOT EXISTS rate_hits (
    key    TEXT NOT NULL,
    slot   INTEGER NOT NULL,
    n      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (key, slot)
);
CREATE TABLE IF NOT EXISTS error_log (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    at   TEXT NOT NULL,
    path TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    to_addr    TEXT NOT NULL,
    subject    TEXT NOT NULL,
    body       TEXT NOT NULL,
    kind       TEXT NOT NULL DEFAULT '',
    status     TEXT NOT NULL DEFAULT 'queued',
    error      TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    sent_at    TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS reset_tokens (
    token_hash TEXT PRIMARY KEY,
    who        TEXT NOT NULL,
    account_id INTEGER NOT NULL,
    expires    REAL NOT NULL,
    used       INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS visitors (
    day TEXT NOT NULL,
    vid TEXT NOT NULL,
    PRIMARY KEY (day, vid)
);
CREATE TABLE IF NOT EXISTS qr_codes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    name       TEXT NOT NULL,
    category   TEXT NOT NULL,
    data       TEXT NOT NULL,
    style      TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_qr_owner ON qr_codes(owner, id);
"""

# columns added after version 2 - added to old databases by Store.migrate()
MIGRATIONS = [
    ("tax_tables", "rules", "TEXT NOT NULL DEFAULT '{}'"),
    ("staff", "phone", "TEXT NOT NULL DEFAULT ''"),
    ("staff", "job_title", "TEXT NOT NULL DEFAULT ''"),
    ("staff", "photo", "TEXT NOT NULL DEFAULT ''"),
    ("staff", "lang", "TEXT NOT NULL DEFAULT 'en'"),
    ("staff", "session_ver", "INTEGER NOT NULL DEFAULT 1"),
    ("staff", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("users", "session_ver", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "email_alerts", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "admin_note", "TEXT NOT NULL DEFAULT ''"),
]

LANGS = {"en": "English", "ru": "Русский", "fr": "Français"}
NOTICE_STYLES = ("info", "warning", "offer")

# ------------------------------------------------------------------ default content (the editor can change all of it)

TEXTS = {
    # key: (group, label for the editor, default value)
    "tagline": ("Website", "Line under the logo in the footer",
                "Free finance calculators with clear explanations. Results are estimates for planning - not financial advice."),
    "hero_title": ("Home page", "Big title on the home page", "Plan your money with confidence"),
    "hero_text": ("Home page", "Text under the title",
                  "Loans, savings, retirement and taxes - live results, charts and full schedules in 157 currencies."),
    "contact_email": ("Contact", "E-mail shown on the contact page", "hello@calcwise.example"),
    "contact_intro": ("Contact", "Text at the top of the contact page",
                      "Found a mistake, have an idea for a new calculator or a question? Write to us - we answer within two working days."),
    "result_note": ("Calculators", "Note under every result",
                    "Results are estimates for planning. Banks may round differently or add other fees."),
    "tax_note": ("Calculators", "Note under the tax calculators",
                 "Tax rules change. Check the official tax office before you decide; this is not tax advice."),
    "rates_note": ("Converter", "Note about exchange rates",
                   "Free sources publish mid-market rates once a day; banks and money changers add their margin."),
}
DEFAULT_CURRENCY = "RWF"
QUICK_PAIRS = "USD-RWF, RWF-KES, KES-UGX, UGX-TZS, EUR-RWF, RUB-RWF, USD-RUB, EUR-USD"

DEFAULT_PAGES = [
    ("privacy", "Privacy notice", """## What we keep
- Saved calculations: the numbers you typed and the result, linked to a private cookie or to your account.
- Your account (if you make one): name, e-mail, a hash of your password and your rate alerts.
- Messages you send with the contact form.

## What we do not keep
- Passwords and test data from the generators are made in the page and never saved.
- "How strong is my password?" works only in your browser.
- We count how often each calculator is used per day, without any personal data.

## Your rights
In **My account** you can download all your data as a file or delete your account at once."""),
    ("terms", "Terms of use", """## Estimates, not advice
CalcWise gives estimates for planning. Banks, tax offices and money changers may use other rules, roundings or fees. Check with them before you sign anything.

## Test data
Phone numbers, e-mails and passport numbers from the generators are **test data**. Never use them to pretend to be someone or on real documents.

## Exchange rates
Rates come from free public sources once a day (see [How rates work](/page/how-rates-work))."""),
    ("how-rates-work", "How exchange rates work", """## Where the rates come from
- ExchangeRate-API open access: about 160 official currencies, once a day.
- currency-api by Fawaz Ahmed: 200+ currencies including crypto, with daily history.
- Optional: Open Exchange Rates (a paid key) for rates every hour.

## Mid-market rate
The rate halfway between buying and selling. A bank or money changer adds a margin, so the money you receive is a little less."""),
]

DEFAULT_FAQS = [
    ("Loans", "Why is the APR higher than the interest rate?",
     "The APR includes the processing fee. You receive less money but repay the full loan, so the real yearly cost is higher. Compare loans by APR."),
    ("Loans", "How do extra payments save money?",
     "An extra payment reduces the loan balance at once, so every next month has less interest. The home loan calculator shows the interest and the months you save."),
    ("Savings", "What is the difference between simple and compound interest?",
     "Simple interest is paid only on the money you put in. With compound interest the interest also earns interest, so the money grows faster."),
    ("Savings", "What does the range in the investment calculator mean?",
     "Real investments go up and down. With a volatility above 0, CalcWise simulates 1,000 possible futures and shows a bad case (10th percentile), the middle (median) and a good case (90th percentile)."),
    ("Taxes", "Are the tax calculators official?",
     "No. They follow the published tables of the tax offices of Rwanda, Russia, Kenya, Uganda and India, which the site editor keeps up to date. Always check with the tax office."),
    ("Currencies", "How often are exchange rates updated?",
     "The server downloads new rates at most once an hour; the free sources change them once a day. Without internet the last saved rates are used and marked offline."),
    ("Account", "Do I need an account?",
     "No. Without an account your calculations belong to this browser. With a free account they follow you to every device, and you can set rate alerts."),
    ("Account", "Can I delete my data?",
     "Yes. In My account you can download everything as a file or delete the account and all its calculations."),
]

DEFAULT_TAXES = {
    "RW": {"name": "Rwanda - employment income tax (PAYE)", "period": "month", "currency": "RWF",
           # (upper limit of the band or None for "and above", rate %)
           "bands": [[60000, 0], [100000, 10], [200000, 20], [None, 30]],
           # (name, employee %, employer %) - on the gross salary
           "contributions": [["RSSB pension", 6, 6]],
           "valid_from": "2025-01-01",
           "source": "https://www.rra.gov.rw/en/domestic-tax-services/employment-tax-paye/calculate-paye",
           "notes": "PAYE bands of the Rwanda Revenue Authority. Pension: 12 % from 1 January 2025 (6 % employee, 6 % employer), planned to rise by 2 % a year from 2027."},
    "RU": {"name": "Russia - personal income tax (NDFL), residents", "period": "year", "currency": "RUB",
           "bands": [[2400000, 13], [5000000, 15], [20000000, 18], [50000000, 20], [None, 22]],
           "contributions": [],
           "valid_from": "2025-01-01",
           "source": "https://www.nalog.gov.ru/rn11/promo/new2025/",
           "notes": "Progressive scale from 2025: each rate applies only to the part of the yearly income inside its band."},
    "KE": {"name": "Kenya - PAYE with NSSF, SHIF and housing levy", "period": "month", "currency": "KES",
           "bands": [[24000, 10], [32333, 25], [500000, 30], [800000, 32.5], [None, 35]],
           # (name, employee %, employer %, highest amount a month or None, taken off before tax)
           "contributions": [["NSSF pension", 6, 6, 6480, True], ["SHIF health insurance", 2.75, 0, None, True],
                             ["Affordable Housing Levy", 1.5, 1.5, None, True]],
           "rules": {"relief": 2400},
           "valid_from": "2026-02-01",
           "source": "https://www.kra.go.ke/individual/filing-paying/types-of-taxes/paye",
           "notes": "PAYE bands of the Finance Act 2023 (not changed by the Finance Act 2026); personal relief KES 2,400 a month. "
                    "NSSF from 1 February 2026: 6 % + 6 % up to KES 108,000 (at most KES 6,480 each). SHIF 2.75 % and the "
                    "housing levy 1.5 % are deducted before PAYE. The SHIF minimum of KES 300 is not modelled."},
    "UG": {"name": "Uganda - PAYE, residents", "period": "month", "currency": "UGX",
           "bands": [[335000, 0], [410000, 20], [485000, 25], [10000000, 30], [None, 40]],
           "contributions": [["NSSF", 5, 10, None, False]],
           "rules": {},
           "valid_from": "2026-07-01",
           "source": "https://ura.go.ug",
           "notes": "Income Tax (Amendment) Act 2026, from 1 July 2026: tax-free up to UGX 335,000 a month; above UGX 10 million "
                    "an extra 10 % (40 % on the part above 10 million). NSSF: 5 % employee, 10 % employer, not deducted before PAYE."},
    "IN": {"name": "India - income tax, new regime (salaried)", "period": "year", "currency": "INR",
           "bands": [[400000, 0], [800000, 5], [1200000, 10], [1600000, 15], [2000000, 20], [2400000, 25], [None, 30]],
           "contributions": [],
           "rules": {"deduction": 75000, "rebate_limit": 1200000, "marginal_relief": True, "cess": 4},
           "valid_from": "2026-04-01",
           "source": "https://www.incometax.gov.in",
           "notes": "New tax regime for FY 2025-26 and FY 2026-27 (Budget 2026 kept the slabs): standard deduction INR 75,000, "
                    "no tax up to INR 12 lakh of taxable income (section 87A rebate, with marginal relief), 4 % health and "
                    "education cess. The surcharge above INR 50 lakh and the old regime are not modelled."},
}
TAX_RULES = {  # rule: (label for the editor, meaning)
    "relief": ("Personal relief (a period)", "taken off the tax, e.g. Kenya KES 2,400 a month"),
    "deduction": ("Standard deduction (a period)", "taken off the income before tax, e.g. India INR 75,000 a year"),
    "rebate_limit": ("No tax up to (taxable income)", "e.g. India INR 1,200,000 (section 87A)"),
    "cess": ("Cess on the tax, %", "added to the tax, e.g. India 4 %"),
}

STAFF_ROLES = {"admin": "Administrator", "editor": "Website editor"}

# Everything the administrator can change on the Settings page (key: group, label, type, default, help)
SITE_SETTINGS = {
    "site_name": ("Brand", "Website name", "text", "CalcWise", "Shown in the title of every page, the PDF reports and e-mails."),
    "logo": ("Brand", "Logo (PNG or JPG)", "image", "", "Square picture; it is made 256 x 256. Empty = the CalcWise logo."),
    "accent": ("Brand", "Main colour", "color", "#0d9488", "Buttons and links of the pages without their own colour."),
    "meta_description": ("Brand", "Description for search engines", "text",
                         "Free investment, home loan, EMI, savings goal, retirement, inflation and salary tax calculators with charts and schedules.", ""),
    "footer_copyright": ("Brand", "Line at the very bottom", "text", "", "Empty = '(c) year CalcWise'."),
    "contact_phone": ("Contact", "Phone number shown on the contact page", "text", "", "Optional."),
    "contact_address": ("Contact", "Address shown on the contact page", "text", "", "Optional."),
    "social_links": ("Contact", "Social links (one per line: name | https://...)", "lines", "GitHub | https://github.com/Mujyambere70", ""),
    "default_lang": ("Languages", "Language for new visitors", "choice:en,ru,fr", "en", "Used when the browser does not ask for one."),
    "langs_enabled": ("Languages", "Languages visitors can choose", "multi:en,ru,fr", "en,ru,fr", "English is always on."),
    "registration_open": ("Accounts", "New visitors can make an account", "bool", "1", ""),
    "max_saved": ("Accounts", "Most saved calculations per person", "int:10:2000", "200", ""),
    "max_alerts": ("Accounts", "Most rate alerts per account", "int:1:100", "10", ""),
    "max_qr": ("Accounts", "Most saved QR codes per person", "int:5:1000", "100", ""),
    "maintenance": ("Maintenance", "Maintenance mode (visitors see a message, staff can work)", "bool", "", ""),
    "maintenance_text": ("Maintenance", "Message during maintenance", "text",
                         "CalcWise is being updated. Please come back in a few minutes.", ""),
    "limit_api": ("Limits", "API calls a minute per network", "int:10:10000", "120", ""),
    "limit_login": ("Limits", "Sign-in attempts per network in 10 minutes", "int:3:200", "10", ""),
    "limit_register": ("Limits", "New accounts per network in an hour", "int:1:200", "5", ""),
    "limit_contact": ("Limits", "Contact messages per network in an hour", "int:1:200", "5", ""),
    "limit_pdf": ("Limits", "PDF reports a minute per network", "int:1:500", "20", ""),
    "rates_minutes": ("Exchange rates", "Download new rates at most every (minutes)", "int:10:1440", "60", ""),
    "pdf_footer": ("Reports", "Text at the bottom of every PDF report", "text",
                   "Results are estimates for planning - not financial advice.", ""),
    "mail_from_name": ("E-mail", "Sender name of e-mails", "text", "CalcWise", "The mail server itself is set with SMTP_* secrets."),
    "mail_signature": ("E-mail", "Signature under every e-mail", "text", "The CalcWise team", ""),
    "qr_categories_off": ("QR codes", "QR categories switched off (comma between codes)", "text", "", "See the list on the QR codes page."),
    "qr_default_color": ("QR codes", "Default colour of new QR codes", "color", "#0f172a", ""),
}


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class StoreError(ValueError):
    """A wrong value typed in the back office or in the account pages."""


# ------------------------------------------------------------------ safe mini-markup for pages

_LINK = re.compile(r"\[([^\]\n]{1,80})\]\(((?:https?://|/)[^\s)]{0,200})\)")
_BOLD = re.compile(r"\*\*([^*\n]{1,200})\*\*")


def _inline(text):
    out = html.escape(text, quote=True)
    out = _BOLD.sub(r"<strong>\1</strong>", out)

    def link(m):
        label, url = m.group(1), html.unescape(m.group(2))
        if url.startswith("//"):
            return m.group(0)
        ext = url.startswith("http")
        return (f'<a href="{html.escape(url, quote=True)}"' + (' rel="noopener" target="_blank"' if ext else "")
                + f">{label}</a>")
    return _LINK.sub(link, out)


def render_body(text):
    """'## ' headings, '- ' lists, **bold**, [link](/page or https://...), paragraphs.
    Everything is escaped first, so an editor can never put a script into a page."""
    blocks, para, items = [], [], []

    def flush():
        if para:
            blocks.append("<p>" + _inline(" ".join(para)) + "</p>")
            para.clear()
        if items:
            blocks.append("<ul>" + "".join(f"<li>{_inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.strip()
        if not line:
            flush()
        elif line.startswith("## "):
            flush()
            blocks.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith(("- ", "* ")):
            if para:
                flush()
            items.append(line[2:])
        else:
            if items:
                flush()
            para.append(line)
    flush()
    return "\n".join(blocks)


def clean(value, label, maximum, required=True):
    value = (value or "").replace("\r", "").strip()
    if required and not value:
        raise StoreError(f"Please fill in: {label}.")
    if len(value) > maximum:
        raise StoreError(f"{label} is too long (maximum {maximum} characters).")
    return value


class Store:
    def __init__(self, target):
        self.db = Database(target)
        self.db.init_schema(SCHEMA)
        self._cache = {}
        self.migrate()
        self.seed()

    def migrate(self):
        """Add the columns of version 3 to a database made by version 2 (nothing is lost)."""
        with self.connect() as c:
            have = {}
            for table, column, ddl in MIGRATIONS:
                if table not in have:
                    have[table] = set(c.columns(table))
                if column not in have[table]:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")  # nosec B608 - fixed names from MIGRATIONS
                    have[table].add(column)

    def connect(self):
        return self.db.connect()

    # ------------------------------------------------------------------ settings + defaults
    def setting(self, key, default=""):
        with self.connect() as c:
            r = c.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return r["value"] if r else default

    def set_setting(self, key, value):
        with self.connect() as c:
            c.execute("DELETE FROM settings WHERE key = ?", (key,))
            c.execute("INSERT INTO settings (key, value) VALUES (?, ?)", (key, str(value)))

    def seed(self):
        """Put the default content in an empty database (never overwrites what an editor changed)."""
        with self.connect() as c:                    # tax tables added in a later version are added to old databases
            have = {r[0] for r in c.execute("SELECT country FROM tax_tables")}
            filled = c.execute("SELECT COUNT(*) FROM site_texts").fetchone()[0]
            for code, tx in DEFAULT_TAXES.items():
                if code in have or not filled:
                    continue
                c.execute("INSERT INTO tax_tables (country, name, period, currency, bands, contributions, valid_from, source, "
                          "notes, rules, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (code, tx["name"], tx["period"], tx["currency"], json.dumps(tx["bands"]), json.dumps(tx["contributions"]),
                           tx["valid_from"], tx["source"], tx["notes"], json.dumps(tx.get("rules", {})), now()))
        with self.connect() as c:
            if c.execute("SELECT COUNT(*) FROM site_texts").fetchone()[0]:
                return
            t = now()
            for key, (_, _, value) in TEXTS.items():
                c.execute("INSERT INTO site_texts (key, value, updated_at) VALUES (?, ?, ?)", (key, value, t))
            c.execute("INSERT INTO site_texts (key, value, updated_at) VALUES (?, ?, ?)", ("default_currency", DEFAULT_CURRENCY, t))
            c.execute("INSERT INTO site_texts (key, value, updated_at) VALUES (?, ?, ?)", ("quick_pairs", QUICK_PAIRS, t))
            for slug, title, body in DEFAULT_PAGES:
                c.execute("INSERT INTO pages (slug, title, body, visible, in_footer, updated_at) VALUES (?, ?, ?, 1, 1, ?)",
                          (slug, title, body, t))
            for i, (topic, q, a) in enumerate(DEFAULT_FAQS, 1):
                c.execute("INSERT INTO faqs (question, answer, topic, position, visible, updated_at) VALUES (?, ?, ?, ?, 1, ?)",
                          (q, a, topic, i, t))
            for code, tx in DEFAULT_TAXES.items():
                c.execute("INSERT INTO tax_tables (country, name, period, currency, bands, contributions, valid_from, source, "
                          "notes, rules, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (code, tx["name"], tx["period"], tx["currency"], json.dumps(tx["bands"]),
                           json.dumps(tx["contributions"]), tx["valid_from"], tx["source"], tx["notes"],
                           json.dumps(tx.get("rules", {})), t))

    # ------------------------------------------------------------------ audit + history
    def audit(self, who, action, target="", details="", staff_id=0):
        with self.connect() as c:
            c.execute("INSERT INTO audit (staff_id, who, action, target, details, at) VALUES (?, ?, ?, ?, ?, ?)",
                      (staff_id, who, action, str(target)[:120], str(details)[:500], now()))

    def audit_log(self, limit=200):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (limit,))]

    def _history(self, c, kind, ref, data, who):
        c.execute("INSERT INTO content_history (kind, ref, data, changed_by, at) VALUES (?, ?, ?, ?, ?)",
                  (kind, str(ref), json.dumps(data, ensure_ascii=False), who, now()))

    def history(self, kind, ref, limit=20):
        with self.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM content_history WHERE kind = ? AND ref = ? "
                                               "ORDER BY id DESC LIMIT ?", (kind, str(ref), limit))]
        for r in rows:
            r["data"] = json.loads(r["data"])
        return rows

    def restore(self, hist_id, who):
        with self.connect() as c:
            h = c.execute("SELECT * FROM content_history WHERE id = ?", (hist_id,)).fetchone()
        if not h:
            raise StoreError("This version cannot be restored.")
        data = json.loads(h["data"])
        if h["kind"] == "text":
            self.save_texts({h["ref"]: data["value"]}, who)
        elif h["kind"] == "page":
            self.save_page(h["ref"], data, who)
        elif h["kind"] == "faq":
            self.save_faq(int(h["ref"]), data, who)
        elif h["kind"] == "tax":
            self.save_tax(h["ref"], data, who)
        else:
            raise StoreError("This version cannot be restored.")
        return h["kind"], h["ref"]

    # ------------------------------------------------------------------ translations of content
    def tr(self, kind, ref, field, lang, value):
        """The translation of one field, or the English value."""
        if lang == "en" or not lang:
            return value
        key = (kind, str(ref), field, lang)
        if key not in self._cache:
            with self.connect() as c:
                r = c.execute("SELECT value FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                              key).fetchone()
            self._cache[key] = r["value"] if r else None
        return self._cache[key] or value

    def translations(self, kind, ref):
        with self.connect() as c:
            rows = c.execute("SELECT field, lang, value FROM content_tr WHERE kind = ? AND ref = ?", (kind, str(ref))).fetchall()
        out = {}
        for r in rows:
            out.setdefault(r["lang"], {})[r["field"]] = r["value"]
        return out

    def save_translation(self, kind, ref, lang, fields, who):
        if lang not in LANGS or lang == "en":
            raise StoreError("Please choose Russian or French.")
        with self.connect() as c:
            for field, value in fields.items():
                value = clean(value, field, 20000, required=False)
                c.execute("DELETE FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                          (kind, str(ref), field, lang))
                if value:
                    c.execute("INSERT INTO content_tr (kind, ref, field, lang, value) VALUES (?, ?, ?, ?, ?)",
                              (kind, str(ref), field, lang, value))
        self._cache.clear()
        self.audit(who, f"Translated {kind} ({lang})", ref)

    # ------------------------------------------------------------------ short texts
    def texts(self, lang="en"):
        with self.connect() as c:
            rows = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM site_texts")}
        return {k: self.tr("text", k, "value", lang, v) for k, v in rows.items()}

    def save_texts(self, values, who):
        changed = 0
        with self.connect() as c:
            old = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM site_texts")}
            for key, value in values.items():
                if key not in old:
                    continue
                if key == "default_currency":
                    from currencies import CURRENCY_LIST
                    if value not in {x["code"] for x in CURRENCY_LIST}:
                        raise StoreError("Please choose a currency.")
                if key == "quick_pairs":
                    value = self._check_pairs(value)
                value = clean(value, TEXTS.get(key, ("", key))[1], 600)
                if value == old[key]:
                    continue
                self._history(c, "text", key, {"value": old[key]}, who)
                c.execute("UPDATE site_texts SET value = ?, updated_at = ? WHERE key = ?", (value, now(), key))
                changed += 1
        self._cache.clear()
        if changed:
            self.audit(who, "Website texts changed", f"{changed} text(s)")
        return changed

    @staticmethod
    def _check_pairs(value):
        from currencies import CURRENCY_LIST
        codes = {x["code"] for x in CURRENCY_LIST} | {"USD"}
        pairs = []
        for part in re.split(r"[,\s]+", value.upper()):
            if not part:
                continue
            m = re.fullmatch(r"([A-Z]{3,4})-([A-Z]{3,4})", part)
            if not m or m.group(1) not in codes or m.group(2) not in codes or m.group(1) == m.group(2):
                raise StoreError(f"Quick pairs: '{part}' is not like USD-RWF.")
            pairs.append(part)
        if not 1 <= len(pairs) <= 12:
            raise StoreError("Please give between 1 and 12 quick pairs.")
        return ", ".join(pairs)

    def quick_pairs(self):
        return [p.split("-") for p in self.texts()["quick_pairs"].split(", ") if "-" in p]

    # ------------------------------------------------------------------ pages
    def pages(self, visible_only=False):
        with self.connect() as c:
            sql = "SELECT * FROM pages" + (" WHERE visible = 1" if visible_only else "") + " ORDER BY slug"  # nosec B608 - fixed text
            return [dict(r) for r in c.execute(sql)]

    def page(self, slug, lang="en"):
        with self.connect() as c:
            r = c.execute("SELECT * FROM pages WHERE slug = ?", (slug,)).fetchone()
        if not r:
            return None
        p = dict(r)
        p["title"] = self.tr("page", slug, "title", lang, p["title"])
        p["body"] = self.tr("page", slug, "body", lang, p["body"])
        p["html"] = render_body(p["body"])
        return p

    def save_page(self, slug, f, who, new=False):
        slug = (slug or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,40}", slug):
            raise StoreError("The address may have small letters, numbers and - (e.g. student-loans).")
        title = clean(f.get("title"), "Title", 120)
        body = clean(f.get("body"), "Text", 20000)
        visible = 1 if f.get("visible") in (1, True, "1", "on") else 0
        footer = 1 if f.get("in_footer") in (1, True, "1", "on") else 0
        with self.connect() as c:
            old = c.execute("SELECT * FROM pages WHERE slug = ?", (slug,)).fetchone()
            if new and old:
                raise StoreError("A page with this address already exists.")
            if old:
                self._history(c, "page", slug, {k: old[k] for k in ("title", "body", "visible", "in_footer")}, who)
                c.execute("UPDATE pages SET title = ?, body = ?, visible = ?, in_footer = ?, updated_at = ? WHERE slug = ?",
                          (title, body, visible, footer, now(), slug))
            else:
                c.execute("INSERT INTO pages (slug, title, body, visible, in_footer, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                          (slug, title, body, visible, footer, now()))
        self._cache.clear()
        self.audit(who, "Page saved", slug)
        return slug

    def delete_page(self, slug, who):
        with self.connect() as c:
            old = c.execute("SELECT * FROM pages WHERE slug = ?", (slug,)).fetchone()
            if not old:
                raise StoreError("Page not found.")
            self._history(c, "page", slug, {k: old[k] for k in ("title", "body", "visible", "in_footer")}, who)
            c.execute("DELETE FROM pages WHERE slug = ?", (slug,))
            c.execute("DELETE FROM content_tr WHERE kind = 'page' AND ref = ?", (slug,))
        self.audit(who, "Page deleted", slug)

    # ------------------------------------------------------------------ FAQ
    def faqs(self, lang="en", visible_only=True, q=""):
        with self.connect() as c:
            sql = "SELECT * FROM faqs" + (" WHERE visible = 1" if visible_only else "") + " ORDER BY position, id"  # nosec B608 - fixed text
            rows = [dict(r) for r in c.execute(sql)]
        for r in rows:
            r["question"] = self.tr("faq", r["id"], "question", lang, r["question"])
            r["answer"] = self.tr("faq", r["id"], "answer", lang, r["answer"])
            r["topic_tr"] = r["topic"]
        if q:
            words = q.lower().split()
            rows = [r for r in rows if all(w in (r["question"] + " " + r["answer"]).lower() for w in words)]
        return rows

    def faq(self, fid):
        with self.connect() as c:
            r = c.execute("SELECT * FROM faqs WHERE id = ?", (fid,)).fetchone()
        return dict(r) if r else None

    def save_faq(self, fid, f, who):
        q = clean(f.get("question"), "Question", 200)
        a = clean(f.get("answer"), "Answer", 2000)
        topic = clean(f.get("topic") or "General", "Topic", 40)
        try:
            pos = int(f.get("position") or 0)
        except (TypeError, ValueError):
            raise StoreError("The order must be a number.")
        vis = 1 if f.get("visible") in (1, True, "1", "on") else 0
        with self.connect() as c:
            if fid:
                old = c.execute("SELECT * FROM faqs WHERE id = ?", (fid,)).fetchone()
                if not old:
                    raise StoreError("Question not found.")
                self._history(c, "faq", fid, {k: old[k] for k in ("question", "answer", "topic", "position", "visible")}, who)
                c.execute("UPDATE faqs SET question = ?, answer = ?, topic = ?, position = ?, visible = ?, updated_at = ? "
                          "WHERE id = ?", (q, a, topic, pos, vis, now(), fid))
            else:
                fid = c.execute("INSERT INTO faqs (question, answer, topic, position, visible, updated_at) "
                                "VALUES (?, ?, ?, ?, ?, ?)", (q, a, topic, pos, vis, now())).lastrowid
        self._cache.clear()
        self.audit(who, "FAQ saved", f"#{fid} {q}")
        return fid

    def delete_faq(self, fid, who):
        with self.connect() as c:
            old = c.execute("SELECT * FROM faqs WHERE id = ?", (fid,)).fetchone()
            if not old:
                raise StoreError("Question not found.")
            self._history(c, "faq", fid, {k: old[k] for k in ("question", "answer", "topic", "position", "visible")}, who)
            c.execute("DELETE FROM faqs WHERE id = ?", (fid,))
            c.execute("DELETE FROM content_tr WHERE kind = 'faq' AND ref = ?", (str(fid),))
        self.audit(who, "FAQ deleted", f"#{fid}")

    # ------------------------------------------------------------------ notices
    def notices(self, lang="en", active_only=True):
        today = date.today().isoformat()
        with self.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM notices ORDER BY id DESC")]
        out = []
        for r in rows:
            r["active"] = bool(r["visible"]) and (not r["starts"] or r["starts"] <= today) and (not r["ends"] or r["ends"] >= today)
            if active_only and not r["active"]:
                continue
            r["title"] = self.tr("notice", r["id"], "title", lang, r["title"])
            r["body"] = self.tr("notice", r["id"], "body", lang, r["body"])
            out.append(r)
        return out

    def save_notice(self, nid, f, who):
        title = clean(f.get("title"), "Title", 80)
        body = clean(f.get("body"), "Text", 400)
        style = f.get("style") if f.get("style") in NOTICE_STYLES else "info"
        starts, ends = (f.get("starts") or "").strip(), (f.get("ends") or "").strip()
        for d in (starts, ends):
            if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
                raise StoreError("Dates must look like 2026-12-31.")
        if starts and ends and ends < starts:
            raise StoreError("The end date is before the start date.")
        vis = 1 if f.get("visible") in (1, True, "1", "on") else 0
        with self.connect() as c:
            if nid:
                c.execute("UPDATE notices SET title = ?, body = ?, style = ?, starts = ?, ends = ?, visible = ?, updated_at = ? "
                          "WHERE id = ?", (title, body, style, starts, ends, vis, now(), nid))
            else:
                nid = c.execute("INSERT INTO notices (title, body, style, starts, ends, visible, updated_at) "
                                "VALUES (?, ?, ?, ?, ?, ?, ?)", (title, body, style, starts, ends, vis, now())).lastrowid
        self._cache.clear()
        self.audit(who, "Notice saved", f"#{nid} {title}")
        return nid

    def delete_notice(self, nid, who):
        with self.connect() as c:
            c.execute("DELETE FROM notices WHERE id = ?", (nid,))
            c.execute("DELETE FROM content_tr WHERE kind = 'notice' AND ref = ?", (str(nid),))
        self.audit(who, "Notice deleted", f"#{nid}")

    # ------------------------------------------------------------------ calculator settings (labels, help, defaults ...)
    def calc_settings(self):
        """{kind: {field: {attr: value}}}; field '' holds title / tagline / hidden of the calculator."""
        with self.connect() as c:
            rows = c.execute("SELECT kind, field, attr, value FROM calc_settings").fetchall()
        out = {}
        for r in rows:
            out.setdefault(r["kind"], {}).setdefault(r["field"], {})[r["attr"]] = r["value"]
        return out

    def save_calc_settings(self, kind, values, who):
        """values = {(field, attr): value}; an empty value removes the change (back to the built-in text)."""
        changed = 0
        with self.connect() as c:
            for (field, attr), value in values.items():
                value = (value or "").strip()
                old = c.execute("SELECT value FROM calc_settings WHERE kind = ? AND field = ? AND attr = ?",
                                (kind, field, attr)).fetchone()
                if (old["value"] if old else "") == value:
                    continue
                c.execute("DELETE FROM calc_settings WHERE kind = ? AND field = ? AND attr = ?", (kind, field, attr))
                if value:
                    c.execute("INSERT INTO calc_settings (kind, field, attr, value, updated_at) VALUES (?, ?, ?, ?, ?)",
                              (kind, field, attr, value, now()))
                changed += 1
        if changed:
            self.audit(who, "Calculator settings changed", kind, f"{changed} change(s)")
        return changed

    # ------------------------------------------------------------------ tax tables
    def tax_tables(self):
        with self.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM tax_tables ORDER BY country")]
        for r in rows:
            r["bands"] = json.loads(r["bands"])
            r["contributions"] = [list(x) + [None, False][len(x) - 3:] if len(x) < 5 else list(x) for x in json.loads(r["contributions"])]
            r["rules"] = json.loads(r.get("rules") or "{}")
        return {r["country"]: r for r in rows}

    def save_tax(self, country, f, who):
        tables = self.tax_tables()
        if country not in tables:
            raise StoreError("Unknown tax table.")
        bands = f.get("bands")
        if isinstance(bands, str):
            bands = parse_bands(bands)
        contributions = f.get("contributions")
        if isinstance(contributions, str):
            contributions = parse_contributions(contributions)
        valid = (f.get("valid_from") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", valid):
            raise StoreError("'Valid from' must look like 2026-01-01.")
        source = clean(f.get("source"), "Source", 300, required=False)
        if source and not source.startswith("https://"):
            raise StoreError("The source must be an https:// address.")
        notes = clean(f.get("notes"), "Notes", 1000, required=False)
        name = clean(f.get("name") or tables[country]["name"], "Name", 120)
        old = tables[country]
        rules = f.get("rules") if isinstance(f.get("rules"), dict) else old["rules"]
        if any(f"rule_{k}" in f for k in TAX_RULES):
            rules = {}
            for k in TAX_RULES:
                v = str(f.get(f"rule_{k}", "")).replace(",", "").replace(" ", "").strip()
                if not v:
                    continue
                try:
                    v = float(v)
                except ValueError:
                    raise StoreError(f"{TAX_RULES[k][0]}: numbers only.")
                if v < 0 or (k == "cess" and v > 50):
                    raise StoreError(f"{TAX_RULES[k][0]}: the number is not possible.")
                rules[k] = int(v) if v.is_integer() else v
            if rules.get("rebate_limit") and f.get("rule_marginal_relief"):
                rules["marginal_relief"] = True
        with self.connect() as c:
            self._history(c, "tax", country, {k: old[k] for k in ("name", "bands", "contributions", "valid_from", "source",
                                                                   "notes", "rules")}, who)
            c.execute("UPDATE tax_tables SET name = ?, bands = ?, contributions = ?, valid_from = ?, source = ?, notes = ?, "
                      "rules = ?, updated_at = ? WHERE country = ?",
                      (name, json.dumps(bands), json.dumps(contributions), valid, source, notes, json.dumps(rules), now(), country))
        self.audit(who, "Tax table changed", country)

    # ------------------------------------------------------------------ site settings (version 3)
    def site(self, key=None):
        """All site settings (defaults + what the administrator changed), or one of them."""
        if "site" not in self._cache:
            values = {k: v[3] for k, v in SITE_SETTINGS.items()}
            with self.connect() as c:
                for r in c.execute("SELECT key, value FROM settings WHERE key LIKE 'site.%'"):
                    if r["key"][5:] in values:
                        values[r["key"][5:]] = r["value"]
            self._cache["site"] = values
        return self._cache["site"] if key is None else self._cache["site"].get(key, "")

    def site_int(self, key):
        try:
            return int(self.site(key))
        except (TypeError, ValueError):
            return int(SITE_SETTINGS[key][3])

    def save_site(self, values, who):
        """values: {key: text}. Every value is checked against its type. Returns the number of changes."""
        old, changed, done = self.site(), 0, []
        clean_values = {}
        for key, value in values.items():
            if key not in SITE_SETTINGS:
                continue
            group, label, typ, default, _ = SITE_SETTINGS[key]
            value = "" if value is None else str(value).strip()
            if typ == "bool":
                value = "1" if value in ("1", "on", "true", "yes") else ""
            elif typ.startswith("int:"):
                lo, hi = (int(x) for x in typ.split(":")[1:])
                try:
                    n = int(value.replace(",", ""))
                except ValueError:
                    raise StoreError(f"{label}: numbers only.")
                if not lo <= n <= hi:
                    raise StoreError(f"{label}: between {lo} and {hi}.")
                value = str(n)
            elif typ == "color":
                if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                    raise StoreError(f"{label}: a colour like #0d9488.")
                value = value.lower()
            elif typ.startswith("choice:"):
                if value not in typ[7:].split(","):
                    raise StoreError(f"{label}: please choose from the list.")
            elif typ.startswith("multi:"):
                allowed = typ[6:].split(",")
                parts = [x for x in allowed if x in {p.strip() for p in value.split(",")}] or ["en"]
                if "en" not in parts:
                    parts.insert(0, "en")
                value = ",".join(parts)
            elif typ == "lines":
                lines = []
                for line in value.replace("\r", "").split("\n"):
                    if not line.strip():
                        continue
                    name, _, url = (x.strip() for x in line.partition("|"))
                    if not name or not url.startswith("https://") or len(name) > 30 or len(url) > 200:
                        raise StoreError(f"{label}: write 'name | https://...' on every line.")
                    lines.append(f"{name} | {url}")
                value = "\n".join(lines[:10])
            elif typ == "image":
                pass                                     # checked by save_site_image()
            else:
                value = clean(value, label, 300, required=False)
                if key == "site_name" and not value:
                    raise StoreError("The website needs a name.")
            clean_values[key] = value
        with self.connect() as c:
            for key, value in clean_values.items():
                if old.get(key) == value:
                    continue
                c.execute("DELETE FROM settings WHERE key = ?", ("site." + key,))
                c.execute("INSERT INTO settings (key, value) VALUES (?, ?)", ("site." + key, value))
                changed += 1
                done.append(key)
        for key in done:
            self.audit(who, "Setting changed", key,
                       clean_values[key][:80] if SITE_SETTINGS[key][2] != "image" else "picture")
        self._cache.pop("site", None)
        return changed

    def social_links(self):
        out = []
        for line in self.site("social_links").split("\n"):
            name, _, url = (x.strip() for x in line.partition("|"))
            if name and url.startswith("https://"):
                out.append((name, url))
        return out

    # ------------------------------------------------------------------ interface translations changed by the staff
    def ui_overrides(self, lang):
        key = "ui:" + lang
        if key not in self._cache:
            with self.connect() as c:
                self._cache[key] = {r["ref"]: r["value"] for r in c.execute(
                    "SELECT ref, value FROM content_tr WHERE kind = 'ui' AND lang = ?", (lang,))}
        return self._cache[key]

    def save_ui_override(self, english, lang, value, who):
        english = " ".join((english or "").split())
        if not english or lang not in LANGS or lang == "en":
            raise StoreError("Please choose Russian or French.")
        value = " ".join((value or "").split())
        if value and sorted(re.findall(r"\{\w+\}", english)) != sorted(re.findall(r"\{\w+\}", value)):
            raise StoreError("Keep the same {0} gaps as the English text.")
        with self.connect() as c:
            c.execute("DELETE FROM content_tr WHERE kind = 'ui' AND ref = ? AND lang = ?", (english, lang))
            if value:
                c.execute("INSERT INTO content_tr (kind, ref, field, lang, value) VALUES ('ui', ?, 'text', ?, ?)",
                          (english, lang, value))
        self._cache.pop("ui:" + lang, None)
        self.audit(who, "Interface translation changed", f"{lang}: {english[:60]}", value[:80])

    # ------------------------------------------------------------------ e-mail outbox (version 3)
    def queue_mail(self, to, subject, body, kind=""):
        with self.connect() as c:
            return c.execute("INSERT INTO outbox (to_addr, subject, body, kind, created_at) VALUES (?, ?, ?, ?, ?)",
                             (to[:200], subject[:200], body[:8000], kind, now())).lastrowid

    def outbox(self, limit=200):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id DESC LIMIT ?", (limit,))]

    def mail_done(self, mid, status, error=""):
        with self.connect() as c:
            c.execute("UPDATE outbox SET status = ?, error = ?, sent_at = ? WHERE id = ?", (status, error[:300], now(), mid))

    # ------------------------------------------------------------------ password-reset links (version 3)
    def new_reset_token(self, who, account_id, hours=1):
        import secrets, hashlib, time as _t
        token = secrets.token_urlsafe(32)
        with self.connect() as c:
            c.execute("DELETE FROM reset_tokens WHERE expires < ?", (_t.time(),))
            c.execute("INSERT INTO reset_tokens (token_hash, who, account_id, expires) VALUES (?, ?, ?, ?)",
                      (hashlib.sha256(token.encode()).hexdigest(), who, account_id, _t.time() + hours * 3600))
        return token

    def use_reset_token(self, token, consume=True):
        """(who, account id) of a valid unused token, or None. Only a hash of the token is kept."""
        import hashlib, time as _t
        h = hashlib.sha256((token or "").encode()).hexdigest()
        with self.connect() as c:
            r = c.execute("SELECT * FROM reset_tokens WHERE token_hash = ?", (h,)).fetchone()
            if not r or r["used"] or r["expires"] < _t.time():
                return None
            if consume:
                c.execute("UPDATE reset_tokens SET used = 1 WHERE token_hash = ?", (h,))
        return r["who"], r["account_id"]

    # ------------------------------------------------------------------ unique visitors (version 3)
    def count_visitor(self, vid):
        """vid is already a hash of the browser code, so no personal data is kept."""
        day = datetime.now().strftime("%Y-%m-%d")
        key = "v:" + day + vid
        if key in self._cache:
            return
        with self.connect() as c:
            if c.is_postgres:
                c.execute("INSERT INTO visitors (day, vid) VALUES (?, ?) ON CONFLICT DO NOTHING", (day, vid))
            else:
                c.execute("INSERT OR IGNORE INTO visitors (day, vid) VALUES (?, ?)", (day, vid))
        if len(self._cache) > 20000:
            self._cache = {k: v for k, v in self._cache.items() if not k.startswith("v:")}
        self._cache[key] = True

    def visitors(self, days=30):
        since = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        with self.connect() as c:
            return {r["day"]: r["n"] for r in c.execute(
                "SELECT day, COUNT(*) AS n FROM visitors WHERE day >= ? GROUP BY day ORDER BY day", (since,))}

    # ------------------------------------------------------------------ saved QR codes (version 3)
    def qr_list(self, owner):
        with self.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM qr_codes WHERE owner = ? ORDER BY id DESC", (owner,))]
        for r in rows:
            r["data"], r["style"] = json.loads(r["data"]), json.loads(r["style"])
        return rows

    def qr_save(self, owner, name, category, data, style):
        name = " ".join((name or "").split())[:60] or category
        limit = self.site_int("max_qr")
        with self.connect() as c:
            if c.execute("SELECT COUNT(*) FROM qr_codes WHERE owner = ?", (owner,)).fetchone()[0] >= limit:
                raise StoreError("You have saved the most QR codes allowed. Delete some old ones first.")
            return c.execute("INSERT INTO qr_codes (owner, name, category, data, style, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                             (owner, name, category, json.dumps(data, ensure_ascii=False), json.dumps(style), now())).lastrowid

    def qr_delete(self, owner, qid):
        with self.connect() as c:
            return c.execute("DELETE FROM qr_codes WHERE id = ? AND owner = ?", (qid, owner)).rowcount

    # ------------------------------------------------------------------ contact messages
    def add_message(self, f):
        name = clean(f.get("name"), "Your name", 80)
        email = clean(f.get("email"), "E-mail", 120)
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise StoreError("Please enter a valid e-mail.")
        topic = f.get("topic") if f.get("topic") in ("Question", "Mistake", "Idea", "Other") else "Other"
        body = clean(f.get("body"), "Message", 3000)
        if len(body) < 10:
            raise StoreError("Please write at least 10 characters.")
        with self.connect() as c:
            return c.execute("INSERT INTO messages (name, email, topic, body, created_at) VALUES (?, ?, ?, ?, ?)",
                             (name, email, topic, body, now())).lastrowid

    def messages(self, status=""):
        with self.connect() as c:
            if status:
                return [dict(r) for r in c.execute("SELECT * FROM messages WHERE status = ? ORDER BY id DESC", (status,))]
            return [dict(r) for r in c.execute("SELECT * FROM messages ORDER BY id DESC")]

    def update_message(self, mid, status, note, who):
        if status not in ("New", "Answered", "Closed"):
            raise StoreError("Unknown status.")
        with self.connect() as c:
            if c.execute("UPDATE messages SET status = ?, note = ?, handled_by = ? WHERE id = ?",
                         (status, clean(note, "Note", 1000, required=False), who, mid)).rowcount == 0:
                raise StoreError("Message not found.")
        self.audit(who, f"Message {status.lower()}", f"#{mid}")

    def delete_message(self, mid, who):
        with self.connect() as c:
            if c.execute("DELETE FROM messages WHERE id = ?", (mid,)).rowcount == 0:
                raise StoreError("Message not found.")
        self.audit(who, "Message deleted", f"#{mid}")

    # ------------------------------------------------------------------ usage counts (no personal data)
    def count_use(self, kind):
        day = date.today().isoformat()
        with self.connect() as c:
            c.execute("INSERT INTO usage (day, kind, n) VALUES (?, ?, 1) "
                      "ON CONFLICT (day, kind) DO UPDATE SET n = usage.n + 1", (day, kind))

    def usage(self, days=30):
        since = (date.today() - timedelta(days=days - 1)).isoformat()
        with self.connect() as c:
            rows = c.execute("SELECT day, kind, n FROM usage WHERE day >= ? ORDER BY day", (since,)).fetchall()
        by_kind, by_day = {}, {}
        for r in rows:
            by_kind[r["kind"]] = by_kind.get(r["kind"], 0) + r["n"]
            by_day[r["day"]] = by_day.get(r["day"], 0) + r["n"]
        return {"by_kind": dict(sorted(by_kind.items(), key=lambda x: -x[1])), "by_day": by_day,
                "total": sum(by_kind.values())}

    # ------------------------------------------------------------------ rate limits (shared by all server processes)
    def rate_ok(self, key, limit, seconds):
        slot = int(time.time() // seconds)
        with self.connect() as c:
            c.execute("INSERT INTO rate_hits (key, slot, n) VALUES (?, ?, 1) "
                      "ON CONFLICT (key, slot) DO UPDATE SET n = rate_hits.n + 1", (key, slot))
            n = c.execute("SELECT n FROM rate_hits WHERE key = ? AND slot = ?", (key, slot)).fetchone()[0]
            if slot % 50 == 0:
                c.execute("DELETE FROM rate_hits WHERE slot < ?", (slot - 100,))
        return n <= limit

    # ------------------------------------------------------------------ errors
    def log_error(self, path, text):
        try:
            with self.connect() as c:
                c.execute("INSERT INTO error_log (at, path, text) VALUES (?, ?, ?)", (now(), path[:200], text[:2000]))
        except Exception:
            pass

    def errors(self, limit=50):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM error_log ORDER BY id DESC LIMIT ?", (limit,))]


def parse_bands(text):
    """'60000 0' lines -> [[60000, 0], ...]; the last line 'above 30' (or '- 30') has no upper limit."""
    bands, last = [], 0
    lines = [l.strip() for l in (text or "").replace("\r", "").split("\n") if l.strip()]
    if not lines:
        raise StoreError("Please give at least one tax band.")
    for i, line in enumerate(lines):
        parts = line.replace(",", "").replace("%", "").split()
        if len(parts) != 2:
            raise StoreError(f"Band line {i + 1}: write the upper limit and the rate, e.g. '100000 10'.")
        limit, rate = parts
        try:
            rate = float(rate)
            limit = None if limit.lower() in ("above", "-", "rest") else float(limit)
        except ValueError:
            raise StoreError(f"Band line {i + 1}: numbers only.")
        if not 0 <= rate <= 100:
            raise StoreError(f"Band line {i + 1}: the rate must be 0-100 %.")
        if limit is None and i != len(lines) - 1:
            raise StoreError("Only the last band can be 'above'.")
        if limit is not None and limit <= last:
            raise StoreError(f"Band line {i + 1}: limits must grow from band to band.")
        bands.append([int(limit) if limit is not None and limit == int(limit) else limit, rate])
        last = limit or last
    if bands[-1][0] is not None:
        bands.append([None, bands[-1][1]])
    return bands


def parse_contributions(text):
    """Lines 'name; employee %; employer %' with two optional parts:
         'max 6480'    - the highest amount a period (for each side)
         'before tax'  - taken off the income before the tax is worked out
       -> [[name, employee %, employer %, cap or None, before tax], ...]"""
    out = []
    for i, line in enumerate(l.strip() for l in (text or "").replace("\r", "").split("\n")):
        if not line:
            continue
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 3 or not parts[0]:
            raise StoreError(f"Contribution line {i + 1}: write 'name; employee %; employer %'.")
        try:
            a, b = float(parts[1].rstrip("%")), float(parts[2].rstrip("%"))
        except ValueError:
            raise StoreError(f"Contribution line {i + 1}: numbers only.")
        if not (0 <= a <= 50 and 0 <= b <= 50):
            raise StoreError(f"Contribution line {i + 1}: rates must be 0-50 %.")
        cap, before = None, False
        for extra in parts[3:]:
            low = extra.lower()
            if low.startswith("max"):
                try:
                    cap = float(low[3:].replace(",", "").strip())
                except ValueError:
                    raise StoreError(f"Contribution line {i + 1}: write the highest amount like 'max 6480'.")
                cap = int(cap) if cap.is_integer() else cap
            elif low in ("before tax", "deductible"):
                before = True
            elif low:
                raise StoreError(f"Contribution line {i + 1}: '{extra}' is not understood (use 'max 6480' or 'before tax').")
        out.append([parts[0][:60], a, b, cap, before])
    if len(out) > 8:
        raise StoreError("At most 8 contributions.")
    return out


def contributions_text(rows):
    """The editor's text for [[name, a, b, cap, before tax]] - the opposite of parse_contributions()."""
    num = lambda v: int(v) if float(v).is_integer() else v
    lines = []
    for r in rows:
        r = list(r) + [None, False][len(r) - 3:] if len(r) < 5 else r
        line = f"{r[0]}; {num(r[1])}; {num(r[2])}"
        if r[3] is not None:
            line += f"; max {num(r[3])}"
        if r[4]:
            line += "; before tax"
        lines.append(line)
    return "\n".join(lines)
