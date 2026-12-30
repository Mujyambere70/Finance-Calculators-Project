"""
store.py - everything CalcWise keeps in the database (version 1.2).

Version 1.1 kept only the saved calculations. Version 1.2 keeps:
  - accounts of visitors (so saved calculations follow them to every device) and their rate alerts,
  - the staff of the back office (administrator / editor) and the audit log,
  - ALL the content of the website: short texts, pages, FAQ, notices, the labels, help texts and default
    values of every calculator, the tax tables, the quick currency pairs - with a history of every
    change and translations into Russian and French,
  - messages sent with the contact form, anonymous usage counts, rate limits and errors.

The same SQL runs on SQLite (computer) and PostgreSQL / Neon (online) through db.py.
"""

import hashlib
import hmac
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
CREATE TABLE IF NOT EXISTS return_sets (
    code       TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT '',
    notes      TEXT NOT NULL DEFAULT '',
    returns    TEXT NOT NULL,
    visible    INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    prefix     TEXT NOT NULL,
    key_hash   TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    last_used  TEXT NOT NULL DEFAULT '',
    calls      INTEGER NOT NULL DEFAULT 0,
    revoked    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS qr_scans (
    qr_id INTEGER NOT NULL,
    day   TEXT NOT NULL,
    n     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (qr_id, day)
);
CREATE INDEX IF NOT EXISTS idx_outbox_status ON outbox(status, id);
CREATE INDEX IF NOT EXISTS idx_audit_at ON audit(at);
CREATE INDEX IF NOT EXISTS idx_alerts_user ON rate_alerts(user_id);
-- version 1.4: sign-in with Google, Microsoft, Apple, Facebook, Yandex or GitHub (social.py)
CREATE TABLE IF NOT EXISTS user_logins (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider   TEXT NOT NULL,
    subject    TEXT NOT NULL,
    email      TEXT NOT NULL DEFAULT '',
    name       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    last_used  TEXT NOT NULL DEFAULT '',
    UNIQUE (provider, subject)
);
CREATE INDEX IF NOT EXISTS idx_user_logins_user ON user_logins (user_id);
-- version 1.5: goal tracking (the real money put aside each month for a saved plan)
CREATE TABLE IF NOT EXISTS plan_entries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    saved_id   INTEGER NOT NULL REFERENCES saved(id) ON DELETE CASCADE,
    month      TEXT NOT NULL,
    deposit    REAL NOT NULL DEFAULT 0,
    balance    REAL,
    note       TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (saved_id, month)
);
-- version 1.5: passkeys (WebAuthn) - only the public key is kept
CREATE TABLE IF NOT EXISTS user_passkeys (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cred_id     TEXT NOT NULL UNIQUE,
    public_key  TEXT NOT NULL,
    alg         INTEGER NOT NULL,
    sign_count  INTEGER NOT NULL DEFAULT 0,
    name        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    last_used   TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_user_passkeys_user ON user_passkeys (user_id);
-- version 1.6: expense tracker (owner = the browser or the account, like saved calculations)
CREATE TABLE IF NOT EXISTS expenses (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    owner      TEXT NOT NULL,
    day        TEXT NOT NULL,
    amount     REAL NOT NULL,
    currency   TEXT NOT NULL DEFAULT 'USD',
    category   TEXT NOT NULL DEFAULT 'other',
    note       TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_expenses_owner ON expenses (owner, day);
CREATE TABLE IF NOT EXISTS money_profile (
    owner       TEXT PRIMARY KEY,
    income      REAL NOT NULL DEFAULT 0,
    currency    TEXT NOT NULL DEFAULT '',
    needs_pct   INTEGER NOT NULL DEFAULT 50,
    wants_pct   INTEGER NOT NULL DEFAULT 30,
    savings_pct INTEGER NOT NULL DEFAULT 20,
    updated_at  TEXT NOT NULL
);
-- version 1.6: MarketPulse (prices kept for some hours, watch lists, news with a mood score)
CREATE TABLE IF NOT EXISTS market_series (
    symbol     TEXT PRIMARY KEY,
    kind       TEXT NOT NULL,
    name       TEXT NOT NULL DEFAULT '',
    currency   TEXT NOT NULL DEFAULT '',
    source     TEXT NOT NULL DEFAULT '',
    fetched_ts REAL NOT NULL DEFAULT 0,
    error      TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS market_prices (
    symbol TEXT NOT NULL,
    day    TEXT NOT NULL,
    close  REAL NOT NULL,
    volume REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (symbol, day)
);
CREATE TABLE IF NOT EXISTS market_watch (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    owner    TEXT NOT NULL,
    symbol   TEXT NOT NULL,
    added_at TEXT NOT NULL,
    UNIQUE (owner, symbol)
);
CREATE TABLE IF NOT EXISTS market_news (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    source     TEXT NOT NULL,
    title      TEXT NOT NULL,
    link       TEXT NOT NULL UNIQUE,
    published  TEXT NOT NULL DEFAULT '',
    summary    TEXT NOT NULL DEFAULT '',
    score      REAL NOT NULL DEFAULT 0,
    label      TEXT NOT NULL DEFAULT 'neutral',
    words      TEXT NOT NULL DEFAULT '',
    fetched_ts REAL NOT NULL DEFAULT 0
);
-- version 1.6: EventPass
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code        TEXT NOT NULL UNIQUE,
    checkin_key TEXT NOT NULL,
    title       TEXT NOT NULL,
    starts      TEXT NOT NULL,
    ends        TEXT NOT NULL DEFAULT '',
    place       TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    capacity    INTEGER NOT NULL DEFAULT 100,
    tables      INTEGER NOT NULL DEFAULT 0,
    seats       INTEGER NOT NULL DEFAULT 8,
    open_signup INTEGER NOT NULL DEFAULT 0,
    chat_on     INTEGER NOT NULL DEFAULT 1,
    tz          TEXT NOT NULL DEFAULT '',
    status      TEXT NOT NULL DEFAULT 'open',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_owner ON events (owner_id);
CREATE TABLE IF NOT EXISTS event_guests (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id      INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    name          TEXT NOT NULL,
    email         TEXT NOT NULL DEFAULT '',
    phone         TEXT NOT NULL DEFAULT '',
    group_name    TEXT NOT NULL DEFAULT '',
    table_no      INTEGER NOT NULL DEFAULT 0,
    seat_no       INTEGER NOT NULL DEFAULT 0,
    token         TEXT NOT NULL UNIQUE,
    rsvp          TEXT NOT NULL DEFAULT 'waiting',
    checked_in_at TEXT NOT NULL DEFAULT '',
    checked_by    TEXT NOT NULL DEFAULT '',
    reminded_at   TEXT NOT NULL DEFAULT '',
    source        TEXT NOT NULL DEFAULT 'organizer',
    created_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_event_guests_event ON event_guests (event_id);
CREATE TABLE IF NOT EXISTS event_messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id   INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    guest_id   INTEGER,
    author     TEXT NOT NULL,
    body       TEXT NOT NULL,
    hidden     INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_event_messages_event ON event_messages (event_id, id);
"""
# indexes on columns added by MIGRATIONS (made after the columns exist)
INDEXES_V4 = [
    "CREATE INDEX IF NOT EXISTS idx_outbox_next ON outbox(status, next_try)",
    "CREATE INDEX IF NOT EXISTS idx_qr_short ON qr_codes(short)",
    "CREATE INDEX IF NOT EXISTS idx_saved_share ON saved(share_token)",
    "CREATE INDEX IF NOT EXISTS idx_users_tg ON users(telegram_code)",
]

# columns added after version 1.2 - added to old databases by Store.migrate()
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
    # version 1.4
    ("outbox", "attempts", "INTEGER NOT NULL DEFAULT 0"),
    ("outbox", "next_try", "REAL NOT NULL DEFAULT 0"),
    ("outbox", "channel", "TEXT NOT NULL DEFAULT 'email'"),
    ("users", "telegram_chat", "TEXT NOT NULL DEFAULT ''"),
    ("users", "telegram_code", "TEXT NOT NULL DEFAULT ''"),
    ("users", "alert_channel", "TEXT NOT NULL DEFAULT 'email'"),
    ("qr_codes", "short", "TEXT NOT NULL DEFAULT ''"),
    ("qr_codes", "target", "TEXT NOT NULL DEFAULT ''"),
    ("qr_codes", "scans", "INTEGER NOT NULL DEFAULT 0"),
    ("saved", "notes", "TEXT NOT NULL DEFAULT ''"),
    ("saved", "tags", "TEXT NOT NULL DEFAULT ''"),
    ("saved", "share_token", "TEXT NOT NULL DEFAULT ''"),
    ("content_tr", "status", "TEXT NOT NULL DEFAULT 'ok'"),
    ("content_tr", "by_who", "TEXT NOT NULL DEFAULT ''"),
    # version 1.4: 0 = the account was made with Google & co and has no password of its own yet
    ("users", "password_set", "INTEGER NOT NULL DEFAULT 1"),
    # version 1.5: SMS / WhatsApp alerts, e-mail check, new-device notice, goal tracking
    ("users", "phone", "TEXT NOT NULL DEFAULT ''"),
    ("users", "phone_verified", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "phone_code", "TEXT NOT NULL DEFAULT ''"),
    ("users", "phone_code_at", "REAL NOT NULL DEFAULT 0"),
    ("users", "phone_tries", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "sms_alerts", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "whatsapp_alerts", "INTEGER NOT NULL DEFAULT 0"),
    ("users", "email_verified", "INTEGER NOT NULL DEFAULT 1"),
    ("users", "known_devices", "TEXT NOT NULL DEFAULT ''"),
    ("saved", "track_start", "TEXT NOT NULL DEFAULT ''"),
    ("saved", "track_remind", "INTEGER NOT NULL DEFAULT 0"),
    ("saved", "track_mailed", "TEXT NOT NULL DEFAULT ''"),
]

LANGS = {"en": "English", "ru": "Русский", "fr": "Français"}
NOTICE_STYLES = ("info", "warning", "offer")

# ------------------------------------------------------------------ default content (the editor can change all of it)

SITE_TEXTS_HERO_16 = ("Calculators and salary tax, your budget, markets and currencies, QR codes, scanning and events - "
                      "one website, one account, 157 currencies.")
TEXTS = {
    # key: (group, label for the editor, default value)
    "tagline": ("Website", "Line under the logo in the footer",
                "Free finance calculators with clear explanations. Results are estimates for planning - not financial advice."),
    "hero_title": ("Home page", "Big title on the home page", "Plan your money with confidence"),
    "hero_text": ("Home page", "Text under the title", SITE_TEXTS_HERO_16),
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
- Coinbase exchange rates: near-live rates every few minutes, checked against the daily sources (a rate more than 15 % away is not used).
- Frankfurter (European Central Bank): about 30 currencies, used only when the daily sources are down.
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
           "notes": "PAYE bands of the Rwanda Revenue Authority. Base pension: 6 % each for 2025-26. The calculator applies the gazetted schedule by payroll year: 7 % each from 2027, then 8 %, 9 %, 10 % in 2028-30, subject to review."},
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
           "rules": {"relief": 2400, "benefits_free": 5000},
           "valid_from": "2026-02-01",
           "source": "https://www.kra.go.ke/individual/filing-paying/types-of-taxes/paye",
           "notes": "PAYE bands of the Finance Act 2023 (not changed by the Finance Act 2026); personal relief KES 2,400 a month. "
                    "NSSF from 1 February 2026: 6 % + 6 % up to KES 108,000 (at most KES 6,480 each). SHIF 2.75 % and the "
                    "housing levy 1.5 % are deducted before PAYE. The SHIF minimum of KES 300 is not modelled. Version 1.4: benefits in "
                    "kind up to KES 5,000 a month are tax free (Tax Laws (Amendment) Act 2024, from 27 December 2024)."},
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
           "rules": {"deduction": 75000, "rebate_limit": 1200000, "marginal_relief": True, "cess": 4,
                     "surcharge": [[5000000, 10], [10000000, 15], [20000000, 25]]},
           "valid_from": "2026-04-01",
           "source": "https://www.incometax.gov.in",
           "notes": "New tax regime for FY 2025-26 and FY 2026-27 (Budget 2026 kept the slabs): standard deduction INR 75,000, "
                    "no tax up to INR 12 lakh of taxable income (section 87A rebate, with marginal relief), 4 % health and "
                    "education cess. Version 1.4: surcharge 10 % above INR 50 lakh, 15 % above 1 crore and 25 % above 2 crore "
                    "(the new regime has no 37 % rate), with marginal relief."},
    "IN-OLD": {"name": "India - income tax, old regime (salaried, below 60)", "period": "year", "currency": "INR",
               "bands": [[250000, 0], [500000, 5], [1000000, 20], [None, 30]],
               "contributions": [],
               "rules": {"deduction": 50000, "rebate_limit": 500000, "cess": 4, "own_allowed": 1,
                         "surcharge": [[5000000, 10], [10000000, 15], [20000000, 25], [50000000, 37]]},
               "valid_from": "2026-04-01",
               "source": "https://incometaxindia.gov.in/Documents/Left%20Menu/TAX%20RATES_Indvl.htm",
               "notes": "Old regime for individuals below 60: nil up to INR 2.5 lakh, 5 %, 20 % and 30 %; standard deduction "
                        "INR 50,000; section 87A rebate up to INR 12,500 when the taxable income is INR 5 lakh or less; "
                        "surcharge 10 / 15 / 25 / 37 % above 50 lakh / 1 / 2 / 5 crore with marginal relief; 4 % cess. "
                        "The person types their own deductions (80C, 80D, HRA ...)."},
    "TZ": {"name": "Tanzania - PAYE, residents", "period": "month", "currency": "TZS",
           "bands": [[270000, 0], [520000, 8], [760000, 20], [1000000, 25], [None, 30]],
           "contributions": [["NSSF pension", 10, 10, None, True], ["SDL (employer, 10+ staff)", 0, 3.5, None, False],
                             ["WCF (employer)", 0, 0.5, None, False]],
           "rules": {},
           "valid_from": "2025-07-01",
           "source": "https://taxsummaries.pwc.com/tanzania/individual/taxes-on-personal-income",
           "notes": "Monthly bands: nil up to TZS 270,000, then 8 %, 20 %, 25 % and 30 % above TZS 1,000,000 "
                    "(TZS 128,000 + 30 %). NSSF: the employer pays 20 % and may take up to half (10 %) from the employee; "
                    "the employee part is the only amount taken off before PAYE. SDL 3.5 % (employers with 10 or more "
                    "employees) and WCF 0.5 % are paid by the employer."},
    "NG": {"name": "Nigeria - personal income tax (Nigeria Tax Act 2025)", "period": "year", "currency": "NGN",
           "bands": [[800000, 0], [3000000, 15], [12000000, 18], [25000000, 21], [50000000, 23], [None, 25]],
           "contributions": [["Pension (PRA 2014)", 8, 10, None, True]],
           "rules": {"rent_relief_pct": 20, "rent_relief_cap": 500000},
           "valid_from": "2026-01-01",
           "source": "https://taxsummaries.pwc.com/nigeria/individual/taxes-on-personal-income",
           "notes": "From 1 January 2026: the first NGN 800,000 a year is not taxed, then 15 %, 18 %, 21 %, 23 % and 25 % "
                    "above NGN 50 million. Pension 8 % (employee) and 10 % (employer) is deductible. Rent relief: 20 % "
                    "of the yearly rent, at most NGN 500,000. NHF (2.5 %, voluntary for private-sector staff) is not "
                    "included - add it as a contribution if you pay it."},
}
# rules added in version 1.4 to tables that already exist in an older database (never overwrites a value an editor set)
V4_RULES = {"KE": {"benefits_free": 5000}, "IN": {"surcharge": [[5000000, 10], [10000000, 15], [20000000, 25]]}}
TAX_RULES = {  # rule: (label for the editor, meaning)
    "relief": ("Personal relief (a period)", "taken off the tax, e.g. Kenya KES 2,400 a month"),
    "deduction": ("Standard deduction (a period)", "taken off the income before tax, e.g. India INR 75,000 a year"),
    "rebate_limit": ("No tax up to (taxable income)", "e.g. India INR 1,200,000 (section 87A)"),
    "cess": ("Cess on the tax, %", "added to the tax, e.g. India 4 %"),
    "benefits_free": ("Tax-free benefits in kind (a period)", "e.g. Kenya KES 5,000 a month"),
    "rent_relief_pct": ("Rent relief, % of the rent", "e.g. Nigeria 20 %"),
    "rent_relief_cap": ("Rent relief, at most (a period)", "e.g. Nigeria NGN 500,000 a year"),
    "own_allowed": ("Own deductions allowed (1 = yes)", "e.g. India old regime: 80C, 80D, HRA ..."),
    "deduction_cap": ("Own deductions, at most (a period)", "empty = no limit"),
    "surcharge": ("Surcharge (limit rate, ...)", "e.g. India: 5000000 10, 10000000 15, 20000000 25"),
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
    # version 1.4
    "qr_dynamic": ("QR codes", "Dynamic QR codes (short address, change the target later, scan counts)", "bool", "1", ""),
    "limit_api_key": ("Limits", "API calls a minute with a developer key", "int:10:100000", "600", ""),
    "max_api_keys": ("Accounts", "Most developer API keys per account", "int:0:20", "3", "0 = developers cannot make keys."),
    "mail_retries": ("E-mail", "Times a failed e-mail is tried again", "int:0:10", "5", "Waits 1, 5, 15, 60, 240 ... minutes between tries."),
    "telegram_alerts": ("E-mail", "Rate alerts can also go to Telegram", "bool", "1", "Needs the TELEGRAM_BOT_TOKEN secret."),
    "weekly_report": ("E-mail", "Weekly report e-mail to the administrators", "bool", "1", "Visitors, calculations, new accounts and e-mails of the week."),
    "live_rates": ("Exchange rates", "Use the near-live free source (Coinbase) for rates", "bool", "1",
                   "Rates every few minutes without a paid key; checked against the daily sources."),
    "review_translations": ("Languages", "Translations by editors wait for an administrator", "bool", "1",
                            "Until approved, visitors see the English text."),
    "share_links": ("Accounts", "Visitors can share a read-only link to a saved calculation", "bool", "1", ""),
    "embed_widgets": ("Brand", "Other websites can embed the calculators", "bool", "1", "Shows the embed code under every calculator."),
    # version 1.5
    "sms_alerts": ("Alerts", "Rate alerts can go by SMS", "bool", "1", "Needs the keys of Africa's Talking or Twilio."),
    "whatsapp_alerts": ("Alerts", "Rate alerts can go by WhatsApp", "bool", "1", "Needs the Twilio keys and TWILIO_WHATSAPP_FROM."),
    "sms_month_limit": ("Alerts", "Most SMS and WhatsApp messages a month", "int:0:100000", "300",
                        "SMS cost money: above this number they are kept, not sent. 0 = none."),
    "goal_tracking": ("Accounts", "Visitors can track a saved plan with their real deposits", "bool", "1", ""),
    "goal_reminders": ("Accounts", "Monthly e-mail with the progress of a tracked plan", "bool", "1", "Sent on the 1st of each month to people who asked for it."),
    "passkeys": ("Accounts", "Visitors can sign in with a passkey (fingerprint, face or screen lock)", "bool", "1", ""),
    # version 1.6: the super app sections (each can be switched off)
    "tools_on": ("Services", "Everyday tools: bill split, GPA, BMI, age, break-even, subnet, home price, amount in words, math", "bool", "1", ""),
    "money_on": ("Services", "Money tracker: expenses by category against the 50/30/20 rule", "bool", "1", ""),
    "markets_on": ("Services", "Markets: prices, watch lists, learning models and money news", "bool", "1",
                   "Share prices need the secret ALPHAVANTAGE_KEY (free key, 25 requests a day); crypto pairs need nothing."),
    "market_symbols": ("Services", "Markets: symbols shown to new visitors", "text", "BTC-USD, ETH-USD, AAPL, MSFT", "Comma between symbols."),
    "market_feeds": ("Services", "Markets: news feeds (one per line: name | https://...)", "lines",
                     "Federal Reserve | https://www.federalreserve.gov/feeds/press_all.xml\nEuropean Central Bank | https://www.ecb.europa.eu/rss/press.xml",
                     "RSS or Atom feeds of official sources. Only the headline, the short summary and the link are shown."),
    "scan_on": ("Services", "Scanner: documents, receipts and the QR reader (works in the browser)", "bool", "1", ""),
    "events_on": ("Services", "Events with QR tickets", "bool", "1", "Needs an account to make an event."),
    "vision_on": ("Services", "Computer vision lab in the browser (OpenCV.js)", "bool", "1", ""),
    "email_verify": ("Accounts", "New accounts confirm their e-mail address", "bool", "1",
                     "A link is e-mailed after sign-up. Alerts and reminders go out only to confirmed addresses."),
    "signin_notice": ("Accounts", "E-mail people when their account is used on a new device", "bool", "1", ""),
    "offline_taxes": ("Exchange rates", "Tax calculators work without internet", "bool", "1",
                      "The tax tables are kept on the device of the visitor."),
}
DEFAULT_RETURN_SETS = [
    # (code, name, source, notes, column of tools data) - filled from return_data.py
    ("sp500", "S&P 500 shares (USA, 1928-2025)",
     "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html",
     "Total return in US dollars including dividends, from Aswath Damodaran (NYU Stern), January 2026.", 1),
    ("tbond", "US 10-year Treasury bonds (1928-2025)",
     "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html",
     "Total return of a 10-year US government bond, from Aswath Damodaran (NYU Stern).", 3),
    ("mix6040", "60 % shares / 40 % bonds (1928-2025)",
     "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/histretSP.html",
     "Worked out by CalcWise: 0.6 x S&P 500 + 0.4 x 10-year bonds, put back to 60/40 every year.", 0),
]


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
        self.seed_return_sets()

    def migrate(self):
        """Add the columns of version 1.3 to a database made by version 1.2 (nothing is lost)."""
        with self.connect() as c:
            have = {}
            for table, column, ddl in MIGRATIONS:
                if table not in have:
                    have[table] = set(c.columns(table))
                if column not in have[table]:
                    if self.db.is_postgres:          # version 1.5: REAL is a 4-byte float in PostgreSQL - too rough for times
                        ddl = re.sub(r"\bREAL\b", "DOUBLE PRECISION", re.sub(r"\bINTEGER\b", "BIGINT", ddl))
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")  # nosec B608 - fixed names from MIGRATIONS
                    have[table].add(column)
            for sql in INDEXES_V4:
                c.execute(sql)
            if self.db.is_postgres:                  # version 1.5: repair the columns that versions 1.3-1.4 added as REAL
                for r in c.execute("SELECT table_name, column_name FROM information_schema.columns "
                                   "WHERE table_schema = current_schema() AND data_type = 'real'").fetchall():
                    c.execute(f'ALTER TABLE "{r["table_name"]}" ALTER COLUMN "{r["column_name"]}" TYPE DOUBLE PRECISION')  # nosec B608 - names from the catalog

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
        with self.connect() as c:                    # version 1.6: the home text names the whole site, if nobody changed it
            c.execute("UPDATE site_texts SET value = ?, updated_at = ? WHERE key = 'hero_text' AND value = ?",
                      (SITE_TEXTS_HERO_16, now(), "Loans, savings, retirement and taxes - live results, charts and full schedules in 157 currencies."))
        with self.connect() as c:                    # version 1.4: new rules for tables of an older database
            if not c.execute("SELECT value FROM settings WHERE key = 'upgrade.v4_rules'").fetchone():
                for code, add in V4_RULES.items():
                    r = c.execute("SELECT rules FROM tax_tables WHERE country = ?", (code,)).fetchone()
                    if r:
                        rules = json.loads(r["rules"] or "{}")
                        rules.update({k: v for k, v in add.items() if k not in rules})
                        c.execute("UPDATE tax_tables SET rules = ? WHERE country = ?", (json.dumps(rules), code))
                c.execute("INSERT INTO settings (key, value) VALUES ('upgrade.v4_rules', '1')")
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
                r = c.execute("SELECT value, status FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                              key).fetchone()
            hide = r is not None and r["status"] == "review" and self._hide_review()     # version 1.4: not checked yet
            self._cache[key] = r["value"] if r and not hide else None
        return self._cache[key] or value

    def translations(self, kind, ref):
        with self.connect() as c:
            rows = c.execute("SELECT field, lang, value FROM content_tr WHERE kind = ? AND ref = ?", (kind, str(ref))).fetchall()
        out = {}
        for r in rows:
            out.setdefault(r["lang"], {})[r["field"]] = r["value"]
        return out

    def save_translation(self, kind, ref, lang, fields, who, review=False):
        """review=True (version 1.4): an editor wrote it - it waits for an administrator before visitors see it."""
        if lang not in LANGS or lang == "en":
            raise StoreError("Please choose Russian or French.")
        status = "review" if review and self._hide_review() else "ok"
        with self.connect() as c:
            for field, value in fields.items():
                value = clean(value, field, 20000, required=False)
                old = c.execute("SELECT value, status FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                                (kind, str(ref), field, lang)).fetchone()
                if old and old["value"] == value and (old["status"] == "ok" or status == "review"):
                    continue                                    # unchanged - keep it as it is
                c.execute("DELETE FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                          (kind, str(ref), field, lang))
                if value:
                    c.execute("INSERT INTO content_tr (kind, ref, field, lang, value, status, by_who) VALUES (?, ?, ?, ?, ?, ?, ?)",
                              (kind, str(ref), field, lang, value, status, who[:120]))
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
                c.execute("UPDATE content_tr SET status = 'review', by_who = 'English changed' WHERE kind = 'text' AND ref = ?",
                          (key,))                                                        # version 1.4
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
                for field, value in (("title", title), ("body", body)):              # version 1.4: translations to check
                    if value != old[field]:
                        c.execute("UPDATE content_tr SET status = 'review', by_who = 'English changed' WHERE kind = 'page' "
                                  "AND ref = ? AND field = ?", (slug, field))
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
                for field, value in (("question", q), ("answer", a), ("topic", topic)):
                    if value != old[field]:
                        c.execute("UPDATE content_tr SET status = 'review', by_who = 'English changed' WHERE kind = 'faq' "
                                  "AND ref = ? AND field = ?", (str(fid), field))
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
                old = c.execute("SELECT title, body FROM notices WHERE id = ?", (nid,)).fetchone()
                c.execute("UPDATE notices SET title = ?, body = ?, style = ?, starts = ?, ends = ?, visible = ?, updated_at = ? "
                          "WHERE id = ?", (title, body, style, starts, ends, vis, now(), nid))
                for field, value in (("title", title), ("body", body)):
                    if old and value != old[field]:
                        c.execute("UPDATE content_tr SET status = 'review', by_who = 'English changed' WHERE kind = 'notice' "
                                  "AND ref = ? AND field = ?", (str(nid), field))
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
                if k == "surcharge":
                    steps = parse_surcharge(f.get("rule_surcharge", ""))
                    if steps:
                        rules[k] = steps
                    continue
                v = str(f.get(f"rule_{k}", "")).replace(",", "").replace(" ", "").strip()
                if not v:
                    continue
                try:
                    v = float(v)
                except ValueError:
                    raise StoreError(f"{TAX_RULES[k][0]}: numbers only.")
                if v < 0 or (k in ("cess", "rent_relief_pct") and v > 50):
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

    # ------------------------------------------------------------------ site settings (version 1.3)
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
            hide = self._hide_review()
            with self.connect() as c:
                self._cache[key] = {r["ref"]: r["value"] for r in c.execute(
                    "SELECT ref, value, status FROM content_tr WHERE kind = 'ui' AND lang = ?", (lang,))
                    if not (hide and r["status"] == "review")}
        return self._cache[key]

    def save_ui_override(self, english, lang, value, who, review=False):
        english = " ".join((english or "").split())
        if not english or lang not in LANGS or lang == "en":
            raise StoreError("Please choose Russian or French.")
        value = " ".join((value or "").split())
        if value and sorted(re.findall(r"\{\w+\}", english)) != sorted(re.findall(r"\{\w+\}", value)):
            raise StoreError("Keep the same {0} gaps as the English text.")
        status = "review" if review and self._hide_review() else "ok"
        with self.connect() as c:
            c.execute("DELETE FROM content_tr WHERE kind = 'ui' AND ref = ? AND lang = ?", (english, lang))
            if value:
                c.execute("INSERT INTO content_tr (kind, ref, field, lang, value, status, by_who) VALUES ('ui', ?, 'text', ?, ?, ?, ?)",
                          (english, lang, value, status, who[:120]))
        self._cache.pop("ui:" + lang, None)
        self.audit(who, "Interface translation changed", f"{lang}: {english[:60]}", value[:80])

    # ------------------------------------------------------------------ e-mail outbox (version 1.3)
    def queue_mail(self, to, subject, body, kind="", channel="email"):
        with self.connect() as c:
            return c.execute("INSERT INTO outbox (to_addr, subject, body, kind, created_at, channel) VALUES (?, ?, ?, ?, ?, ?)",
                             (to[:200], subject[:200], body[:8000], kind, now(), channel)).lastrowid

    def outbox(self, limit=200):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id DESC LIMIT ?", (limit,))]

    def mail_done(self, mid, status, error=""):
        with self.connect() as c:
            c.execute("UPDATE outbox SET status = ?, error = ?, sent_at = ? WHERE id = ?", (status, error[:300], now(), mid))

    # ------------------------------------------------------------------ password-reset links (version 1.3)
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

    # ------------------------------------------------------------------ unique visitors (version 1.3)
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

    # ------------------------------------------------------------------ saved QR codes (version 1.3)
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

    # ================================================================== version 1.4
    # ------------------------------------------------------------------ historical returns (investment calculator)
    def seed_return_sets(self):
        import return_data
        with self.connect() as c:
            have = {r[0] for r in c.execute("SELECT code FROM return_sets")}
            for code, name, source, notes, col in DEFAULT_RETURN_SETS:
                if code not in have:
                    c.execute("INSERT INTO return_sets (code, name, source, notes, returns, visible, updated_at) "
                              "VALUES (?, ?, ?, ?, ?, 1, ?)",
                              (code, name, source, notes, json.dumps(return_data.column(col)), now()))

    def return_sets(self, visible_only=False):
        key = "rsets"
        if key not in self._cache:
            with self.connect() as c:
                rows = [dict(r) for r in c.execute("SELECT * FROM return_sets ORDER BY code = 'sp500' DESC, name")]
            for r in rows:
                r["returns"] = {int(y): float(v) for y, v in json.loads(r["returns"]).items()}
            self._cache[key] = rows
        rows = self._cache[key]
        return [r for r in rows if r["visible"]] if visible_only else rows

    def return_set(self, code):
        for r in self.return_sets(True):
            if r["code"] == code:
                return r
        return None

    def save_return_set(self, code, f, who, new=False):
        code = (code or f.get("code") or "").strip().lower()
        if not re.fullmatch(r"[a-z0-9-]{2,20}", code):
            raise StoreError("The code may use only a-z, 0-9 and '-' (2-20 characters).")
        name = clean(f.get("name"), "Name", 80)
        source = clean(f.get("source"), "Source", 300, required=False)
        if source and not source.startswith("https://"):
            raise StoreError("The source must be an https:// address.")
        notes = clean(f.get("notes"), "Notes", 1000, required=False)
        returns = parse_returns(f.get("returns", ""))
        visible = 1 if f.get("visible") in ("1", "on", True, 1) else 0
        with self.connect() as c:
            exists = c.execute("SELECT code FROM return_sets WHERE code = ?", (code,)).fetchone()
            if new and exists:
                raise StoreError("A data set with this code already exists.")
            if exists:
                c.execute("UPDATE return_sets SET name = ?, source = ?, notes = ?, returns = ?, visible = ?, updated_at = ? "
                          "WHERE code = ?", (name, source, notes, json.dumps(returns), visible, now(), code))
            else:
                c.execute("INSERT INTO return_sets (code, name, source, notes, returns, visible, updated_at) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?)", (code, name, source, notes, json.dumps(returns), visible, now()))
        self._cache.pop("rsets", None)
        self.audit(who, "Return data set saved", code, f"{len(returns)} years")
        return code

    def delete_return_set(self, code, who):
        if code == "sp500":
            raise StoreError("The S&P 500 data set is used by default and cannot be deleted (you can hide it).")
        with self.connect() as c:
            c.execute("DELETE FROM return_sets WHERE code = ?", (code,))
        self._cache.pop("rsets", None)
        self.audit(who, "Return data set deleted", code)

    # ------------------------------------------------------------------ developer API keys
    def create_api_key(self, user_id, name):
        import hashlib, secrets as _s
        name = " ".join((name or "").split())[:40] or "My app"
        limit = self.site_int("max_api_keys")
        with self.connect() as c:
            n = c.execute("SELECT COUNT(*) FROM api_keys WHERE user_id = ? AND revoked = 0", (user_id,)).fetchone()[0]
            if n >= limit:
                raise StoreError("You already have the most API keys allowed. Revoke an old key first.")
            raw = "cw_" + _s.token_urlsafe(30)
            c.execute("INSERT INTO api_keys (user_id, name, prefix, key_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                      (user_id, name, raw[:10], hashlib.sha256(raw.encode()).hexdigest(), now()))
        return raw                                                    # shown once, only a hash is kept

    def api_keys(self, user_id):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT id, name, prefix, created_at, last_used, calls, revoked FROM api_keys "
                                               "WHERE user_id = ? ORDER BY id DESC", (user_id,))]

    def revoke_api_key(self, user_id, kid):
        with self.connect() as c:
            return c.execute("UPDATE api_keys SET revoked = 1 WHERE id = ? AND user_id = ?", (kid, user_id)).rowcount

    def check_api_key(self, raw):
        """The key row of a valid key (and one more call counted), or None."""
        import hashlib
        if not raw or not raw.startswith("cw_") or len(raw) > 80:
            return None
        h = hashlib.sha256(raw.encode()).hexdigest()
        with self.connect() as c:
            r = c.execute("SELECT k.*, u.disabled FROM api_keys k JOIN users u ON u.id = k.user_id WHERE k.key_hash = ?",
                          (h,)).fetchone()
            if not r or r["revoked"] or r["disabled"]:
                return None
            c.execute("UPDATE api_keys SET calls = calls + 1, last_used = ? WHERE id = ?", (now(), r["id"]))
        return dict(r)

    # ------------------------------------------------------------------ outbox with retries (e-mail and Telegram)
    def claim_due(self, limit=20):
        """Messages that are due, marked 'sending' so that a second server process never sends them twice."""
        t = time.time()
        with self.connect() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM outbox WHERE status IN ('queued', 'retry') AND next_try <= ? "
                                               "ORDER BY id LIMIT ?", (t, limit))]
            mine = []
            for r in rows:
                if c.execute("UPDATE outbox SET status = 'sending', next_try = ? WHERE id = ? AND status IN ('queued', 'retry')",
                             (t + 300, r["id"])).rowcount:
                    mine.append(r)
        return mine

    def mail_retry(self, mid, error, attempts, delay):
        with self.connect() as c:
            c.execute("UPDATE outbox SET status = 'retry', error = ?, attempts = ?, next_try = ? WHERE id = ?",
                      (error[:300], attempts, time.time() + delay, mid))

    def mail_attempted(self, mid, status, error, attempts):
        with self.connect() as c:
            c.execute("UPDATE outbox SET status = ?, error = ?, attempts = ?, sent_at = ? WHERE id = ?",
                      (status, error[:300], attempts, now(), mid))

    def release_stuck(self):
        """'sending' for more than 5 minutes = the process stopped while sending: try again."""
        with self.connect() as c:
            c.execute("UPDATE outbox SET status = 'retry' WHERE status = 'sending' AND next_try < ?", (time.time(),))

    def retry_now(self, mid, who):
        with self.connect() as c:
            n = c.execute("UPDATE outbox SET status = 'queued', next_try = 0, error = '' WHERE id = ? "
                          "AND status IN ('failed', 'retry')", (mid,)).rowcount
        if n:
            self.audit(who, "E-mail sent again", str(mid))
        return n

    def outbox_stats(self):
        with self.connect() as c:
            return {r["status"]: r["n"] for r in c.execute("SELECT status, COUNT(*) AS n FROM outbox GROUP BY status")}

    # ------------------------------------------------------------------ Telegram
    def telegram_code(self, uid):
        import secrets as _s
        code = "CW" + "".join(_s.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        with self.connect() as c:
            c.execute("UPDATE users SET telegram_code = ? WHERE id = ?", (code, uid))
        return code

    def link_telegram(self, code, chat_id):
        code = (code or "").strip().upper()
        if not re.fullmatch(r"CW[A-Z0-9]{8}", code):
            return None
        with self.connect() as c:
            r = c.execute("SELECT id, name, lang FROM users WHERE telegram_code = ?", (code,)).fetchone()
            if not r:
                return None
            c.execute("UPDATE users SET telegram_chat = ?, telegram_code = '', alert_channel = "
                      "CASE WHEN alert_channel = 'email' THEN 'both' ELSE alert_channel END WHERE id = ?", (str(chat_id)[:40], r["id"]))
        return dict(r)

    def unlink_telegram(self, uid):
        with self.connect() as c:
            c.execute("UPDATE users SET telegram_chat = '', telegram_code = '', alert_channel = 'email' WHERE id = ?", (uid,))

    def set_alert_channel(self, uid, channel):
        if channel not in ("email", "telegram", "both"):
            raise StoreError("Please choose where the alerts go.")
        with self.connect() as c:
            c.execute("UPDATE users SET alert_channel = ? WHERE id = ?", (channel, uid))

    # ------------------------------------------------------------------ dynamic QR codes
    def qr_get(self, owner, qid):
        with self.connect() as c:
            r = c.execute("SELECT * FROM qr_codes WHERE id = ? AND owner = ?", (qid, owner)).fetchone()
        if not r:
            return None
        r = dict(r)
        r["data"], r["style"] = json.loads(r["data"]), json.loads(r["style"])
        return r

    def qr_make_dynamic(self, owner, qid, target):
        import secrets as _s
        target = check_target(target)
        with self.connect() as c:
            r = c.execute("SELECT short FROM qr_codes WHERE id = ? AND owner = ?", (qid, owner)).fetchone()
            if not r:
                raise StoreError("QR code not found.")
            short = r["short"]
            while not short:
                cand = "".join(_s.choice("abcdefghijkmnpqrstuvwxyz23456789") for _ in range(7))
                if not c.execute("SELECT 1 FROM qr_codes WHERE short = ?", (cand,)).fetchone():
                    short = cand
            c.execute("UPDATE qr_codes SET short = ?, target = ? WHERE id = ? AND owner = ?", (short, target, qid, owner))
        return short

    def qr_by_short(self, short):
        if not re.fullmatch(r"[a-z0-9]{7}", short or ""):
            return None
        with self.connect() as c:
            r = c.execute("SELECT id, target FROM qr_codes WHERE short = ?", (short,)).fetchone()
        return dict(r) if r and r["target"] else None

    def qr_scan(self, qid):
        day = date.today().isoformat()
        with self.connect() as c:
            c.execute("UPDATE qr_codes SET scans = scans + 1 WHERE id = ?", (qid,))
            c.execute("INSERT INTO qr_scans (qr_id, day, n) VALUES (?, ?, 1) "
                      "ON CONFLICT (qr_id, day) DO UPDATE SET n = qr_scans.n + 1", (qid, day))

    def qr_scan_days(self, qid, days=30):
        since = (date.today() - timedelta(days=days - 1)).isoformat()
        with self.connect() as c:
            return {r["day"]: r["n"] for r in c.execute("SELECT day, n FROM qr_scans WHERE qr_id = ? AND day >= ? ORDER BY day",
                                                         (qid, since))}

    # ------------------------------------------------------------------ notes, tags and share links of saved calculations
    def saved_note(self, owner, sid, notes, tags):
        notes = clean(notes, "Notes", 2000, required=False)
        tags = ", ".join(dict.fromkeys(t.strip().lower()[:24] for t in (tags or "").split(",") if t.strip()))[:200]
        with self.connect() as c:
            return c.execute("UPDATE saved SET notes = ?, tags = ?, updated_at = ? WHERE id = ? AND owner = ?",
                             (notes, tags, now(), sid, owner)).rowcount

    def saved_share(self, owner, sid, on=True):
        import secrets as _s
        token = _s.token_urlsafe(12) if on else ""
        with self.connect() as c:
            n = c.execute("UPDATE saved SET share_token = ? WHERE id = ? AND owner = ?", (token, sid, owner)).rowcount
        return token if n else None

    def saved_by_token(self, token):
        if not token or not re.fullmatch(r"[A-Za-z0-9_-]{10,40}", token):
            return None
        with self.connect() as c:
            r = c.execute("SELECT * FROM saved WHERE share_token = ?", (token,)).fetchone()
        return dict(r) if r else None

    # ------------------------------------------------------------------ translation review
    def mark_review(self, kind, ref, who=""):
        """The English text changed: its translations must be checked again."""
        with self.connect() as c:
            c.execute("UPDATE content_tr SET status = 'review', by_who = ? WHERE kind = ? AND ref = ?",
                      (f"English changed by {who}"[:120] if who else "English changed", kind, str(ref)))
        self._cache.clear()

    def review_list(self):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM content_tr WHERE status = 'review' ORDER BY kind, ref, lang")]

    def review_count(self):
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM content_tr WHERE status = 'review'").fetchone()[0]

    def review_decide(self, kind, ref, field, lang, approve, who):
        with self.connect() as c:
            if approve:
                n = c.execute("UPDATE content_tr SET status = 'ok', by_who = ? WHERE kind = ? AND ref = ? AND field = ? AND lang = ?",
                              (f"approved by {who}"[:120], kind, ref, field, lang)).rowcount
            else:
                n = c.execute("DELETE FROM content_tr WHERE kind = ? AND ref = ? AND field = ? AND lang = ? AND status = 'review'",
                              (kind, ref, field, lang)).rowcount
        self._cache.clear()
        if n:
            self.audit(who, "Translation approved" if approve else "Translation rejected", f"{kind} {ref} ({lang})", field)
        return n

    def _hide_review(self):
        return bool(self.site("review_translations"))

    # ------------------------------------------------------------------ the week in numbers (weekly report)
    def week_report(self):
        since = (date.today() - timedelta(days=6)).isoformat()
        since_t = since + " 00:00:00"
        with self.connect() as c:
            out = {
                "visitors": c.execute("SELECT COUNT(*) FROM visitors WHERE day >= ?", (since,)).fetchone()[0],
                "calculations": c.execute("SELECT COALESCE(SUM(n), 0) FROM usage WHERE day >= ?", (since,)).fetchone()[0],
                "new_users": c.execute("SELECT COUNT(*) FROM users WHERE created_at >= ?", (since_t,)).fetchone()[0],
                "saved": c.execute("SELECT COUNT(*) FROM saved WHERE created_at >= ?", (since_t,)).fetchone()[0],
                "messages": c.execute("SELECT COUNT(*) FROM messages WHERE created_at >= ?", (since_t,)).fetchone()[0],
                "emails_failed": c.execute("SELECT COUNT(*) FROM outbox WHERE status = 'failed' AND created_at >= ?", (since_t,)).fetchone()[0],
                "errors": c.execute("SELECT COUNT(*) FROM error_log WHERE at >= ?", (since_t,)).fetchone()[0],
                "qr_scans": c.execute("SELECT COALESCE(SUM(n), 0) FROM qr_scans WHERE day >= ?", (since,)).fetchone()[0],
            }
        out["top"] = list(self.usage(7)["by_kind"].items())[:5]
        out["since"] = since
        return out

    # ------------------------------------------------------------------ version 1.5: phone, SMS and WhatsApp
    def set_phone(self, uid, number):
        with self.connect() as c:
            c.execute("UPDATE users SET phone = ?, phone_verified = 0, phone_code = '', phone_tries = 0, sms_alerts = 0, "
                      "whatsapp_alerts = 0 WHERE id = ?", (number, uid))

    def new_phone_code(self, uid):
        """A 6-digit code for the phone; only its SHA-256 is kept, it is valid 10 minutes."""
        import secrets as _s
        if not self.rate_ok(f"phonecode:{uid}", 3, 3600):
            raise StoreError("Too many codes were sent. Please wait an hour.")
        code = f"{_s.randbelow(1000000):06d}"
        with self.connect() as c:
            c.execute("UPDATE users SET phone_code = ?, phone_code_at = ?, phone_tries = 0 WHERE id = ?",
                      (hashlib.sha256(code.encode()).hexdigest(), time.time(), uid))
        return code

    def verify_phone(self, uid, code):
        with self.connect() as c:
            u = c.execute("SELECT phone_code, phone_code_at, phone_tries FROM users WHERE id = ?", (uid,)).fetchone()
        if not u or not u["phone_code"] or time.time() - u["phone_code_at"] > 600:
            raise StoreError("The code is too old. Ask for a new one.")
        if u["phone_tries"] >= 5:
            raise StoreError("Too many wrong codes. Ask for a new one.")
        if not hmac.compare_digest(u["phone_code"], hashlib.sha256((code or "").strip().encode()).hexdigest()):
            with self.connect() as c:                  # its own transaction: the error below must not undo the count
                c.execute("UPDATE users SET phone_tries = phone_tries + 1 WHERE id = ?", (uid,))
            raise StoreError("The code is not right.")
        with self.connect() as c:
            c.execute("UPDATE users SET phone_verified = 1, phone_code = '', sms_alerts = 1 WHERE id = ?", (uid,))

    def set_phone_alerts(self, uid, sms_on, wa_on):
        with self.connect() as c:
            c.execute("UPDATE users SET sms_alerts = ?, whatsapp_alerts = ? WHERE id = ? AND phone_verified = 1",
                      (int(bool(sms_on)), int(bool(wa_on)), uid))

    def remove_phone(self, uid):
        with self.connect() as c:
            c.execute("UPDATE users SET phone = '', phone_verified = 0, phone_code = '', sms_alerts = 0, whatsapp_alerts = 0 "
                      "WHERE id = ?", (uid,))

    def sms_sent_this_month(self):
        start = datetime.now().strftime("%Y-%m-01")
        with self.connect() as c:
            return c.execute("SELECT COUNT(*) FROM outbox WHERE channel IN ('sms', 'whatsapp') AND status = 'sent' "
                             "AND sent_at >= ?", (start,)).fetchone()[0]

    # ------------------------------------------------------------------ version 1.5: goal tracking
    def track_get(self, owner, sid):
        with self.connect() as c:
            r = c.execute("SELECT * FROM saved WHERE id = ? AND owner = ?", (sid, owner)).fetchone()
            if not r:
                return None
            item = dict(r)
            item["entries"] = [dict(e) for e in c.execute("SELECT * FROM plan_entries WHERE saved_id = ? ORDER BY month", (sid,))]
        return item

    def track_start(self, owner, sid, month):
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month or ""):
            raise StoreError("Please choose the month when the plan started.")
        with self.connect() as c:
            if not c.execute("UPDATE saved SET track_start = ? WHERE id = ? AND owner = ?", (month, sid, owner)).rowcount:
                raise StoreError("This calculation was not found.")

    def track_stop(self, owner, sid):
        with self.connect() as c:
            if c.execute("UPDATE saved SET track_start = '', track_remind = 0 WHERE id = ? AND owner = ?", (sid, owner)).rowcount:
                c.execute("DELETE FROM plan_entries WHERE saved_id = ?", (sid,))

    def track_remind(self, owner, sid, on):
        with self.connect() as c:
            c.execute("UPDATE saved SET track_remind = ? WHERE id = ? AND owner = ?", (int(bool(on)), sid, owner))

    def track_entry(self, owner, sid, month, deposit, balance=None, note=""):
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month or ""):
            raise StoreError("Please choose the month.")
        try:
            dep = float(str(deposit).replace(",", "").replace(" ", "") or 0)
            bal = None if balance in (None, "") else float(str(balance).replace(",", "").replace(" ", ""))
        except ValueError:
            raise StoreError("Please write the amounts as numbers.")
        if not -1e13 < dep < 1e13 or (bal is not None and not 0 <= bal < 1e14):
            raise StoreError("Please write the amounts as numbers.")
        with self.connect() as c:
            r = c.execute("SELECT track_start FROM saved WHERE id = ? AND owner = ?", (sid, owner)).fetchone()
            if not r or not r["track_start"]:
                raise StoreError("Start tracking this plan first.")
            if month < r["track_start"] or month > datetime.now().strftime("%Y-%m"):
                raise StoreError("The month must be between the start of the plan and this month.")
            c.execute("DELETE FROM plan_entries WHERE saved_id = ? AND month = ?", (sid, month))
            c.execute("INSERT INTO plan_entries (saved_id, month, deposit, balance, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                      (sid, month, dep, bal, clean(note, "Note", 200, required=False), now()))

    def track_entry_delete(self, owner, sid, eid):
        with self.connect() as c:
            if c.execute("SELECT 1 FROM saved WHERE id = ? AND owner = ?", (sid, owner)).fetchone():
                c.execute("DELETE FROM plan_entries WHERE id = ? AND saved_id = ?", (eid, sid))

    def tracked_for_reminders(self, month):
        """Tracked plans of accounts with reminders on that did not get the e-mail of this month yet."""
        with self.connect() as c:
            return [dict(r) for r in c.execute(
                "SELECT s.*, u.id AS uid, u.email, u.name AS uname, u.lang FROM saved s JOIN users u ON s.owner = 'u:' || u.id "
                "WHERE s.track_start <> '' AND s.track_remind = 1 AND s.track_mailed <> ? AND u.disabled = 0 "
                "AND u.email_verified = 1", (month,))]

    def track_mailed(self, sid, month):
        with self.connect() as c:
            c.execute("UPDATE saved SET track_mailed = ? WHERE id = ?", (month, sid))

    # ------------------------------------------------------------------ version 1.5: passkeys
    def passkeys(self, uid):
        with self.connect() as c:
            return [dict(r) for r in c.execute("SELECT id, name, created_at, last_used FROM user_passkeys WHERE user_id = ? "
                                               "ORDER BY id", (uid,))]

    def passkey_ids(self, uid):
        with self.connect() as c:
            return [r["cred_id"] for r in c.execute("SELECT cred_id FROM user_passkeys WHERE user_id = ?", (uid,))]

    def passkey_add(self, uid, cred, name):
        with self.connect() as c:
            if c.execute("SELECT COUNT(*) FROM user_passkeys WHERE user_id = ?", (uid,)).fetchone()[0] >= 10:
                raise StoreError("You can keep at most 10 passkeys.")
            if c.execute("SELECT 1 FROM user_passkeys WHERE cred_id = ?", (cred["cred_id"],)).fetchone():
                raise StoreError("This passkey is already saved.")
            c.execute("INSERT INTO user_passkeys (user_id, cred_id, public_key, alg, sign_count, name, created_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (uid, cred["cred_id"], cred["public_key"], cred["alg"], cred["sign_count"],
                                                       clean(name or "Passkey", "Name", 60), now()))

    def passkey_by_cred(self, cred_id):
        with self.connect() as c:
            r = c.execute("SELECT * FROM user_passkeys WHERE cred_id = ?", (cred_id,)).fetchone()
        return dict(r) if r else None

    def passkey_used(self, pid, sign_count):
        with self.connect() as c:
            c.execute("UPDATE user_passkeys SET sign_count = ?, last_used = ? WHERE id = ?", (sign_count, now(), pid))

    def passkey_delete(self, uid, pid):
        with self.connect() as c:
            return c.execute("DELETE FROM user_passkeys WHERE id = ? AND user_id = ?", (pid, uid)).rowcount

    # ------------------------------------------------------------------ version 1.5: devices, background work
    def remember_device(self, uid, device_hash):
        """True when this device was new and the account had other devices before (then a notice is e-mailed)."""
        with self.connect() as c:
            r = c.execute("SELECT known_devices FROM users WHERE id = ?", (uid,)).fetchone()
            if not r:
                return False
            known = [x for x in (r["known_devices"] or "").split(",") if x]
            if device_hash in known:
                return False
            c.execute("UPDATE users SET known_devices = ? WHERE id = ?", (",".join((known + [device_hash])[-10:]), uid))
        return bool(known)

    def job_ran(self, name):
        self.set_setting("job." + name, now())

    def jobs_state(self):
        with self.connect() as c:
            return {r["key"][4:]: r["value"] for r in c.execute("SELECT key, value FROM settings WHERE key LIKE 'job.%'")}


def parse_returns(text):
    """'2008 -36.55' lines (or 'year, return') -> {2008: -36.55}. At least 10 years, each -100 .. +1000 %."""
    out = {}
    for i, line in enumerate(l.strip() for l in str(text or "").replace("\r", "").split("\n")):
        if not line or line.startswith("#"):
            continue
        bits = line.replace(",", " ").replace(";", " ").replace("%", "").split()
        if len(bits) != 2:
            raise StoreError(f"Line {i + 1}: write the year and the return, e.g. '2008 -36.55'.")
        try:
            y, v = int(bits[0]), float(bits[1])
        except ValueError:
            raise StoreError(f"Line {i + 1}: numbers only.")
        if not (1800 <= y <= 2200 and -100 < v <= 1000):
            raise StoreError(f"Line {i + 1}: the year or the return is not possible.")
        out[y] = v
    if len(out) < 10:
        raise StoreError("Give at least 10 years of returns.")
    return dict(sorted(out.items()))


def check_target(url):
    """The address a dynamic QR code sends people to: https:// (or http://) only, never a script."""
    url = (url or "").strip()
    if not re.fullmatch(r"https?://[^\s<>\"']{3,500}", url) or url.lower().startswith(("http://localhost", "https://localhost")):
        raise StoreError("The target must be a web address that starts with https://")
    return url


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


def parse_surcharge(text):
    """'5000000 10, 10000000 15' -> [[5000000, 10], [10000000, 15]] (income above the limit: rate % of the tax)."""
    steps, last = [], -1
    for i, part in enumerate(p.strip() for p in str(text or "").replace("\n", ";").replace(";", ",").split(",")):
        if not part:
            continue
        bits = part.replace("%", "").split()
        if len(bits) != 2:
            raise StoreError(f"Surcharge part {i + 1}: write the limit and the rate, e.g. '5000000 10'.")
        try:
            limit, rate = float(bits[0]), float(bits[1])
        except ValueError:
            raise StoreError(f"Surcharge part {i + 1}: numbers only.")
        if limit <= last or not 0 <= rate <= 100:
            raise StoreError(f"Surcharge part {i + 1}: limits must grow and rates must be 0-100 %.")
        steps.append([int(limit) if limit.is_integer() else limit, int(rate) if rate.is_integer() else rate])
        last = limit
    return steps


def surcharge_text(steps):
    return ", ".join(f"{a} {b}" for a, b in steps or [])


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
