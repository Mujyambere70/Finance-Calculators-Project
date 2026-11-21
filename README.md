# CalcWise 2 — Finance Calculators (Python + Flask)

A real-life finance calculator website: **investment, home loan (bond), personal/car loan (EMI), savings goal,
retirement and inflation** calculators, **salary tax for Rwanda (PAYE) and Russia (NDFL)**, a **comparison of two
plans**, a **live currency converter** for every currency in the world, a **scientific calculator** and
**generators** (authenticator OTP, passwords, QR codes, emails, phone and passport numbers).

**Version 2** makes the whole website **manageable without code** (a back office for the staff), adds free
**accounts**, **English / Русский / Français**, **PDF reports**, **rate alerts**, a **public API**, a status page,
**PostgreSQL (Neon)** and a Docker / **Fly.io** deployment.

> This project started as the **Finance Calculator** capstone of the HyperionDev Software Engineering Bootcamp —
> a console program with an investment calculator and a bond repayment calculator. The original formulas are
> still used and covered by tests. The improved console program is in `console_version/`.
>
> Designed and developed by **Jean Michel Mujyambere** · [github.com/Mujyambere70](https://github.com/Mujyambere70)
> · live: **https://calcwise.fly.dev**

## What is new in version 2

| Area | Version 1 | Version 2 |
|---|---|---|
| Website content | written in the code | **back office**: texts, pages, FAQ, notices, calculator labels / help / default values / titles, hide a calculator, tax tables, quick currency pairs, default currency, translations, history with one-click restore |
| Staff | — | 2 roles (administrator, website editor), two-step sign-in (TOTP), audit log, accounts list, backups (JSON download / restore) |
| Saved calculations | one browser only (cookie) | free **account**: calculations follow you to every device; the browser's calculations move into the account |
| Taxes | — | **Rwanda PAYE** (0 / 10 / 20 / 30 % + RSSB pension 6 % + 6 %) and **Russia NDFL** (2025 scale 13-22 %), gross → net and **net → gross** |
| Investments | one number | tax on interest, **range of outcomes** (1,000 simulated futures: bad / middle / good case) |
| New calculator | — | **Inflation**: future price, purchasing power, rule of 70 |
| Comparison | — | **two plans side by side** (loan, home loan, investment, savings goal, retirement) with the winner of every number |
| Reports | browser print | **PDF report** made on the server (reportlab, DejaVu fonts, the chosen currency and language) |
| Languages | English | **English, Russian, French** (pages, messages, charts, PDFs; the editor translates the content) |
| Exchange rates | 2 free daily sources | + optional **hourly paid source** (`OXR_APP_ID`), **rate alerts** for accounts |
| QR codes | outside script (CDN) | made **on the server** (segno) + a QR code maker tab |
| Developers | — | **public API** (`/api/v1/...`) + OpenAPI 3.0 description + `/developers` page, limit 120 calls/minute |
| Operations | — | `/status` page, `/health` (JSON), usage numbers, error log, rate limits on sign-in / sign-up / contact |
| Security | CSRF | + **Content-Security-Policy without inline scripts**, HSTS, security headers, hidden robot field on the contact form |
| Database | SQLite | **SQLite or PostgreSQL** (Neon) through `db.py`; the same tests pass on both |
| Hosting | — | **Dockerfile + fly.toml + GitHub Actions** (test, then deploy) |
| Phone / installable | — | **PWA**: can be installed on a phone, styles and scripts kept offline |
| Accessibility | — | axe-core audit (WCAG 2.1 AA): **0 problems on 50 pages** |

## How to run on your computer

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS / Linux: source .venv/bin/activate)
pip install -r requirements.txt
python app.py
```
Open **http://127.0.0.1:5000**. The database `calcwise.db` is created automatically with demo people
(all fictional, e-mails end in `.example`):

| Who | E-mail | Password | Where |
|---|---|---|---|
| Administrator | admin@calcwise.example | admin2026 | /admin |
| Website editor | editor@calcwise.example | editor2026 | /admin |
| Visitor with an account | demo@calcwise.example | demo2026 | /login |

Console version (no Flask needed): `python console_version/finance_calculators.py`

## Put it online (Fly.io + Neon)

1. In **Neon**, open the CalcWise project and **reset the database password** (the old one was shown in a chat).
   Copy the new connection string.
2. In your own terminal (never paste it in a chat or a file):
   ```bash
   fly secrets set DATABASE_URL="postgresql://...neon.tech/neondb?sslmode=require" --app calcwise
   fly secrets set ADMIN_EMAIL="your-admin-email" ADMIN_PASSWORD="a-long-password" --app calcwise
   fly deploy --app calcwise
   ```
   If the remote builder fails, try `fly deploy --app calcwise --recreate-builder` (or `--local-only` with Docker
   on your computer).
3. Open https://calcwise.fly.dev/status - every check should be green. Sign in at /admin with your admin e-mail.
4. Optional: `fly secrets set OXR_APP_ID="..."` for hourly exchange rates.
5. Optional, automatic deploys: in GitHub → Settings → Secrets → Actions add `FLY_API_TOKEN`
   (made with `fly tokens create deploy -x 999999h`). Every push to `main` runs the tests and then deploys.

`fly.toml` sets `CALCWISE_DEMO=0`, so the demo people are **not** created online. `SECRET_KEY` is optional: without
it, one random key is made and kept in the database, so all machines share it.

## The back office (/admin)

| Page | What the staff can do |
|---|---|
| Dashboard | uses in 30 days, accounts, rate alerts, new messages, age of the exchange rates, last changes, errors |
| Website texts | title and text of the home page, footer line, notes under results and tax results, contact text and e-mail, rates note, **default currency**, **quick currency pairs** — each with Russian and French translation and a history |
| Pages | privacy, terms, guides …: title, text (simple formatting `##`, `-`, `**`, links; HTML is not allowed), shown / hidden, footer link, translations, history, delete |
| FAQ | questions by topic and order, shown / hidden, translations, history; visitors can search them |
| Notices | a coloured line on every page (info / warning / offer) with optional start and end dates |
| Calculators | title, menu name, tagline, **label, help text and default value of every field**, hide a calculator; the maths never changes |
| Tax tables | bands, contributions, valid-from date, official source, notes — the tax calculators use the change at once; history and restore |
| Messages | contact-form inbox: New / Answered / Closed and a staff note |
| Exchange rates | source, time, quick-pair rates, "download now", the rate alerts of visitors |
| Usage | uses per day and per tool for 7, 30, 90 or 365 days (no personal data) |
| Accounts *(admin)* | search accounts, see saved calculations / alerts / 2-step, switch an account off |
| Staff *(admin)* | add staff, change role, switch off, set a new password (you cannot demote yourself) |
| Backup *(admin)* | download all website content as JSON, restore it from a file |
| Audit log *(admin)* | who changed what and when, failed sign-ins, server errors |

## Calculators

| Calculator | You enter | You get |
|---|---|---|
| **Investment** | initial deposit, monthly deposit, rate, years, simple / compound, how often interest is added, inflation, **tax on interest**, **ups and downs (volatility)** | final value, deposits vs interest, value in today's money, after-tax value, effective rate, simple ↔ compound comparison, **range of outcomes chart**, year-by-year table |
| **Home loan (bond)** | house price, deposit, rate, period in years or months, extra monthly payment, first payment, property tax, insurance, monthly income | monthly repayment, total monthly cost, total interest, payoff date, interest and months saved, affordability check (28 % / 36 %), yearly and monthly schedule |
| **Loan / EMI** | amount, rate, months, processing fee | EMI, total interest, fee, total repaid, real APR, donut chart, schedule |
| **Savings goal** | goal, money you already have, time, interest | saving per month and per week, interest earned, goal date |
| **Retirement** | ages, savings, monthly contribution, returns, inflation, income wanted | savings at retirement, monthly income, shortfall and extra saving needed, age when money runs out |
| **Inflation** (v2) | price today, inflation, years | future price, what the money will buy, value lost, years until prices double, table |
| **Tax Rwanda / Russia** (v2) | salary, gross or net, per month or year | net salary, income tax, contributions, average and marginal rate, cost for the employer, year totals, the tax of every band, the source of the table |

Every calculator: results while you type, errors next to the field, 157 currencies (East Africa first), the answer
in a second currency with today's rate, **save**, **share link**, **CSV**, **PDF report**, print and **compare two plans**.

### Tax tables used (check before you rely on them)

| Country | Bands | Contributions | Source |
|---|---|---|---|
| Rwanda (monthly PAYE) | 0 % to 60,000 · 10 % to 100,000 · 20 % to 200,000 · 30 % above | RSSB pension 6 % employee + 6 % employer (12 % from 1 January 2025) | Rwanda Revenue Authority; EY and Sage tax notes |
| Russia (yearly NDFL, from 2025) | 13 % to 2.4 M · 15 % to 5 M · 18 % to 20 M · 20 % to 50 M · 22 % above | — | Federal Tax Service (nalog.gov.ru) |

Maternity leave and health insurance (CBHI) contributions are not included; the editor can add them in the back
office when needed.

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
If one source is down, the other is enough. The server downloads again **at most once an hour** (set `FX_TTL` in seconds),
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
| **QR code** (v2) | A link, a text or a Wi-Fi network (name, password, WPA / WEP / none). Error correction L / M / Q / H, colour, download as PNG. Made on the server with **segno**, so it works without outside scripts. |
| **Passport number** | Number **format** for every country, for testing booking / visa forms: published format for 39 countries (USA, UK, Germany, China, India, Russia…), "approximate" for some, the ICAO 9303 general format for the rest. Not a document. |

> Emails, phone and passport numbers are **test data** for developers and students - never use them to pretend to be
> someone or on real documents. Random phone numbers may belong to real people: don't call or text them.

## Formulas

| | Formula |
|---|---|
| Simple interest (original) | `A = P (1 + r t)` |
| Compound interest (original, yearly) | `A = P (1 + r)^t`, in general `A = P (1 + r/n)^(n t)` |
| Bond / loan repayment (original) | `x = i P / (1 − (1 + i)^−n)`, `i` = yearly rate / 12, `n` = months |
| Savings goal | `PMT = (Goal − PV (1+i)^n) · i / ((1+i)^n − 1)` |
| APR | the rate at which the money actually received (loan − fee) equals the present value of all EMIs (found by bisection) |
| Real value | `value / (1 + inflation)^years` |
| Inflation (v2) | `future price = today × (1 + i)^years`, `buys = amount ÷ (1 + i)^years`, doubling ≈ `ln 2 ÷ ln(1 + i)` |
| Progressive tax (v2) | every rate applies only to the part of the income inside its band; net → gross found by bisection |
| Range of outcomes (v2) | Monte Carlo: 1,000 futures, monthly return `N(r, σ/√12)`, fixed seed 2026, 10th / 50th / 90th percentile |

## Public API

| Method | Address | What it does |
|---|---|---|
| GET | `/api/v1/calculators` | every calculator and its fields |
| POST | `/api/v1/calc/<kind>` | run a calculator; send the fields as JSON |
| GET | `/api/v1/tax/RW?amount=500000` | salary tax (RW or RU; `amount_type`, `period` optional) |
| GET | `/api/v1/rates` | exchange rates of today (base USD) |
| GET | `/api/openapi.json` | OpenAPI 3.0 description |

No key; 120 calls a minute per network (then `429`). Wrong input: `400` with `{"errors": {"field": "message"}}`.

## Languages

The pages are written in English; `i18n.py` translates every page into Russian or French after it is made, using
`translations/ru.json` and `fr.json` (948 texts each, exact texts and patterns such as `{0} months`). The JavaScript
gets the same catalog from `/i18n/<lang>.js`. Content written by the editor (pages, FAQ, notices, texts) is
translated in the back office. The back office itself is in English.

```bash
python tools/collect_strings.py --lang=ru     # texts that still have no translation
python tools/build_catalogs.py                # add tools/tr/*.tsv (English, Russian, French) to the catalogs
```

## Tests and checks

```bash
python -m unittest discover -s tests          # 130 tests (SQLite)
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
| test_v2.py | 55 | taxes, inflation, Monte Carlo, compare, back office and roles, translations, accounts, 2-step sign-in, alerts, PDF, QR, API, limits, backups, online setup |

Results of version 2: **130 tests pass on SQLite and on PostgreSQL**, release check **645 pages, 0 problems**,
accessibility **50 pages, 0 problems**, bandit **no medium or high issue**.

## Project structure

```
calcwise/
├── app.py              Flask: pages, JSON API, accounts, PDF, QR, status, security headers, languages
├── admin.py            the back office (staff, roles, content, taxes, messages, usage, backups, audit)
├── api.py              public API v1 + OpenAPI description
├── store.py            everything kept in the database: content, history, translations, messages, usage, limits
├── accounts.py         visitor accounts, rate alerts, staff, two-step sign-in
├── db.py               one database layer for SQLite and PostgreSQL (Neon), connection pool
├── calculators.py      finance maths (investment + Monte Carlo, bond, loan, savings goal, retirement, inflation, compare)
├── taxes.py            progressive tax, contributions, net → gross
├── pdfreport.py        PDF report of a calculation (reportlab)
├── i18n.py             English / Russian / French
├── rates.py            exchange rates: 2 free sources + optional paid hourly source, cache, history
├── scientific.py       safe scientific expression parser (no eval)
├── generators.py       OTP/TOTP/HOTP, passwords, emails, phone + passport numbers
├── forms.py            fields, help texts, explanations; editor changes applied by calcs_with()
├── countries.py, currencies.py, demo_data.py
├── templates/          public pages + admin/ (back office)
├── static/             style.css, app.js, compare.js, conv.js, sci.js, gen.js, admin.js, pwa.js, sw.js, fonts, img
├── translations/       ru.json, fr.json
├── tools/              release_check, a11y_check, collect_strings, build_catalogs, tr/*.tsv
├── tests/              130 tests
├── Dockerfile, fly.toml, .dockerignore, .github/workflows/fly-deploy.yml
└── console_version/    improved console program + original capstone
```

## Security

CSRF token on every form and page API call · Content-Security-Policy (`script-src 'self'`, no inline JavaScript) ·
HSTS online · passwords stored only as salted hashes · two-step sign-in for visitors and staff · the password is
never put back in the page during two-step sign-in · rate limits on sign-in, sign-up, contact, PDF and the API ·
parameterised SQL · auto-escaped HTML; editor pages use a small safe formatting language (no HTML) · saved
calculations filtered by owner · open-redirect protection · keys and passwords only in environment variables or
Fly secrets.

## Limitations of version 2 (future scope)

- Rate alerts are shown in the account; they are not sent by e-mail or SMS yet (no mail provider is set up).
- Tax tables cover only Rwanda and Russia, and only income tax and pension; maternity leave, CBHI and Russian
  standard deductions are not included.
- The range of outcomes assumes normally distributed monthly returns; real markets have bigger crashes.
- Country and currency names are not translated; the back office is in English only.
- Free exchange rates change once a day; hourly rates need a paid key.
- No password-reset e-mail: a forgotten password needs the staff (or a new account).

*CalcWise gives estimates for planning and learning — it is not financial advice.*
