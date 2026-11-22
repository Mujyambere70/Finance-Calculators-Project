# CalcWise 3 — Finance Calculators (Python + Flask)

A real-life finance calculator website: **investment, home loan (bond), personal/car loan (EMI), savings goal,
retirement and inflation** calculators, **salary tax for Rwanda, Russia, Kenya, Uganda and India**, a
**comparison of two plans**, a **What if?** page, a **QR code maker with 37 kinds of codes**, a **live currency
converter** for every currency in the world, a **scientific calculator** and **generators** (authenticator OTP,
passwords, emails, phone and passport numbers).

**Version 3** lets the administrator **manage everything** from the back office — the site settings, every staff
member, every visitor account and **his own personal information** — and adds e-mail (password reset links, rate
alerts, answers), maintenance mode, three more tax countries, the QR code maker and a translated back office.

> This project started as the **Finance Calculator** capstone of the HyperionDev Software Engineering Bootcamp —
> a console program with an investment calculator and a bond repayment calculator. The original formulas are
> still used and covered by tests. The improved console program is in `console_version/`.
>
> Designed and developed by **Jean Michel Mujyambere** · [github.com/Mujyambere70](https://github.com/Mujyambere70)
> · live: **https://calcwise.fly.dev**

## What is new in version 3

Version 3 solves every limitation written for version 2 and many more found when using it.

| Area | Version 2 | Version 3 |
|---|---|---|
| The administrator himself | password and 2-step sign-in only | **My profile**: name, e-mail (needs the present password), phone, job title, language of the back office, **photo**, notes, **sign out on every device** |
| Staff | role, on/off, new password | a page per person: details, role, photo, password, **reset link by e-mail**, remove 2-step sign-in, sign out everywhere, **delete** (never yourself or the last administrator) |
| Visitor accounts | switch off | a page per account: name, e-mail, language, currency, alerts by e-mail, staff note, **set a password**, **reset link**, remove 2-step, sign out everywhere, **see and delete** saved calculations, alerts and QR codes, delete the account |
| Site settings | in the code | **Settings page (27 settings)**: site name, **logo**, main colour, description for search engines, bottom line, contact phone and address, social links, default and allowed languages, **new accounts open / closed**, limits per person, **maintenance mode** with its message, rate limits, how often rates are downloaded, PDF footer, e-mail sender and signature, QR settings — all checked by type and written in the audit log |
| E-mail | none | **outbox** of every e-mail + SMTP sending (Fly secrets); **password reset** links (1 hour, once, only a hash kept), **rate alerts by e-mail** (visitors can switch it off), **answer messages by e-mail**, test e-mail; `.example` / `.test` addresses are never sent to |
| Taxes | Rwanda, Russia | **+ Kenya** (PAYE, NSSF with its cap, SHIF and housing levy before PAYE, personal relief), **+ Uganda** (bands of 1 July 2026, NSSF 5 % + 10 %), **+ India** (new regime, standard deduction, 87A rebate with marginal relief, 4 % cess); the tax editor knows caps, "before tax", relief, deduction, rebate and cess; each tax page works in its own currency |
| QR codes | link, text, Wi-Fi | **/qr: 37 kinds in 9 groups** (link, text, file, calculator, vCard, MECARD, e-mail, phone, SMS, WhatsApp, Telegram, Viber, Skype, Instagram, Facebook, X, LinkedIn, YouTube, TikTok, GitHub, geo, Google Maps, event, SEPA/EPC, UPI, USSD / mobile money, PayPal.Me, Bitcoin, Ethereum, Google Play, App Store, Spotify, Zoom, Google review, coupon, GTIN, Wi-Fi), colours, corner colour, transparent background, **logo**, text under the code, **PNG / SVG / PDF / EPS**, **ZIP of up to 100 codes**, **saved codes**; checks such as IBAN mod-97 and GTIN check digit; the administrator switches kinds on/off |
| Risk | normal distribution | + **fat tails** (Student-t) and the **What if?** page (one value in 13 steps, chart + table) |
| Languages | public site; names in English | **back office translated too** (1,636 texts each); country and currency names from CLDR (Babel); **staff can change any interface word** |
| Usage | opened tools | + **unique visitors** per day (one-way code, no IP address) |
| Sessions | stayed valid | a new password or "sign out everywhere" **ends every old session** |
| Messages | status and note | + answer by e-mail, delete |
| Saved data | — | page with all saved calculations and QR codes of visitors, bulk delete |
| Database | 19 tables | **23 tables**; old databases are **upgraded automatically** on start |
| Checks | 130 tests, 645 pages, axe 50 pages | **171 tests** (SQLite + PostgreSQL), release check **1,293 pages**, axe **71 pages**, 0 problems |

## Screenshots (version 3)

| | |
|---|---|
| ![Home page](screenshots/v3/home.jpg) | ![Kenya salary tax](screenshots/v3/tax_ke.jpg) |
| ![QR code with a logo](screenshots/v3/qr_logo.jpg) | ![Contact card QR code](screenshots/v3/qr_vcard.jpg) |
| ![What if? page](screenshots/v3/whatif_loan.jpg) | ![My profile in the back office](screenshots/v3/admin_me.jpg) |
| ![Settings page](screenshots/v3/admin_settings.jpg) | ![One visitor account](screenshots/v3/admin_user_edit.jpg) |

All people and e-mails in the screenshots are fictional.

## How to run on your computer

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS / Linux: source .venv/bin/activate)
pip install -r requirements.txt
python app.py
```
Open **http://127.0.0.1:5000**. The database `calcwise.db` is created automatically with demo people
(all fictional, e-mails end in `.example`, so no e-mail is ever sent to them):

| Who | E-mail | Password | Where |
|---|---|---|---|
| Administrator | admin@calcwise.example | admin2026 | /admin |
| Website editor | editor@calcwise.example | editor2026 | /admin |
| Visitor with an account | demo@calcwise.example | demo2026 | /login |

A database of version 2 is upgraded when the app starts (new tables, new columns, the new tax countries).

Console version (no Flask needed): `python console_version/finance_calculators.py`

## Put it online (Fly.io + Neon)

1. In **Neon**, open the CalcWise project and **reset the database password** (the old one was shown in a chat).
   Copy the new connection string.
2. In your own terminal (never paste it in a chat or a file):
   ```bash
   fly secrets set DATABASE_URL="postgresql://...neon.tech/neondb?sslmode=require" --app calcwise
   fly secrets set ADMIN_EMAIL="your-admin-email" ADMIN_PASSWORD="a-long-password" --app calcwise
   # optional, to really send e-mails (reset links, alerts, answers):
   fly secrets set SMTP_HOST="smtp-relay.brevo.com" SMTP_PORT="587" SMTP_USER="..." SMTP_PASSWORD="..." MAIL_FROM="no-reply@your-domain" --app calcwise
   fly deploy --app calcwise
   ```
   If the remote builder fails, try `fly deploy --app calcwise --recreate-builder` (or `--local-only` with Docker
   on your computer).
3. Open https://calcwise.fly.dev/status - every check should be green. Sign in at /admin with your admin e-mail,
   open **My profile** to add your name and photo, and **Settings** to set the site.
4. Optional: `fly secrets set OXR_APP_ID="..."` for hourly exchange rates.
5. Optional, automatic deploys: in GitHub → Settings → Secrets → Actions add `FLY_API_TOKEN`
   (made with `fly tokens create deploy -x 999999h`). Every push to `main` runs the tests and then deploys.

`fly.toml` sets `CALCWISE_DEMO=0`, so the demo people are **not** created online. `SECRET_KEY` is optional: without
it, one random key is made and kept in the database, so all machines share it. Without `SMTP_*` the e-mails stay
in **Admin → E-mails** (nothing is lost, nothing is sent).

## The back office (/admin)

| Page | What the staff can do |
|---|---|
| Dashboard | uses in 30 days, accounts, rate alerts, new messages, age of the exchange rates, last changes, errors |
| **My profile** (v3) | own name, e-mail, phone, job title, language, photo, notes, password, 2-step sign-in, sign out everywhere |
| Website texts | home page title and text, footer line, notes under results, contact text and e-mail, rates note, default currency, quick currency pairs — with translations and history |
| Pages · FAQ · Notices | pages with safe formatting, questions and answers, coloured notices with dates — with translations and history |
| Calculators | title, menu name, tagline, label / help / default value of every field, hide a calculator |
| Tax tables | bands, contributions (with `max …` and `before tax`), **rules** (relief, deduction, rebate limit + marginal relief, cess), valid-from, source, history |
| **Translations** (v3) | change any Russian or French word of the interface; empty = back to the built-in text |
| **QR codes** (v3) | switch each of the 37 kinds on/off *(admin)*, default colour, codes made and saved per kind |
| Messages | inbox, status, note, **answer by e-mail**, delete |
| Exchange rates · Usage | rates, alerts, uses per day and tool, **unique visitors** |
| Accounts *(admin)* | search, open an account and change **everything** (see the table above) |
| **Saved data** *(admin, v3)* | all saved calculations and QR codes, filter by calculator, bulk delete |
| Staff *(admin)* | add staff, open a staff member and change everything |
| **Settings** *(admin, v3)* | the 27 site settings and the logo |
| **E-mails** *(admin, v3)* | the outbox (reset links, alerts, answers, tests) with status, send a test e-mail |
| Backup *(admin)* | content **and site settings** as JSON, restore from a file |
| Audit log *(admin)* | who changed what and when, failed sign-ins, server errors |

Website editors see the content pages, Translations and QR codes (read-only switches); administrators see everything.
The last administrator can never be deleted, demoted or switched off.

## Calculators

| Calculator | You enter | You get |
|---|---|---|
| **Investment** | initial deposit, monthly deposit, rate, years, compounding, inflation, tax on interest, volatility, **normal or fat tails** (v3) | final value, value after tax and in today's money, range of outcomes, year table |
| **Home loan (bond)** | price, deposit, rate, period, extra payment, first payment, tax, insurance, income | repayment, total cost, interest, payoff date, savings, affordability, schedule |
| **Loan / EMI** | amount, rate, months, processing fee | EMI, interest, APR, schedule |
| **Savings goal** · **Retirement** · **Inflation** | goal / ages / price, rate, years … | saving per month, savings at retirement, future price … |
| **Tax Rwanda / Russia** (v2) | salary, gross or net, per month or year | net, tax, contributions, average and marginal rate, employer cost, bands |
| **Tax Kenya · Uganda · India** (v3) | salary, gross or net, per month or year | the same, plus taxable income, before-tax contributions, relief, deduction, rebate and cess where the country uses them |
| **What if?** (v3) | calculator, value to change, from, to | 13 results on a chart and in a table |

Every calculator: results while you type, errors next to the field, 157 currencies, the answer in a second currency,
save, share link, CSV, PDF report, print, compare two plans.

### Tax tables used (check before you rely on them)

| Country | Bands | Contributions and rules | Example (checked) | Source |
|---|---|---|---|---|
| Rwanda (monthly PAYE) | 0 % to 60,000 · 10 % to 100,000 · 20 % to 200,000 · 30 % above | RSSB pension 6 % + 6 % | 500,000 → net 356,000 | Rwanda Revenue Authority |
| Russia (yearly NDFL, 2025) | 13 % to 2.4 M · 15 % to 5 M · 18 % to 20 M · 20 % to 50 M · 22 % above | — | 6 M → 882,000 | Federal Tax Service |
| Kenya (monthly PAYE) | 10 % to 24,000 · 25 % to 32,333 · 30 % to 500,000 · 32.5 % to 800,000 · 35 % above | NSSF 6 % + 6 % (max 6,480 each, from Feb 2026), SHIF 2.75 %, housing levy 1.5 % + 1.5 % — all before PAYE; personal relief 2,400 | 100,000 → PAYE 19,308.35, net 70,441.65 | KRA; RSM (NSSF) |
| Uganda (monthly PAYE, 1 July 2026) | 0 to 335,000 · 20 % to 410,000 · 25 % to 485,000 · 30 % above · + 10 % above 10 M | NSSF 5 % + 10 % (not before tax) | 1,000,000 → 188,250 | Income Tax (Amendment) Act 2026 / URA; PwC (NSSF) |
| India (yearly, new regime FY 2025-26, unchanged by Budget 2026) | 0 to 4 L · 5 % · 10 % · 15 % · 20 % · 25 % (to 24 L) · 30 % above | standard deduction 75,000; 87A rebate to 12 L taxable with marginal relief; cess 4 % (surcharge not included) | 15 L → 97,500; 12.75 L → 0; 13 L → 26,000 | Income Tax Department |

## QR code maker (/qr, version 3)

37 kinds in 9 groups (Basic, Contact, Messages, Social networks, Places and events, Payments, Apps and media,
Business, Network). The page shows only the fields of the chosen kind, checks them (https links, e-mail, phone digits,
IBAN mod-97, BIC, UPI ID, GTIN check digit, Bitcoin / Ethereum address, dates in order …) and writes the text in the
standard format (vCard 3.0, MECARD, `WIFI:`, `mailto:`, `SMSTO:`, `geo:`, VEVENT, EPC / GiroCode, `upi://pay`,
BIP 21, EIP-681 …). Look: colour, background, colour of the 3 corner squares, transparent background, dot size,
quiet zone, error correction, a **logo** in the middle (High correction is used automatically) and a line of text.
Downloads: **PNG, SVG, PDF, EPS**, or a **ZIP** of up to 100 link / text codes. Codes can be **saved** with the
calculations (browser or account). Payment codes only open the bank or wallet app — CalcWise never moves money.

## Currency converter with live rates

Open **/converter**.

- Convert any amount between any two of the 157 currencies, swap with one click, quick pairs
  (USD→RWF, RWF→KES, KES→UGX … - **the site editor chooses them in the back office**)
- **1 X = … Y** and **1 Y = … X**, the time the rates were published and when the next update comes
- **History chart** for 7 days, 1 month, 3 months or 1 year with low, high and % change
- **"Your amount in other currencies"** — your own list, add or remove currencies (remembered in the browser)
- **Table of all currencies** with search (country, name or code) and region filters
- The page **checks for new rates every 5 minutes** and when you come back to the tab; a green dot shows "Live",
  orange shows "Offline – last saved rates"

**Where the rates come from (free, no API key):**

| Source | What | Updates |
|---|---|---|
| [ExchangeRate-API](https://www.exchangerate-api.com) open access — `open.er-api.com/v6/latest/USD` | ~160 official currencies | once a day |
| [currency-api](https://github.com/fawazahmed0/exchange-api) by Fawaz Ahmed — jsDelivr + Cloudflare mirror | 200+ incl. crypto, **daily history** | once a day |

`rates.py` downloads both and merges them (the official source wins, the other fills gaps like Bitcoin).
If one source is down, the other is enough. The server downloads again **at most once an hour** (version 3: the administrator sets the minutes on the Settings page; `FX_TTL` in seconds still wins if it is set),
so it never hits the sources' rate limits; results are saved in SQLite, so **without internet the last saved rates
are still used**. History days are cached forever (old rates never change).

> Free sources publish **mid-market rates once a day** — real money changers and banks add their margin.
> **Version 2:** set `OXR_APP_ID` (an Open Exchange Rates key) and the server uses **hourly** rates from that paid
> source first; the free sources stay as the fallback. New rates also check the **rate alerts** of the accounts.

## Scientific calculator

Open **/scientific**. A keypad like a real Casio-style calculator plus full keyboard typing.

- **Functions:** sin, cos, tan and their inverses (**2nd**), hyperbolic (**hyp**) and inverse hyperbolic, ln, log (any base:
  `log(8, 2)`), log₂, eˣ, 10ˣ, x², x³, xʸ, √, ∛, ʸ√x (`root(x, n)`), 1/x, n! (also for decimals through the gamma function),
  nCr, nPr, |x|, mod, %, gcd, lcm, round, floor, ceil, min, max, hypot
- **Constants:** π, e, τ, φ · **EXP** (×10ⁿ, e.g. `1.5E3`) · **Ans** (last answer) · **memory** MC, MR, M+, M−
- **Angle modes:** DEG / RAD / GRAD
- **Correct maths rules:** `2^3^2 = 512` (powers from the right), `-2^2 = -4`, implicit multiplication `2π`, `3(4+5)`, `2sin(30)`
- **Live preview** while typing, then **=** saves it to the **history** (click an old line to use it again)
- Extra results: **fraction** (0.75 → 3/4), **binary, octal, hexadecimal** for whole numbers
- **Clear error messages** instead of crashes: "Division by zero", "Square root of a negative number is not real",
  "A ')' is missing", "tan is not defined here (cos = 0)"…
- Floating-point noise removed: `0.1 + 0.2 = 0.3`, `sin(180°) = 0`

How it works: `scientific.py` reads the expression with a **recursive-descent parser** (tokenizer → expression →
term → unary → power → postfix → primary). It never uses `eval()`, so typed text can never run code.

## Generators

Open **/generators** (tabs: OTP · Password · Email · Phone number · Passport number · QR code). Every list can be copied
one by one, copied all at once or downloaded as CSV. All randomness comes from Python's `secrets` module.

| Generator | What it does |
|---|---|
| **Authenticator (TOTP / HOTP)** | Real 2-step-verification codes - the same maths as Google / Microsoft Authenticator (RFC 6238, RFC 4226). Random 160-bit setup key, QR code (made on the server with segno - no outside library) + `otpauth://` link to add it to your phone, live 30 s countdown, previous / next code, SHA1 / SHA256 / SHA512, 6 or 8 digits, and **"Check a code from your app"** (accepts ±1 step for clock drift). Tested with the official RFC test vectors. |
| **One-time codes** | SMS / email style codes: numbers, letters + numbers, easy-to-read (no 0/O, 1/I), letters, hex; 4-12 characters; shows how many combinations exist |
| **Password** | Random passwords (4-64 chars, choose groups, avoid look-alikes, always at least one of every group), **passphrases** (`Maple-Rocket-Quiet42-Harbor-Lime`) and **PINs** (skips 0000, 1234, 1111…). Strength in bits and time to crack. **"How strong is my password?"** checks your own password **in the browser only** - it is never sent. |
| **Email** | 11 types: first.last, name + number, initials, first_last, nickname, random, role (info@, support@…), plus-address (name+tag@), subdomain, student id, work - or a mix. Domains: safe test domains (example.com, *.test - reserved, never reach a person), popular providers, or your own domain. Names from many countries. |
| **Phone number** | **All 246 countries and territories** with the right calling code. Mobile or landline; international (+250 788 123 456), national (0788 123 456) and E.164 (+250788123456). Real mobile prefixes for 100+ countries (East Africa, Europe, Asia, the Americas…). Optional **fictional range** that never belongs to a real person (USA/Canada 555-01xx, UK 07700 900xxx). If `phonenumbers` (Google libphonenumber) is installed, every number is validated against the official plan and shows the operator. |
| **QR code** (v2) | A quick link / text / Wi-Fi code. The full **QR code maker** (version 3, 37 kinds) is at **/qr** - see below. |
| **Passport number** | Number **format** for every country, for testing booking / visa forms: published format for 39 countries (USA, UK, Germany, China, India, Russia…), "approximate" for some, the ICAO 9303 general format for the rest. Not a document. |

> Emails, phone and passport numbers are **test data** for developers and students - never use them to pretend to be
> someone or on real documents. Random phone numbers may belong to real people: don't call or text them.

## Formulas

| | Formula |
|---|---|
| Simple / compound interest (original) | `A = P (1 + r t)`, `A = P (1 + r/n)^(n t)` |
| Bond / loan repayment (original) | `x = i P / (1 − (1 + i)^−n)`, `i` = yearly rate / 12, `n` = months |
| Savings goal | `PMT = (Goal − PV (1+i)^n) · i / ((1+i)^n − 1)` |
| APR | rate at which (loan − fee) = present value of all EMIs (bisection) |
| Inflation (v2) | `future = today × (1 + i)^years`, doubling ≈ `ln 2 ÷ ln(1 + i)` |
| Progressive tax (v2) | every rate applies only to the part of the taxable income inside its band; net → gross by bisection |
| Tax rules (v3) | contribution = `min(G × rate, cap)`; taxable = `G − before-tax contributions − deduction`; rebate: 0 tax up to the limit, marginal relief `tax ≤ taxable − limit`; then − relief, + cess |
| Range of outcomes (v2/v3) | Monte Carlo, 1,000 futures, fixed seed; monthly return normal `N(r, σ/√12)` or Student-t with 4 degrees of freedom scaled to the same σ |
| IBAN / GTIN checks (v3) | IBAN: moved digits mod 97 = 1; GTIN: `(10 − Σ dᵢ·(3 or 1) mod 10) mod 10` |

## Public API

| Method | Address | What it does |
|---|---|---|
| GET | `/api/v1/calculators` | every calculator and its fields |
| POST | `/api/v1/calc/<kind>` | run a calculator; send the fields as JSON |
| GET | `/api/v1/tax/KE?amount=100000` | salary tax for RW, RU, KE, UG or IN (`amount_type`, `period` optional) |
| GET | `/api/v1/rates` | exchange rates of today (base USD) |
| GET | `/api/openapi.json` | OpenAPI 3.0 description |

No key; the calls per minute per network are set on the Settings page (120 by default, then `429`).

## Languages

The pages are written in English; `i18n.py` translates every page — **also the back office** since version 3 —
into Russian or French with `translations/ru.json` and `fr.json` (1,636 texts each; exact texts and patterns such as
`{0} months`, patterns may contain patterns). Names of countries and currencies come from CLDR through Babel.
Content written by the editor is translated in the back office, and the staff can change any interface word on the
Translations page (kept in the database, used at once).

```bash
python tools/collect_strings.py --lang=ru     # texts that still have no translation (public site and back office)
python tools/build_catalogs.py                # add tools/tr/*.tsv (English, Russian, French) to the catalogs
```

## Tests and checks

```bash
python -m unittest discover -s tests          # 171 tests (SQLite)
TEST_DATABASE_URL=postgresql://user@host/testdb python -m unittest discover -s tests   # the same on PostgreSQL
python tools/release_check.py                 # opens every page as 4 kinds of user, also in Russian and French
python tools/a11y_check.py path/to/axe.min.js # accessibility audit (axe-core, WCAG 2.1 AA)
```

| Test file | Tests | What |
|---|---|---|
| test_calculators.py | 22 | the original formulas, schedules, extra payments, APR, goal, retirement |
| test_app.py | 12 | pages, API, CSRF, private saved calculations |
| test_generators.py | 14 | RFC test vectors for TOTP / HOTP, passwords, emails, every country |
| test_rates.py | 13 | both sources, one down, mirror, cache, offline, history |
| test_scientific.py | 14 | the scientific parser |
| test_v2.py | 55 | Rwanda / Russia tax, inflation, Monte Carlo, compare, back office, translations, accounts, PDF, API, limits, backups |
| test_v3.py | 41 | Kenya / Uganda / India examples, caps and rules, fat tails, 37 QR kinds, payloads, formats, logo, batch, saving, settings, logo upload, maintenance, limits, backup, e-mail rules, reset links, replies, own profile and photo, sign out everywhere, staff and account pages, saved data, translations, What if?, visitors, upgrade of a v2 database |

Results of version 3: **171 tests pass on SQLite and on PostgreSQL**, release check **1,293 pages, 0 problems**,
accessibility **71 pages, 0 problems**, bandit **no medium or high issue**.

## Project structure

```
calcwise/
├── app.py              Flask: pages, JSON API, accounts, forgotten password, QR, What if?, PDF, maintenance, visitors, security
├── admin.py            the back office: profile, staff, accounts, settings, translations, e-mails, QR, saved data, content, taxes …
├── api.py              public API v1 + OpenAPI description
├── store.py            everything in the database: content, history, translations, settings, outbox, reset links, visitors, QR; migrate()
├── accounts.py         visitor and staff accounts, profiles, photos, passwords, sessions, two-step sign-in, rate alerts
├── qrcodes.py          (v3) 37 kinds of QR codes, checks, styles, logo, PNG / SVG / PDF / EPS, ZIP
├── mailer.py           (v3) outbox + SMTP; never sends to test addresses
├── db.py               one database layer for SQLite and PostgreSQL (Neon), connection pool
├── calculators.py      finance maths (investment + Monte Carlo normal / fat tails, bond, loan, goal, retirement, inflation, compare)
├── taxes.py            tax engine: bands, caps, before-tax contributions, relief, deduction, rebate, cess, net → gross
├── pdfreport.py        PDF report (site name and footer from the Settings)
├── i18n.py             English / Russian / French, staff changes, CLDR names
├── rates.py, scientific.py, generators.py, forms.py, countries.py, currencies.py, demo_data.py
├── templates/          public pages (+ qr, whatif, forgot, reset, maintenance) + admin/ (+ settings, translations, outbox, qr, saved, user and staff pages)
├── static/             style.css, app.js, qr.js, whatif.js, compare.js, conv.js, sci.js, gen.js, admin.js, pwa.js, sw.js, fonts, img
├── translations/       ru.json, fr.json
├── tools/              release_check, a11y_check, collect_strings, build_catalogs, tr/*.tsv
├── tests/              171 tests
├── Dockerfile, fly.toml, .dockerignore, .github/workflows/fly-deploy.yml
└── console_version/    improved console program + original capstone
```

## Security

CSRF token on every form and page API call · Content-Security-Policy (`script-src 'self'`, no inline JavaScript) ·
HSTS online · passwords stored only as salted hashes · two-step sign-in for visitors and staff · **password reset
links are random, valid one hour, used once and stored only as SHA-256** · **a new password or "sign out
everywhere" ends all old sessions** · uploaded pictures are opened and saved again by Pillow (3 MB limit) · the
last administrator cannot be removed · e-mail never goes to test or demo addresses · the same answer for known and
unknown e-mails on the forgotten-password page · rate limits (set on the Settings page) on sign-in, sign-up, contact,
PDF and the API · parameterised SQL · auto-escaped HTML · keys and passwords only in environment variables or Fly
secrets, never shown on a page.

## Limitations of version 3

- Alerts go by e-mail only (no Telegram or SMS), and e-mails are sent while the visitor waits (up to 15 s).
- India: no surcharge and no old regime; Kenya and Uganda: no allowances or benefits in kind.
- The fat-tail model uses fixed parameters, not real index history.
- Hourly exchange rates still need a paid key.

*CalcWise gives estimates for planning and learning — it is not financial advice.*
