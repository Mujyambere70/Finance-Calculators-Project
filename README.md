# CalcWise 1.6 — one finance website in eight sections (Python + Flask)

A real-life finance calculator website: **investment, home loan (bond), personal/car loan (EMI), savings goal,
retirement, inflation, debt payoff, rent or buy, budget (50/30/20) and VAT / GST** calculators, **salary tax for
Rwanda, Russia, Kenya, Uganda, India (new and old regime), Tanzania and Nigeria**, a **comparison of two plans**, a
**What if?** page, a **QR code maker with 37 kinds of codes and dynamic codes**, a **live currency converter** for
every currency in the world, a **scientific calculator** and **generators** (authenticator OTP, passwords, emails,
phone and passport numbers).

**Version 1.4** solves every limitation and every future step written for version 1.3, and closes the gaps that
show up as soon as somebody uses the site every day: e-mails no longer make anyone wait, rate alerts also go to
**Telegram**, India has its **old regime and surcharge**, Kenya and Uganda have **allowances and benefits in kind**,
the investment calculator can replay **real past returns (S&P 500 1928-2025)**, rates are **near-live for free**.
It also adds what a serious finance site needs: **sign-in with Google, Microsoft, Apple, Facebook, Yandex or
GitHub**, **ten calculators that work without internet**, four new calculators, two more tax countries, dynamic QR
codes, notes, tags and share links, calculators other websites can embed, developer API keys, translation review,
dark mode, an installable app, a weekly report, gzip and browser caching. Nothing in it needs a paid service.

**Version 1.5** is a smaller step inside the same series and gets the site ready for a real launch. It does
everything that the 1.4 report left for later: **SMS and WhatsApp alerts** (Africa's Talking or Twilio, with a
monthly limit), **goal tracking** of saved plans with a **monthly progress e-mail**, **scheduled jobs** and an
optional **separate worker**, **passkeys** (fingerprint, face or screen lock), a **widget without a frame** and
embedded calculators **in the colours of the host site**, and the **seven salary tax calculators without internet**.
It also adds what a launch needs: the **administrator password comes back from the Fly secrets** (fix for "wrong
password"), **e-mail check of new accounts**, an **e-mail on a new device**, **robots.txt, sitemap.xml,
security.txt, share pictures and structured data** for search engines, and a **launch checklist** for the
administrator.

**Version 1.6** makes CalcWise **one website for everyday money and more**, organised in **eight sections** with one
account: Save & invest · Loans & home · Budget & spending · Tax · Markets & currency · QR codes & scanning · Events &
tickets · Tools & learning. New services: everyday tools (split a bill, GPA, BMI, age, break-even, IPv4 subnets, home
price from nearby sales, **amount in words** with Indian lakh and crore, Russian and French, and **maths with every
step**), a **money tracker** against the 50/30/20 rule, **prices & watch list** with four learning models and the money
news of the Federal Reserve and the ECB, a **document & receipt scanner**, a **QR reader**, **events with QR tickets** and a
door scanner, and a **computer vision lab** with OpenCV.js. The camera, OCR and computer vision run **inside the
browser**: photos never leave the phone (only the pages of a PDF are sent to be joined, and nothing is kept).

**Version names.** The releases are counted in series: the first CalcWise is now called **1.1**, then **1.2**, **1.3**,
**1.4**, **1.5** and this one, **1.6**. Smaller steps go on inside the series (1.7 …); a big redesign starts a new series
(2.1, 2.2 …). The file and test names keep their short form (`v4.py` and `tests/test_v4.py` belong to 1.4,
`v15.py` and `tests/test_v1_5.py` to 1.5, `v16.py` and `tests/test_v1_6.py` to 1.6).

> This project started as the **Finance Calculator** capstone of the HyperionDev Software Engineering Bootcamp —
> a console program with an investment calculator and a bond repayment calculator. The original formulas are
> still used and covered by tests. The improved console program is in `console_version/`.
>
> Designed and developed by **Jean Michel Mujyambere** · [github.com/Mujyambere70](https://github.com/Mujyambere70)
> · live: **https://calcwise.fly.dev**

## Version 1.6: one website in eight sections

CalcWise is one website, not a set of apps. After the first 1.6 release some services were in two or three places
(QR codes in the QR maker, in the Generators and in the scanner; currency in the converter and in MarketPulse; the
50/30/20 budget in the calculator and in the money tracker), and the menu had an "Apps" list next to the calculators.
The redesign puts **every service in exactly one section** (`sections.py`), and the menu, the home page, the section
pages, the search, the footer and the bar of the current section are all made from that one list.

| Section | Services |
|---|---|
| 💰 **Save & invest** | investment, savings goal, retirement, inflation, compare two plans, What if? |
| 🏠 **Loans & home** | home loan, personal & car loan, debt payoff, rent or buy, home price from nearby sales |
| 👛 **Budget & spending** | money tracker, budget planner (50/30/20), split a bill, break-even for a small shop |
| 🧾 **Tax** | salary tax for Rwanda, Russia, Kenya, Uganda, Tanzania, Nigeria, India; VAT / GST |
| 📈 **Markets & currency** | currency converter, prices & watch list (with a small converter), money news |
| 🔳 **QR codes & scanning** | make a QR code, read a QR code or barcode (`/qr/read`), document & receipt scanner |
| 🎟️ **Events & tickets** | my events, tickets, the door scanner |
| 🧰 **Tools & learning** | scientific calculator, linear equations, matrix, quadratic; amount in words, GPA, BMI, age, subnets; passwords, OTP & test data; computer vision lab |

- **Menu:** Money (four sections in one big menu) · Markets & currency · QR & scan · Events · Tools · Find.
- **Home:** a search box that finds any service while you type, popular shortcuts and one tile per section.
- **`/services`:** all 41 services with a filter; **`/services/<section>`:** a page for each section.
- **Section bar:** on every service page, the other services of the same section are one click away.
- **Works with:** links between services that belong together (budget planner ↔ money tracker, rent or buy ↔ home
  price, converter ↔ prices, loans → compare, salary tax → budget, scanner → money tracker).
- **Merged:** the QR reader left the scanner and the second QR maker left the Generators (one place for QR codes);
  the prices page has a converter; any month of the money tracker opens in the budget planner with its real numbers.
- **Old addresses still work:** `/apps` → `/services`, `/tools` → `/services/tools`, `/scan?mode=qr` → `/qr/read`,
  `/generators/qr` → `/qr` (301).
- Plain names instead of app names (Prices & watch list, Document & receipt scanner, Events & tickets, Computer vision
  lab), new styles in `static/site.css`, search in `static/sections.js`, light and dark mode, translated into Russian
  and French. Files have a new cache version (`?v=1.6.1`), so browsers load the new design at once.
- **Checks after the redesign:** 376 tests on SQLite and PostgreSQL, release check 1,905 pages, axe 129 pages, phone
  check 53 pages, all with 0 problems.

## What is new in version 1.6

| | Version 1.6 |
|---|---|
| **One super app** | `/apps` shows every part; an **Apps** menu in the top bar and the footer; each part can be switched off on the Settings page (group "Super app"); *Back office → Super app* shows the numbers, the market sources and their last errors, a price-file upload and the news feeds |
| **Everyday tools** | `quick.py`, `words.py`, `mathtools.py`. **Split a bill** (tip, equal parts or shares, rounding up) · **GPA** (US 4.0, Nigeria 5.0, India 10, Russia 5) · **BMI** with the WHO groups · **exact age** (leap days) · **break-even** for a small shop · **IPv4 subnets** (network, broadcast, hosts, equal smaller subnets) · **home price from nearby sales** (least squares on size and rooms, or the median price per m² with fewer than 5 sales) with a link into *Rent or buy* · **amount in words** for cheques (English, Indian English with lakh and crore and Indian commas, Russian with the right endings, French) in 10 currencies · **linear systems** (Gauss-Jordan), **inverse and determinant**, **quadratic equations**, all with exact fractions and every step. Every result can be shared: the inputs are in the address |
| **Money tracker** | `money.py`. Write down what you spend (13 categories, each a need, a want or savings) or add it from a scanned receipt. Each month is compared with the **50/30/20 rule** of the budget calculator: bars, what is left, simple advice, the month as CSV (safe against spreadsheet formulas). Works without an account; signing in moves the entries into the account |
| **MarketPulse** | `market.py`. Watch list (up to 20 symbols), a 180-day chart with 20- and 50-day averages, returns, volatility, biggest fall, and **four learning models** (tomorrow = today, 5-day average, straight line, drift), each tested **walk-forward on the last 60 days** so you see that prices are mostly a surprise. Crypto from **Coinbase** (no key), shares from **Alpha Vantage** (free key, optional), any other market from a **price file** the administrator uploads. **Money news** from the Fed and the ECB (RSS / Atom read safely with `defusedxml`) with a **mood score** from a word list that understands "not" |
| **ScanIt** | `static/scan.js`, `scanpdf.py`. Take a photo or use the live camera: the page is **found and straightened** (OpenCV.js), made black and white or grey, the text is read with **Tesseract.js** (English, Russian, French), **QR codes and barcodes** are decoded, and the pages become **one PDF** (A4 or the size of the photo, optional watermark and password). A receipt gives the **total, currency, date, shop and category**, which go into the Money tracker after you check them |
| **EventPass** | `events.py`. Make an event, add guests one by one or many at once; every guest gets a **ticket page with a QR code**, answers yes or no, sees the table and seat, adds the event to a calendar (`.ics`) and can **chat** with the others. Invitations and table cards as **PDF**, guests as CSV, an optional public sign-up page, reminders the day before. At the door a **secret link** turns any phone into a **scanner**: welcome, already inside, wrong event, unknown ticket; the organizer sees arrivals live |
| **VisionLab** | `static/vision.js`. Nine tools on an example picture, your own picture or the live camera: five basic functions, find a colour (HSV), **shapes and corners**, bird view (perspective), **measure objects on A4 paper**, **faces and eyes** (Haar cascades), cartoon and pencil sketch, **main colours** (k-means) and bigger-and-sharper. Every tool lists the OpenCV functions it uses |
| **Security** | The camera is allowed only on the pages that need it; `'wasm-unsafe-eval'` / `'unsafe-eval'` only on the pages that run OpenCV or Tesseract; the libraries are **served from the site** (no CDN), compressed; door links and tickets are long random codes; a check-in is one atomic update (two doors cannot let the same ticket in twice); chat and sign-up have rate limits; the organizer can hide messages |
| **Fixes** | A GPA shown as 3.70 was placed in the wrong honours range (the raw value was 3.6999…); the US honours ranges now follow the usual cum laude / magna / summa limits · MarketPulse counted rows instead of calendar days (for crypto "1 week" was 5 days and "1 year" about 8 months); Coinbase prices now come for 400 days in two parts and volatility uses the real number of closes per year · a bill split by shares now adds up exactly to the bill · the break-even safety margin uses the exact break-even point |
| **Checks** | **369 tests** (60 new) on SQLite and PostgreSQL; release check **1,809 pages, 0 problems**; axe **119 pages, 0 problems**; phone check **50 pages, none wider than a 390-pixel phone**; bandit: no medium or high issue; in a real browser: the shapes and measures of the example sheet, a receipt photo read with 92-95 % confidence, a QR photo decoded, a door scan with a fake camera |

Optional secret of 1.6 (free to leave out; without it share prices are not fetched, crypto still works):

```bash
fly secrets set ALPHAVANTAGE_KEY="..." --app calcwise        # free key from alphavantage.co (25 requests a day)
```

The camera works only over **https** (the live site) or on `localhost`. OpenCV.js, Tesseract.js with three
languages, jsQR and three Haar cascades add about **13 MB** to the project (`static/vendor/`, see `LICENSES.txt`);
the browser downloads them only on the pages that use them.

## Screenshots (version 1.6)

| | |
|---|---|
| ![Home: search and the eight sections](screenshots/v1_6/home.jpg) | ![The Money menu with four sections](screenshots/v1_6/menu_money.jpg) |
| ![All services with a filter](screenshots/v1_6/services.jpg) | ![Section bar and "works with" on a tax page](screenshots/v1_6/section_bar.jpg) |
| ![Tools & learning section](screenshots/v1_6/section_tools.jpg) | ![Read a QR code or barcode](screenshots/v1_6/qr_read.jpg) |
| ![Amount in words with lakh and crore](screenshots/v1_6/tool_words.jpg) | ![Linear system with every step](screenshots/v1_6/tool_equations.jpg) |
| ![Money tracker against 50/30/20](screenshots/v1_6/money.jpg) | ![Prices, watch list, converter and news](screenshots/v1_6/markets.jpg) |
| ![Bitcoin chart and learning models](screenshots/v1_6/market_btc.jpg) | ![The scanner reads a receipt](screenshots/v1_6/scan_receipt.jpg) |
| ![An event for the organizer](screenshots/v1_6/event_admin.jpg) | ![A guest's ticket with QR code and chat](screenshots/v1_6/ticket.jpg) |
| ![The door scanner lets a guest in](screenshots/v1_6/door.jpg) | ![Computer vision lab measures objects on A4 paper](screenshots/v1_6/vision_measure.jpg) |

## What is new in version 1.5

| | Version 1.5 |
|---|---|
| **Administrator sign-in fixed** | Before, the `ADMIN_EMAIL` / `ADMIN_PASSWORD` secrets were used only for an **empty** database, so a later secret was ignored and the sign-in said "wrong password". Now a **new secret resets that account's password on the next start** (an unchanged secret changes nothing, so a password chosen in the back office stays). Forgot it? `fly secrets set ADMIN_PASSWORD="a-new-long-password" --app calcwise` |
| **SMS and WhatsApp alerts** | `sms.py`. *My account → SMS and WhatsApp*: the number is checked with a **6-digit SMS code** (only its SHA-256 is kept, 10 minutes, 5 tries, 3 codes an hour). Rate alerts then go by SMS and/or WhatsApp too. **Africa's Talking** (`AT_USERNAME`, `AT_API_KEY`, good prices in East and West Africa, free sandbox) or **Twilio** (`TWILIO_*`, also WhatsApp). The messages go through the same outbox with retries; above the **monthly limit** set on the Settings page they are kept, not sent. The back office shows the numbers masked and never shows a code |
| **Goal tracking** | `tracking.py`. A saved **savings goal, investment or retirement** plan gets *📊 Track my real savings*: each month you type what you really put aside (and, if you want, the real balance of the account). The page says **ahead / on track / behind**, by how much, **how much a month is needed from now on** to still reach the planned end, and draws plan and reality. A **monthly e-mail** with the progress is sent to those who ask for it |
| **Scheduled jobs and a separate worker** | `jobs.run_scheduled()` runs daily and monthly jobs (the plan e-mails; the weekly report) and remembers when they last did something. `worker.py` runs the same work as its own always-on process (`[processes]` in `fly.toml`, `fly scale count worker=1`); without it nothing changes. The launch checklist shows whether the worker lives |
| **Passkeys** | `passkeys.py` + `static/passkeys.js`. *My account → Passkeys → Add a passkey*; then *Sign in with a passkey*. Only the public key is kept. Checked: a one-time challenge (5 minutes), type, origin, the hash of the site name, "user present", the **ES256 or RS256 signature** and the counter (a copied passkey is refused). Without fingerprint / PIN the two-step code is still asked |
| **Widget and colours of the host site** | `/widget.js`: `<div data-calcwise="loan" data-lang="fr" data-currency="RWF" data-accent="#c2410c" data-theme="dark">` – a calculator **without a frame**, in a Shadow DOM, using the public API (which now speaks Russian and French with `?lang=`). The frame (`/embed/...`) takes `?accent=&bg=&card=&text=&radius=&font=&theme=` (only colours, a number and a font from a fixed list are accepted) and tells the page its height |
| **Salary tax without internet** | `static/offline_calc.js` now has the tax engine of `taxes.py`, line by line (bands, caps, before-tax contributions, reliefs, rebate and marginal relief, surcharge with relief, cess, net → gross, India's two regimes). The tables come from `/tax-tables.json` (with an ETag), which the service worker keeps. A test compares **284 salaries in 7 countries** with Python |
| **Launch** | E-mail check of new accounts (signed link, 7 days; alerts and plan e-mails only to confirmed addresses) · an e-mail when the account is used on a **new device** · `robots.txt`, `sitemap.xml`, `/.well-known/security.txt`, Open Graph pictures, `WebApplication` and `FAQPage` data · *Back office → Launch checklist* (20 checks: secrets, demo data, PostgreSQL, mail, SMS, worker, errors, legal pages, backup … and a test e-mail) |
| **Fixes** | On PostgreSQL the columns added by an upgrade as `REAL` were 4-byte floats (times rounded to about 2 minutes, e.g. the next try of an e-mail); they are now `DOUBLE PRECISION` and old ones are repaired at start · a wrong phone code was counted inside the transaction that its error undid (endless guessing) · a hidden label made the tracking table wider than a phone · GitHub Actions on Node.js 24 versions |
| **Checks** | **309 tests** (44 new) on SQLite and PostgreSQL; release check **1,515 pages, 0 problems**; axe **88 pages, 0 problems**; `tools/phone_check.py` **29 pages, none wider than a 390-pixel phone**; bandit: no medium or high issue |

Optional secrets of 1.5 (all free to leave out):

```bash
fly secrets set ADMIN_EMAIL="you@yourmail" ADMIN_PASSWORD="a-new-long-password" --app calcwise
fly secrets set SITE_URL="https://calcwise.fly.dev" SECURITY_CONTACT="you@yourmail" --app calcwise
fly secrets set AT_USERNAME="..." AT_API_KEY="..." --app calcwise                              # SMS (Africa's Talking)
fly secrets set TWILIO_ACCOUNT_SID="..." TWILIO_AUTH_TOKEN="..." TWILIO_FROM="+1..." TWILIO_WHATSAPP_FROM="+1..." --app calcwise
```

## Screenshots (version 1.5)

| | |
|---|---|
| ![SMS and WhatsApp alerts on My account](screenshots/v1_5/account_sms.jpg) | ![Goal tracking: behind the plan, with the chart](screenshots/v1_5/track_progress.jpg) |
| ![Goal tracking month by month](screenshots/v1_5/track_months.jpg) | ![Start tracking a saved plan](screenshots/v1_5/track_start.jpg) |
| ![Passkeys on My account](screenshots/v1_5/account_passkeys.jpg) | ![Sign in with a passkey](screenshots/v1_5/login_passkey.jpg) |
| ![Two widgets on a made-up shop website](screenshots/v1_5/widget_host.jpg) | ![Kenya salary tax without internet](screenshots/v1_5/tax_offline.jpg) |
| ![Launch checklist](screenshots/v1_5/admin_launch.jpg) | ![SMS and WhatsApp in the outbox, numbers masked](screenshots/v1_5/admin_outbox_sms.jpg) |

## Last part of version 1.4: sign-in with other accounts and calculators without internet

| | Version 1.4 |
|---|---|
| **Sign in with Google, Microsoft, Apple, Facebook, Yandex or GitHub** | `sso.py` + `social.py`. The buttons are on the sign-in and new-account pages, but **only for a provider whose keys are set** (Fly secrets). Google, Microsoft and Apple use OpenID Connect: the ID token is checked here (RS256 / ES256 signature with the provider's keys, issuer, audience, expiry, the nonce we sent); Facebook, Yandex and GitHub use OAuth 2 and their profile address. Always a random `state` and PKCE. A new person checks the name and language and the account is ready, **without a password**. A known account signs in at once, but **two-step sign-in is still asked**. An existing account is linked only when the provider **checked the e-mail**, and the owner gets an e-mail about it. *My account → Sign-in methods*: link more providers, remove one (never the last way in), choose a first password. The back office shows how each person signs in |
| **Calculators without internet** | `static/offline_calc.js` is the same maths as `calculators.py`, line by line: investment, home loan, personal loan, savings goal, retirement, inflation, debt payoff, rent or buy, budget and VAT. When the server cannot be reached, the page works out the answer on the phone and draws the chart and the table as usual. The service worker keeps these ten pages at install, so they open even if they were never visited. A test runs the JavaScript in Node.js and compares the answers for **360 inputs with the Python ones to the cent**, plus the error messages and Python's way of rounding halves |
| **Version names** | 1.1 ... 1.4 everywhere: code, pages, translations, README and report |
| **Checks** | 265 tests (30 new) on SQLite and PostgreSQL; release check 1,512 pages, 0 problems; axe 86 pages, 0 problems; bandit: no medium or high issue |

To switch a provider on (example: Google): in Google Cloud → APIs & Services → Credentials make an **OAuth client
ID** (web application) with the redirect address `https://calcwise.fly.dev/auth/google/callback`, then
`fly secrets set GOOGLE_CLIENT_ID="..." GOOGLE_CLIENT_SECRET="..." --app calcwise`. Microsoft: Entra ID → App
registrations, redirect `https://calcwise.fly.dev/auth/microsoft/callback`, `MICROSOFT_CLIENT_ID` and
`MICROSOFT_CLIENT_SECRET`. The other providers are listed at the top of `sso.py`.

## What is new in version 1.4

### The limitations of version 1.3, solved

| Limitation written for version 1.3 | Version 1.4 |
|---|---|
| E-mails were sent while the visitor waited (up to 15 s) | `mailer.send()` only **queues** the e-mail; a **background worker** (`jobs.py`, one thread per server process) sends it a moment later. A message is "claimed" in the database first, so two processes never send it twice |
| A failed e-mail was simply "failed" | **retries with back-off** after 1, 5, 15, 60, 240 … minutes (how many times is a setting); then "failed", and the administrator can press **Try again now**; a message stuck in "sending" is released after 5 minutes |
| Rate alerts by e-mail only | **Telegram**: My account → Connect Telegram gives a one-time code; `/start CODE` to the bot links the chat (webhook protected by a secret). The visitor chooses e-mail, Telegram or both; Telegram messages go through the same outbox with retries |
| Rate alerts were checked only when somebody opened the converter | the worker downloads rates every few minutes, so **alerts fire even when nobody visits the site** |
| India: no surcharge, no old regime | **surcharge** 10 / 15 / 25 % (old regime also 37 %) with **marginal relief** on every limit; **old regime** (2.5 L / 5 L / 10 L slabs, standard deduction 50,000, 87A rebate up to 12,500, the person's own 80C / 80D / HRA deductions); the page always works out **both regimes** and says which one leaves more money |
| Kenya and Uganda: no allowances or benefits in kind | **cash allowances** (taxed, no pension on them) and **benefits in kind** (Kenya: the first KES 5,000 a month is free, Tax Laws (Amendment) Act 2024); every rule can be changed in the tax editor |
| Fat tails had fixed parameters; no real index history | the **degrees of freedom are a field** (3 = many crashes … 30 = almost a bell curve), and a new model **"Real past years"**: a bootstrap of real yearly returns (S&P 500, US 10-year bonds or a 60/40 mix, 1928-2025, Damodaran / NYU Stern) plus a replay of **every real period** of the same length — worst, best and how many ended below the money put in. The administrator edits the data sets and can add new markets |
| Staff-changed translations needed a meaning check | **translation review**: translations by editors, and translations whose English text changed, wait for an administrator; until then visitors see English (a setting) |
| Hourly rates needed a paid key | **Coinbase** exchange rates (free, no key, every few minutes) on top of the daily sources, each checked against the daily rate (more than 15 % away = ignored); **Frankfurter (ECB)** when both daily sources are down |
| Future scope: Tanzania and Nigeria | **Tanzania** PAYE (NSSF before tax, SDL and WCF for the employer) and **Nigeria** (Nigeria Tax Act 2025: 0 % to 800,000, then 15-25 %, pension before tax, **rent relief** 20 % up to 500,000) |
| Future scope: a mobile app on the public API | the website **is the app**: install button, app shortcuts, an **offline page**, a new service worker; and **developer API keys** (600 calls a minute instead of 120, calls counted per key, revoke at any time) |
| Future scope: dynamic QR codes | a saved link QR can become **dynamic**: a short `/q/xxxxxxx` address in the code, the **target can be changed later**, **scans counted per day** (nothing about the person) |

### Not in any list, added because a finance website needs them

| Area | Version 1.4 |
|---|---|
| New calculators | **Debt payoff** (avalanche or snowball, roll-over of paid minimums, payoff month of every debt, interest saved by the extra money, both orders compared) · **Rent or buy** (net worth of owner vs renter who invests the difference, break-even year) · **Budget 50/30/20** · **VAT / GST** (add or take out, quantity, the same price at other rates) — all with charts, tables, CSV, PDF, saving; rent-or-buy can be compared and both are on What if? |
| Saved calculations | **notes and tags**, a search box and tag filter, and a **read-only share link** that can be switched off again |
| Other websites | **embed** any calculator with an `<iframe>` (only `/embed/...` may be framed; it uses the public API, so no cookies are needed) |
| Look | **dark mode** (the setting of the phone or a button; checked with axe for contrast) |
| Back office | dashboard **chart of the last 30 days** (calculations and visitors), e-mails waiting / failed, translations to check; **weekly report** e-mail to administrators on Monday; 10 new settings |
| Speed | **gzip** for pages, CSS, JS and JSON (about 4 × smaller), static files cached for a week with a version in their address, new database **indexes** |
| Database | **26 tables** (+ `return_sets`, `api_keys`, `qr_scans`) and 14 new columns; an older database is upgraded on start, also the rules of its tax tables (never overwriting what an editor changed) |
| Checks | **235 tests** (64 new) on SQLite and PostgreSQL, release check **1,488 pages**, axe **86 pages** + 6 pages in dark mode, 0 problems; bandit: no medium or high issue |

## Screenshots (version 1.4)

| | |
|---|---|
| ![Debt payoff planner](screenshots/v4/debt_payoff.jpg) | ![Rent or buy](screenshots/v4/rent_vs_buy.jpg) |
| ![Budget 50/30/20](screenshots/v4/budget.jpg) | ![VAT calculator](screenshots/v4/vat.jpg) |
| ![India old and new regime](screenshots/v4/tax_in_old.jpg) | ![Nigeria tax](screenshots/v4/tax_ng.jpg) |
| ![Real past years](screenshots/v4/invest_history.jpg) | ![Dark mode, Kenya with benefits in kind](screenshots/v4/dark_tax_ke.jpg) |
| ![Saved calculations with notes and tags](screenshots/v4/saved_notes.jpg) | ![Dynamic QR code](screenshots/v4/qr_dynamic.jpg) |
| ![Telegram and API keys](screenshots/v4/account_tg_keys.jpg) | ![Embedded on another website](screenshots/v4/embed.jpg) |
| ![Back office dashboard](screenshots/v4/admin_dashboard.jpg) | ![Translation review](screenshots/v4/admin_review.jpg) |
| ![Past returns editor](screenshots/v4/admin_returns.jpg) | ![E-mails and Telegram outbox](screenshots/v4/admin_outbox.jpg) |
| ![Sign in with Google, Microsoft, Apple, Facebook, Yandex or GitHub](screenshots/v4/login_sso.jpg) | ![First sign-in: almost done](screenshots/v4/auth_complete.jpg) |
| ![Sign-in methods on the account page](screenshots/v4/account_signin.jpg) | ![Sign-in methods in the back office](screenshots/v4/admin_user_logins.jpg) |
| ![Loan worked out with no internet](screenshots/v4/offline_loan.jpg) | ![Debt planner offline, in Russian](screenshots/v4/offline_debt_ru.jpg) |
| ![The no-internet page](screenshots/v4/offline_page.jpg) | ![Offline answer on a phone](screenshots/v4/offline_phone.jpg) |

All people, shops and e-mails in the screenshots are fictional.

## What is new in version 1.3

Version 1.3 solves every limitation written for version 1.2 and many more found when using it.

| Area | Version 1.2 | Version 1.3 |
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

## Screenshots (version 1.3)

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

A database of version 1.2 is upgraded when the app starts (new tables, new columns, the new tax countries).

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
4. Optional: `fly secrets set OXR_APP_ID="..."` for hourly exchange rates (version 1.4 already gets near-live free
   rates from Coinbase; switch it off on the Settings page if you prefer only the daily sources).
   Optional, **Telegram alerts** (version 1.4): make a bot with @BotFather, then
   ```bash
   fly secrets set TELEGRAM_BOT_TOKEN="..." TELEGRAM_BOT_NAME="YourBotName" TELEGRAM_WEBHOOK_SECRET="a-long-random-word" --app calcwise
   # tell Telegram where to send the messages (once; run it in your own terminal):
   curl "https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://calcwise.fly.dev/telegram/<SECRET>&secret_token=<SECRET>"
   ```
5. Optional, automatic deploys: in GitHub → Settings → Secrets → Actions add `FLY_API_TOKEN`
   (made with `fly tokens create deploy -x 999999h`). Every push to `main` runs the tests and then deploys.

`fly.toml` sets `CALCWISE_DEMO=0`, so the demo people are **not** created online. `SECRET_KEY` is optional: without
it, one random key is made and kept in the database, so all machines share it. Without `SMTP_*` the e-mails stay
in **Admin → E-mails** (nothing is lost, nothing is sent).

## The back office (/admin)

| Page | What the staff can do |
|---|---|
| Dashboard | uses in 30 days, accounts, rate alerts, new messages, age of the exchange rates, last changes, errors |
| **My profile** (v1.3) | own name, e-mail, phone, job title, language, photo, notes, password, 2-step sign-in, sign out everywhere |
| Website texts | home page title and text, footer line, notes under results, contact text and e-mail, rates note, default currency, quick currency pairs — with translations and history |
| Pages · FAQ · Notices | pages with safe formatting, questions and answers, coloured notices with dates — with translations and history |
| Calculators | title, menu name, tagline, label / help / default value of every field, hide a calculator |
| Tax tables | bands, contributions (with `max …` and `before tax`), **rules** (relief, deduction, rebate limit + marginal relief, cess), valid-from, source, history |
| **Translations** (v1.3) | change any Russian or French word of the interface; empty = back to the built-in text |
| **QR codes** (v1.3) | switch each of the 37 kinds on/off *(admin)*, default colour, codes made and saved per kind |
| Messages | inbox, status, note, **answer by e-mail**, delete |
| Exchange rates · Usage | rates, alerts, uses per day and tool, **unique visitors** |
| Accounts *(admin)* | search, open an account and change **everything** (see the table above) |
| **Saved data** *(admin, v1.3)* | all saved calculations and QR codes, filter by calculator, bulk delete |
| Staff *(admin)* | add staff, open a staff member and change everything |
| **Settings** *(admin, v1.3)* | the 27 site settings and the logo |
| **E-mails** *(admin, v1.3)* | the outbox (reset links, alerts, answers, tests) with status, send a test e-mail |
| Backup *(admin)* | content **and site settings** as JSON, restore from a file |
| Audit log *(admin)* | who changed what and when, failed sign-ins, server errors |

Website editors see the content pages, Translations and QR codes (read-only switches); administrators see everything.
The last administrator can never be deleted, demoted or switched off.

## Calculators

| Calculator | You enter | You get |
|---|---|---|
| **Investment** | initial deposit, monthly deposit, rate, years, compounding, inflation, tax on interest, volatility, **normal or fat tails** (v1.3) | final value, value after tax and in today's money, range of outcomes, year table |
| **Home loan (bond)** | price, deposit, rate, period, extra payment, first payment, tax, insurance, income | repayment, total cost, interest, payoff date, savings, affordability, schedule |
| **Loan / EMI** | amount, rate, months, processing fee | EMI, interest, APR, schedule |
| **Savings goal** · **Retirement** · **Inflation** | goal / ages / price, rate, years … | saving per month, savings at retirement, future price … |
| **Tax Rwanda / Russia** (v1.2) | salary, gross or net, per month or year | net, tax, contributions, average and marginal rate, employer cost, bands |
| **Tax Kenya · Uganda · India** (v1.3) | salary, gross or net, per month or year | the same, plus taxable income, before-tax contributions, relief, deduction, rebate and cess where the country uses them |
| **What if?** (v1.3) | calculator, value to change, from, to | 13 results on a chart and in a table |
| **Debt payoff** (v1.4) | debts (name, balance, rate, minimum), extra money, avalanche or snowball, first payment | debt-free date, interest, order and month of every debt, the other order, interest saved |
| **Rent or buy** (v1.4) | price, deposit, loan rate and period, rent, growth of rent / home value / investments, owner, buying and selling costs, years | net worth both ways each year, break-even year, monthly repayment |
| **Budget 50/30/20** (v1.4) | take-home pay, needs, wants, savings | shares against the guide, money not planned, advice |
| **VAT / GST** (v1.4) | amount, rate (presets), add or take out, quantity | net, VAT, gross, totals, the price at other rates |
| **Tax Tanzania · Nigeria** (v1.4) | salary (+ allowances / rent) | as the other tax pages, with rent relief for Nigeria |
| Investment (v1.4) | + **real past years** (data set) and **how fat the tails are** | + worst / best real period, real periods below the deposits |

Every calculator: results while you type, errors next to the field, 157 currencies, the answer in a second currency,
save, share link, CSV, PDF report, print, compare two plans.

### Tax tables used (check before you rely on them)

| Country | Bands | Contributions and rules | Example (checked) | Source |
|---|---|---|---|---|
| Rwanda (monthly PAYE) | 0 % to 60,000 · 10 % to 100,000 · 20 % to 200,000 · 30 % above | RSSB pension 6 % + 6 % (2025–26); 7 % + 7 % (2027) | 500,000 → net 356,000 (2026) | Rwanda Revenue Authority |
| Russia (yearly NDFL, 2025) | 13 % to 2.4 M · 15 % to 5 M · 18 % to 20 M · 20 % to 50 M · 22 % above | — | 6 M → 882,000 | Federal Tax Service |
| Kenya (monthly PAYE) | 10 % to 24,000 · 25 % to 32,333 · 30 % to 500,000 · 32.5 % to 800,000 · 35 % above | NSSF 6 % + 6 % (max 6,480 each, from Feb 2026), SHIF 2.75 %, housing levy 1.5 % + 1.5 % — all before PAYE; personal relief 2,400 | 100,000 → PAYE 19,308.35, net 70,441.65 | KRA; RSM (NSSF) |
| Uganda (monthly PAYE, 1 July 2026) | 0 to 335,000 · 20 % to 410,000 · 25 % to 485,000 · 30 % above · + 10 % above 10 M | NSSF 5 % + 10 % (not before tax) | 1,000,000 → 188,250 | Income Tax (Amendment) Act 2026 / URA; PwC (NSSF) |
| India (yearly, new regime FY 2025-26, unchanged by Budget 2026) | 0 to 4 L · 5 % · 10 % · 15 % · 20 % · 25 % (to 24 L) · 30 % above | standard deduction 75,000; 87A rebate to 12 L taxable with marginal relief; **surcharge (v1.4)** 10 % > 50 L, 15 % > 1 Cr, 25 % > 2 Cr with marginal relief; cess 4 % | 15 L → 97,500; 12.75 L → 0; 13 L → 26,000; 50.85 L → 11,33,600 (surcharge 7,000 after relief) | Income Tax Department |
| India old regime (v1.4, below 60) | 0 to 2.5 L · 5 % to 5 L · 20 % to 10 L · 30 % above | standard deduction 50,000; 87A rebate up to 12,500 (taxable ≤ 5 L); own deductions (80C …); surcharge 10 / 15 / 25 / 37 %; cess 4 % | 15 L − 1.5 L deductions → 2,10,600 | incometaxindia.gov.in (tax rates) |
| Kenya (v1.4 additions) | — | allowances taxed; benefits in kind free up to KES 5,000 a month | 100,000 + 10,000 allowance + 8,000 benefits → taxable 102,750 | KPMG on the Tax Laws (Amendment) Act 2024 |
| Tanzania (monthly PAYE, v1.4) | 0 to 270,000 · 8 % to 520,000 · 20 % to 760,000 · 25 % to 1 M · 30 % above | NSSF 10 % + 10 % (employee part before PAYE); SDL 3.5 % and WCF 0.5 % employer only | 1,500,000 → PAYE 233,000 | PwC Worldwide Tax Summaries |
| Nigeria (yearly, from 1 Jan 2026, v1.4) | 0 % to 800,000 · 15 % to 3 M · 18 % to 12 M · 21 % to 25 M · 23 % to 50 M · 25 % above | pension 8 % + 10 % (before tax); rent relief 20 % of rent, max 500,000 | 6 M, rent 1.2 M → 740,400 | Nigeria Tax Act 2025; PwC |

## QR code maker (/qr, version 1.3)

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
If one source is down, the other is enough. The server downloads again **at most once an hour** (version 1.3: the administrator sets the minutes on the Settings page; `FX_TTL` in seconds still wins if it is set),
so it never hits the sources' rate limits; results are saved in SQLite, so **without internet the last saved rates
are still used**. History days are cached forever (old rates never change).

> Free sources publish **mid-market rates once a day** — real money changers and banks add their margin.
> **Version 1.2:** set `OXR_APP_ID` (an Open Exchange Rates key) and the server uses **hourly** rates from that paid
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
| **QR code** (v1.2) | A quick link / text / Wi-Fi code. The full **QR code maker** (version 1.3, 37 kinds) is at **/qr** - see below. |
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
| Inflation (v1.2) | `future = today × (1 + i)^years`, doubling ≈ `ln 2 ÷ ln(1 + i)` |
| Progressive tax (v1.2) | every rate applies only to the part of the taxable income inside its band; net → gross by bisection |
| Tax rules (v1.3) | contribution = `min(G × rate, cap)`; taxable = `G − before-tax contributions − deduction`; rebate: 0 tax up to the limit, marginal relief `tax ≤ taxable − limit`; then − relief, + cess |
| Range of outcomes (v1.2/v1.3) | Monte Carlo, 1,000 futures, fixed seed; monthly return normal `N(r, σ/√12)` or Student-t with 4 degrees of freedom scaled to the same σ |
| IBAN / GTIN checks (v1.3) | IBAN: moved digits mod 97 = 1; GTIN: `(10 − Σ dᵢ·(3 or 1) mod 10) mod 10` |
| Surcharge with marginal relief (v1.4) | `tax + surcharge ≤ (tax + surcharge at the limit) + (income − limit)` |
| Real past years (v1.4) | bootstrap: every simulated year is a real year picked at random, monthly rate `(1 + R)^(1/12) − 1`; plus every real window of *n* years |
| Debt payoff (v1.4) | each month: interest `B·r/12` on every debt, the minimums, then the rest of the budget to the first debt by rate (avalanche) or balance (snowball) |
| Rent or buy (v1.4) | owner = `value·(1 − selling) − loan left + invested savings`; renter = `(deposit + buying costs) grown + monthly difference invested` |
| VAT (v1.4) | add: `gross = net·(1 + v)`; take out: `net = gross ÷ (1 + v)` |
| E-mail retries (v1.4) | wait 1, 5, 15, 60, 240, 720, 1440 … minutes |

## Public API

| Method | Address | What it does |
|---|---|---|
| GET | `/api/v1/calculators` | every calculator and its fields |
| POST | `/api/v1/calc/<kind>` | run a calculator; send the fields as JSON |
| GET | `/api/v1/tax/KE?amount=100000` | salary tax for RW, RU, KE, UG, IN, TZ or NG (`amount_type`, `period`, `allowances`, `benefits`, `rent`, `regime`, `own_deductions` optional) |
| GET | `/api/v1/rates` | exchange rates of today (base USD) |
| GET | `/api/openapi.json` | OpenAPI 3.0 description |

No key is needed: the calls per minute per network are set on the Settings page (120 by default, then `429`).
Version 1.4: with a free **developer key** from My account (header `X-API-Key: cw_…`) a program may make 600 calls a
minute; only a SHA-256 of the key is kept, the calls are counted and the key can be revoked.

## Languages

The pages are written in English; `i18n.py` translates every page — **also the back office** since version 1.3 —
into Russian or French with `translations/ru.json` and `fr.json` (2,032 texts each since version 1.4; exact texts and patterns such as
`{0} months`, patterns may contain patterns). Names of countries and currencies come from CLDR through Babel.
Content written by the editor is translated in the back office, and the staff can change any interface word on the
Translations page (kept in the database). Version 1.4: what an editor translates waits on the **Translation review**
page until an administrator approves it, and a translation whose English text changed goes back there too.

```bash
python tools/collect_strings.py --lang=ru     # texts that still have no translation (public site and back office)
python tools/build_catalogs.py                # add tools/tr/*.tsv (English, Russian, French) to the catalogs
```

## Tests and checks

```bash
python -m unittest discover -s tests          # 376 tests (SQLite)
TEST_DATABASE_URL=postgresql://user@host/testdb python -m unittest discover -s tests   # the same on PostgreSQL
python tools/release_check.py                 # opens every page as 4 kinds of user, also in Russian and French
python tools/a11y_check.py path/to/axe.min.js # accessibility audit (axe-core, WCAG 2.1 AA)
python tools/phone_check.py                   # (1.5) no page wider than a 390-pixel phone (50 pages in 1.6)
```

| Test file | Tests | What |
|---|---|---|
| test_calculators.py | 22 | the original formulas, schedules, extra payments, APR, goal, retirement |
| test_app.py | 12 | pages, API, CSRF, private saved calculations |
| test_generators.py | 14 | RFC test vectors for TOTP / HOTP, passwords, emails, every country |
| test_rates.py | 13 | both sources, one down, mirror, cache, offline, history |
| test_scientific.py | 14 | the scientific parser |
| test_v2.py | 55 | Rwanda / Russia tax, inflation, Monte Carlo, compare, back office, translations, accounts, PDF, API, limits, backups |
| test_v4.py | 64 | outbox with retries, back-off, claims, weekly report; Telegram link, webhook secret, alerts; Tanzania, Nigeria, India surcharge and old regime, allowances and benefits; real past years and data sets; debt payoff, rent or buy, budget, VAT; dynamic QR codes; notes, tags and share links; embed and CSP; API keys; Coinbase and Frankfurter; translation review; gzip, caching, PWA, dark mode, dashboard, indexes |
| test_v3.py | 41 | Kenya / Uganda / India examples, caps and rules, fat tails, 37 QR kinds, payloads, formats, logo, batch, saving, settings, logo upload, maintenance, limits, backup, e-mail rules, reset links, replies, own profile and photo, sign out everywhere, staff and account pages, saved data, translations, What if?, visitors, upgrade of a v1.2 database |
| test_v1_4.py | 30 | sign-in with Google & co: buttons only with keys, state, nonce, PKCE, new account without password, link only a checked e-mail and tell the owner, forged and expired answers, wrong signature, `alg: none`, GitHub and Yandex profiles, Apple's ES256 secret, last way in, two-step still asked, switched-off accounts, Apple's POST, closed sign-up; the ten calculators without internet against Python (Node.js), errors and rounding; the service worker; the version names |

| test_v1_5.py | 44 | administrator password from the secrets; SMS rules, Africa's Talking and Twilio requests, outbox, limit, test numbers, phone code (wrong, old, 5 tries), alerts by SMS and WhatsApp, masked numbers; goal tracking maths and pages, monthly e-mail once and only to confirmed addresses, scheduled jobs, worker; passkeys with a fake ES256 and RS256 device (other site, other origin, no user, false signature, copied counter, replay, other account, two-step); widget, API languages, embed colours; tax without internet against Python (Node.js); e-mail check, new device; exact times on PostgreSQL; robots, sitemap, security.txt, share tags, launch page |
| test_v1_6.py | 67 | amounts in words (Indian grouping, Russian endings, French rules, limits); linear systems with one / no / many solutions, inverse, determinant, quadratic; bill split to the cent, GPA scales and honours, BMI, leap-day age, break-even, subnets, home price; receipt totals in English, Russian and French with every number format; spreadsheet-safe CSV; market maths by calendar days, Coinbase in two parts, models, chart, mood with "not", RSS and Atom (and an XML entity bomb refused); scan PDF (pages, size, password, bad pictures, limits); every page of the super app, switching parts off; money pages and moving entries at sign-in; markets with a fake source; events: tickets, answers, seats, sign-up, chat, door check-in once, wrong event, CSV, PDF, `.ics`, reminders, other people's events refused |

Results of version 1.6: **376 tests pass on SQLite and on PostgreSQL**, release check **1,905 pages, 0 problems**,
accessibility **129 pages, 0 problems**, phone check **53 pages, 0 too wide**, bandit **no medium or high issue**.

## Project structure

```
calcwise/
├── app.py              Flask: pages, JSON API, accounts, forgotten password, QR, What if?, PDF, maintenance, visitors, security
├── admin.py            the back office: profile, staff, accounts, settings, translations, e-mails, QR, saved data, content, taxes …
├── api.py              public API v1 + OpenAPI description
├── store.py            everything in the database: content, history, translations, settings, outbox, reset links, visitors, QR; migrate()
├── accounts.py         visitor and staff accounts, profiles, photos, passwords, sessions, two-step sign-in, rate alerts
├── qrcodes.py          (v1.3) 37 kinds of QR codes, checks, styles, logo, PNG / SVG / PDF / EPS, ZIP
├── mailer.py           (v1.3) outbox + SMTP; never sends to test addresses; (v1.4) only queues
├── jobs.py             (v1.4) background worker: outbox with retries, Telegram, weekly report, rate alerts
├── telegram.py         (v1.4) Telegram bot: link code, webhook, messages
├── v4.py               (v1.4) dynamic QR codes, notes / share links, embed, Telegram webhook, offline page
├── sso.py              (v1.4) Google, Microsoft, Apple (OpenID Connect) and Facebook, Yandex, GitHub (OAuth 2): start, check the answer
├── social.py           (v1.4) sign-in pages, new accounts without password, linking, sign-in methods
├── v15.py              (v1.5) phone / SMS, goal tracking pages, passkeys, e-mail check, new device, widget, tax tables, robots, sitemap
├── sms.py              (v1.5) Africa's Talking and Twilio (SMS and WhatsApp), phone numbers
├── passkeys.py         (v1.5) WebAuthn: CBOR, COSE keys, registration and sign-in checks
├── tracking.py         (v1.5) plan against reality, catch-up amount, chart, monthly e-mail
├── worker.py           (v1.5) the background work as its own always-on process
├── sections.py         (v1.6) the eight sections: menu, home, section pages, search, section bar, works-with links
├── v16.py              (v1.6) the super app: apps page, tools, money, markets, scan, events, door, vision, vendor files, back office page
├── quick.py            (v1.6) bill split, GPA, BMI, age, break-even, IPv4 subnets, home price from sales
├── words.py            (v1.6) amounts in words: English, Indian English (lakh, crore), Russian, French
├── mathtools.py        (v1.6) linear systems, inverse, determinant, quadratic, with exact fractions and steps
├── money.py            (v1.6) receipts → total, currency, date, shop, category; expenses against 50/30/20
├── market.py           (v1.6) Coinbase / Alpha Vantage / price files, statistics, learning models, SVG chart, news and mood
├── events.py           (v1.6) events, guests, tickets, seats, chat, door check-in, .ics, invitation and table-card PDF
├── scanpdf.py          (v1.6) scanned pages → one PDF (size, watermark, password)
├── return_data.py      (v1.4) real yearly returns 1928-2025 (S&P 500, bills, bonds)
├── db.py               one database layer for SQLite and PostgreSQL (Neon), connection pool
├── calculators.py      finance maths (investment + Monte Carlo normal / fat tails, bond, loan, goal, retirement, inflation, compare)
├── taxes.py            tax engine: bands, caps, before-tax contributions, relief, deduction, rebate, cess, net → gross
├── pdfreport.py        PDF report (site name and footer from the Settings)
├── i18n.py             English / Russian / French, staff changes, CLDR names
├── rates.py, scientific.py, generators.py, forms.py, countries.py, currencies.py, demo_data.py
├── templates/          public pages (+ qr, whatif, forgot, reset, maintenance) + admin/ (+ settings, translations, outbox, qr, saved, user and staff pages)
├── static/             (v1.6) v16.css, cvlib.js, scan.js, vision.js, checkin.js, v16.js, vendor/ (OpenCV.js, Tesseract.js, jsQR, Haar cascades)
│                       style.css, app.js, offline_calc.js (v1.4, taxes v1.5), widget.js, passkeys.js (v1.5), qr.js, whatif.js, compare.js, conv.js, sci.js, gen.js, admin.js, pwa.js, sw.js, fonts, img
├── translations/       ru.json, fr.json
├── tools/              release_check, a11y_check, phone_check (v1.5), collect_strings, build_catalogs, tr/*.tsv
├── tests/              376 tests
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
secrets, never shown on a page. Version 1.4: API keys and dynamic-QR codes are random, keys are kept only as SHA-256
and shown once · the Telegram webhook needs a secret in its address and header · a dynamic QR code only sends to
`http(s)://` addresses (never `javascript:` or `localhost`) · only `/embed/...` may be shown in a frame on another
site (`frame-ancestors *`), every other page sends `X-Frame-Options: DENY` · a live rate more than 15 % from the
daily rate is not trusted. Version 1.4: provider keys only in Fly secrets · the ID token's signature, issuer,
audience, expiry and nonce are checked, `alg: none` is refused · a random `state` and PKCE on every sign-in · an
e-mail that the provider did not check never links to an existing account · two-step sign-in is still asked after
Google & co · the last way into an account cannot be removed. Version 1.5: passkeys keep only the public key; the
challenge is used once; origin, site name, signature and counter are checked · phone codes and e-mail-check links are
stored as hashes or signed, short-lived and limited · phone numbers are masked in the back office and codes never
shown · `security.txt` for people who find a problem · the administrator password can always be reset from the
Fly secrets. Version 1.6: photos are handled in the browser and never stored; the PDF pages are checked by Pillow and
joined in memory · camera permission and the WebAssembly rules only on the pages that need them · tickets and door
links are long random codes, a door link can be replaced, a check-in is atomic · news feeds are read with
`defusedxml` (no XML bombs) · CSV exports are safe against spreadsheet formulas · rate limits on scans, markets,
sign-up, chat and check-in.

## Limitations of version 1.6

- Share prices need the free Alpha Vantage key (25 requests a day, so prices are kept 12 hours); markets with no free
  source (for example the Rwanda Stock Exchange) need a price file uploaded by the administrator.
- The learning models are for learning: they are tested on the last 60 days and are not forecasts or advice.
- The news mood is a word list: it does not understand irony, numbers or the whole sentence.
- OCR is good on clear, printed receipts; handwriting and crumpled paper give mistakes, so the numbers are always
  shown to be checked before they are saved.
- The camera needs https; old phones can be slow with OpenCV.js (about 3 MB) and the OCR languages (about 9 MB),
  which are downloaded once and then kept by the browser.
- EventPass sends invitations and reminders by e-mail only (the SMS of 1.5 is not used for events yet); there is no
  payment for paid tickets.

## Limitations of version 1.5 (still true unless solved above)

- SMS and WhatsApp cost money at the provider; WhatsApp messages started by a business need an approved template
  outside the 24-hour window (the Twilio sandbox is fine for testing).
- The separate worker is ready but not switched on (an always-on machine, and Neon then never rests).
- Real past returns exist only for US markets in US dollars.
- Tax: India's surcharge on capital gains and the new-regime deductions for employers' NPS, Kenya's mortgage-interest
  and insurance reliefs, and Nigeria's NHF / NHIS are not modelled.
- Goal tracking follows savings goal, investment and retirement plans; a debt payoff plan cannot be tracked yet.
- Without internet: live rates, saving, PDF reports and the range of outcomes still need the server; the tax tables
  are those of the last visit with internet.
- Sign-in with Google & co works only after the owner registers the site with each provider; Apple needs a paid
  developer account. Passkeys need a browser and device that support them (all current ones do).

*CalcWise gives estimates for planning and learning — it is not financial advice.*

### Rwanda pension rollover
The Rwanda calculator accepts a payroll year (2025–2030) or defaults to the current year in Kigali. The annual result assumes the selected calendar year; archived calculations can keep their year. The original 6%+6% RSSB row is not overwritten: the calculator applies the [gazetted pension schedule](https://www.minijust.gov.rw/index.php?eID=dumpFile&f=112028&t=f&token=724ff6ab97acd76df79957470a21cd370d1f1632#page=4) at calculation time, including offline. Future rates remain subject to official review. Custom admin rates and other contributions are retained. Devices with an old installed service worker must reconnect once to receive the new version. No PAYE, pension base, or other contribution rules are changed.
