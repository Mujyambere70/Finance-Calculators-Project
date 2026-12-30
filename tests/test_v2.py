"""Tests of CalcWise version 1.2: site management, accounts, taxes, comparison, range of outcomes,
inflation, PDF, QR, translations, public API, limits, status and security headers."""

import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from support import fake_fetch, target  # noqa: E402

from app import create_app  # noqa: E402
from calculators import CalcError, calculate, compare, inflation, simulate  # noqa: E402
from store import DEFAULT_TAXES, StoreError, parse_bands, parse_contributions, render_body  # noqa: E402
from taxes import income_tax, progressive  # noqa: E402

RW = {"name": "Rwanda", "period": "month", "currency": "RWF", "bands": DEFAULT_TAXES["RW"]["bands"],
      "contributions": DEFAULT_TAXES["RW"]["contributions"], "valid_from": "2025-01-01", "source": "", "notes": ""}
RU = {"name": "Russia", "period": "year", "currency": "RUB", "bands": DEFAULT_TAXES["RU"]["bands"],
      "contributions": DEFAULT_TAXES["RU"]["contributions"], "valid_from": "2025-01-01", "source": "", "notes": ""}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(target(os.path.join(self.tmp.name, "t.db")), rate_fetch=fake_fetch)
        self.app.config["TESTING"] = True
        self.store, self.acc = self.app.store, self.app.accounts
        self.c = self.client()

    def tearDown(self):
        self.app.store.db.close()
        self.tmp.cleanup()

    def client(self):
        c = self.app.test_client()
        c.get("/")
        with c.session_transaction() as s:
            s["csrf"] = "tok"
        return c

    def post(self, url, data=None, client=None, **kw):
        return (client or self.c).post(url, data={"csrf_token": "tok", **(data or {})}, **kw)

    def api(self, url, body, client=None):
        return (client or self.c).post(url, json=body, headers={"X-CSRF-Token": "tok"})

    def staff(self, email="admin@calcwise.example", pw="admin2026"):
        c = self.client()
        r = self.post("/admin/login", {"email": email, "password": pw}, c)
        self.assertEqual(r.status_code, 302)
        with c.session_transaction() as s:
            s["csrf"] = "tok"
        return c

    def user(self, email="ana@mail.example", pw="secret123", client=None):
        c = client or self.client()
        r = self.post("/register", {"name": "Ana Test", "email": email, "password": pw, "password2": pw}, c)
        self.assertEqual(r.status_code, 302)
        with c.session_transaction() as s:
            s["csrf"] = "tok"
        return c


# ------------------------------------------------------------------ maths
class TestTaxes(unittest.TestCase):
    def test_rwanda_paye_example(self):
        r = income_tax({"amount": 300000, "payroll_year": "2026"}, RW)["summary"]
        self.assertEqual(r["tax"], 54000)                       # 40,000 x 10 % + 100,000 x 20 % + 100,000 x 30 %
        self.assertEqual(r["employee_contributions"], 18000)    # RSSB 6 %
        self.assertEqual(r["net"], 228000)
        self.assertEqual(r["employer_cost"], 318000)
        self.assertEqual(r["marginal_rate"], 30)

    def test_rwanda_below_threshold_pays_no_paye(self):
        self.assertEqual(income_tax({"amount": 60000, "payroll_year": "2026"}, RW)["summary"]["tax"], 0)

    def test_russia_2025_scale(self):
        r = income_tax({"amount": 6000000, "period": "year"}, RU)["summary"]
        self.assertEqual(r["tax"], 882000)                      # 312,000 + 390,000 + 180,000
        monthly = income_tax({"amount": 500000, "period": "month"}, RU)["summary"]
        self.assertEqual(monthly["tax_year"], 882000)

    def test_net_to_gross(self):
        r = income_tax({"amount": 228000, "amount_type": "net", "payroll_year": "2026"}, RW)["summary"]
        self.assertAlmostEqual(r["gross"], 300000, delta=1)

    def test_yearly_salary_with_monthly_table(self):
        r = income_tax({"amount": 3600000, "period": "year", "payroll_year": "2026"}, RW)["summary"]
        self.assertEqual(r["tax"], 648000)

    def test_progressive_rows(self):
        tax, rows = progressive(150000, [[60000, 0], [100000, 10], [None, 20]])
        self.assertEqual(tax, 14000)
        self.assertEqual([r["taxed"] for r in rows], [60000, 40000, 50000])

    def test_bad_input(self):
        with self.assertRaises(CalcError):
            income_tax({"amount": "abc"}, RW)
        with self.assertRaises(CalcError):
            income_tax({"amount": 1, "amount_type": "maybe"}, RW)

    def test_parse_bands_and_contributions(self):
        self.assertEqual(parse_bands("60000 0\n100000 10\nabove 30"), [[60000, 0], [100000, 10], [None, 30]])
        self.assertEqual(parse_bands("100 5")[-1], [None, 5])
        for bad in ("", "100 10\n50 20", "abc 1", "100 150", "above 10\n200 20"):
            with self.assertRaises(StoreError):
                parse_bands(bad)
        self.assertEqual(parse_contributions("RSSB pension; 6; 6"), [["RSSB pension", 6, 6, None, False]])  # v3: cap, before tax
        with self.assertRaises(StoreError):
            parse_contributions("x; 90; 1")


class TestNewMaths(unittest.TestCase):
    def test_inflation(self):
        s = inflation({"amount": 100000, "rate": 5, "years": 10})["summary"]
        self.assertAlmostEqual(s["future_price"], 162889.46, places=1)
        self.assertAlmostEqual(s["purchasing_power"], 61391.33, places=1)
        self.assertAlmostEqual(s["doubling_years"], 14.21, places=2)

    def test_inflation_errors(self):
        with self.assertRaises(CalcError):
            inflation({"amount": 0, "rate": 5, "years": 10})

    def test_monte_carlo_is_repeatable_and_ordered(self):
        a = simulate(1000000, 50000, 0.0064, 0.15, 10, 0.05)
        b = simulate(1000000, 50000, 0.0064, 0.15, 10, 0.05)
        self.assertEqual(a, b)                                    # fixed seed
        f = a["final"]
        self.assertLess(f["low"], f["mid"])
        self.assertLess(f["mid"], f["high"])
        self.assertLess(f["real_mid"], f["mid"])
        self.assertTrue(0 <= f["loss_chance"] <= 100)

    def test_investment_range_and_tax(self):
        r = calculate("investment", {"principal": 1000000, "monthly_deposit": 50000, "rate": 8, "years": 10,
                                     "volatility": 15, "tax_rate": 10})
        s = r["summary"]
        self.assertEqual(len(r["spread"]), 10)
        self.assertAlmostEqual(s["tax"], s["total_interest"] * 0.10, places=1)
        self.assertLess(s["range"]["low"], s["final_value"])
        no_vol = calculate("investment", {"principal": 1000, "rate": 8, "years": 3})
        self.assertIsNone(no_vol["spread"])

    def test_compare(self):
        out = compare("loan", {"amount": 500000, "rate": 11.5, "months": 48, "fee": 1.5},
                      {"amount": 500000, "rate": 10, "months": 60, "fee": 1})
        rows = {r["key"]: r for r in out["rows"]}
        self.assertEqual(rows["monthly_payment"]["better"], "b")    # smaller payment
        self.assertEqual(rows["total_interest"]["better"], "a")     # shorter loan, less interest
        with self.assertRaises(CalcError) as e:
            compare("loan", {"amount": "x"}, {})
        self.assertTrue(e.exception.field.startswith("a:"))

    def test_safe_markdown(self):
        html = render_body("## Title\n- **bold** <script>x</script>\n[link](https://example.com) [bad](javascript:alert(1))")
        self.assertIn("<h2>Title</h2>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn('href="javascript', html)                  # shown as plain text, never a link


# ------------------------------------------------------------------ the website
class TestPublic(Base):
    def test_new_pages(self):
        for url in ["/", "/calculator/inflation", "/calculator/tax-rw", "/calculator/tax-ru", "/compare", "/compare/bond",
                    "/faq", "/faq?q=APR", "/page/privacy", "/page/terms", "/contact", "/status", "/developers",
                    "/register", "/login", "/generators/password"]:
            self.assertEqual(self.c.get(url).status_code, 200, url)
        self.assertEqual(self.c.get("/compare/inflation").status_code, 404)
        self.assertEqual(self.c.get("/page/nope").status_code, 404)

    def test_security_headers(self):
        r = self.c.get("/")
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        page = r.get_data(as_text=True)
        self.assertNotIn("onclick=", page)
        self.assertNotIn("cdnjs", self.c.get("/generators").get_data(as_text=True))

    def test_tax_api_and_sentence(self):
        r = self.api("/api/calc/tax-rw", {"amount": "300000", "payroll_year": "2026"})
        self.assertEqual(r.json["summary"]["net"], 228000)
        self.assertIn("{gross}", r.json["sentence"])

    def test_compare_api(self):
        r = self.api("/api/compare/savings-goal", {"a": {"target": 1000000, "years": 2}, "b": {"target": 1000000, "years": 3}})
        self.assertEqual(r.status_code, 200)
        r = self.api("/api/compare/loan", {"a": {"amount": "x"}, "b": {}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("a:amount", r.json["errors"])

    def test_pdf(self):
        r = self.post("/api/pdf/investment", {"principal": "1000000", "rate": "8", "years": "10", "volatility": "15",
                                             "currency": "RWF"})
        self.assertEqual(r.mimetype, "application/pdf")
        self.assertTrue(r.data.startswith(b"%PDF"))
        r = self.post("/api/pdf/tax-ru", {"amount": "500000", "currency": "RUB"})
        self.assertTrue(r.data.startswith(b"%PDF"))

    def test_qr_made_on_server(self):
        r = self.api("/api/generate/qr", {"kind": "wifi", "ssid": "Cafe;Guest", "password": "p:w", "security": "WPA"})
        self.assertIn("<svg", r.json["svg"])
        self.assertTrue(r.json["data_uri"].startswith("data:image/png"))
        self.assertEqual(self.api("/api/generate/qr", {"kind": "text", "text": ""}).status_code, 400)
        self.assertEqual(self.api("/api/generate/qr", {"text": "x" * 1300}).status_code, 400)
        self.assertIn("<svg", self.api("/api/generate/totp", {}).json["svg"])

    def test_contact_form(self):
        r = self.post("/contact", {"name": "Eric", "email": "eric@mail.example", "topic": "Idea", "body": "Please add school fees."})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(any(m["name"] == "Eric" for m in self.store.messages()))
        r = self.post("/contact", {"name": "Eric", "email": "bad", "body": "Please add school fees."})
        self.assertEqual(r.status_code, 400)
        n = len(self.store.messages())
        self.post("/contact", {"website": "spam.example", "name": "Bot", "email": "b@b.example", "body": "buy buy buy buy"})
        self.assertEqual(len(self.store.messages()), n)               # robots fill the hidden field - ignored

    def test_contact_rate_limit(self):
        for _ in range(5):
            self.post("/contact", {"name": "Eric", "email": "eric@mail.example", "body": "A long enough message."})
        r = self.post("/contact", {"name": "Eric", "email": "eric@mail.example", "body": "A long enough message."})
        self.assertEqual(r.status_code, 429)

    def test_csrf_required(self):
        r = self.c.post("/api/calc/loan", json={"amount": 1000, "rate": 10, "months": 12})
        self.assertEqual(r.status_code, 400)

    def test_status_and_health(self):
        r = self.c.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json["ok"])
        names = [c["name"] for c in r.json["checks"]]
        self.assertIn("Database", names)

    def test_pwa(self):
        self.assertEqual(self.c.get("/manifest.webmanifest").json["name"], "CalcWise")
        r = self.c.get("/static/pwa.js")
        self.assertIn("serviceWorker", r.get_data(as_text=True))
        r.close()
        r = self.c.get("/sw.js")
        self.assertEqual(r.headers["Service-Worker-Allowed"], "/")
        r.close()


class TestPublicApi(Base):
    def test_calculators_list_and_calc(self):
        kinds = [c["kind"] for c in self.c.get("/api/v1/calculators").json["calculators"]]
        self.assertIn("tax-ru", kinds)
        r = self.c.post("/api/v1/calc/loan", json={"amount": 5000000, "rate": 16, "months": 36, "fee": 1.5})
        self.assertEqual(r.status_code, 200)                        # no CSRF token needed for the public API
        self.assertEqual(r.headers["Access-Control-Allow-Origin"], "*")
        self.assertEqual(self.c.post("/api/v1/calc/loan", data="x").status_code, 400)
        self.assertEqual(self.c.post("/api/v1/calc/nope", json={}).status_code, 404)

    def test_tax_get(self):
        r = self.c.get("/api/v1/tax/RW?amount=300000")
        self.assertEqual(r.json["summary"]["tax"], 54000)
        self.assertEqual(self.c.get("/api/v1/tax/XX?amount=1").status_code, 404)

    def test_openapi(self):
        spec = self.c.get("/api/openapi.json").json
        self.assertEqual(spec["openapi"], "3.0.3")
        self.assertIn("/api/v1/calc/{kind}", spec["paths"])

    def test_rate_limit(self):
        for _ in range(120):
            self.c.get("/api/v1/calculators")
        self.assertEqual(self.c.get("/api/v1/calculators").status_code, 429)

    def test_rates(self):
        r = self.c.get("/api/v1/rates")
        self.assertEqual(r.json["rates"]["RWF"], 1400.0)


class TestTranslations(Base):
    def test_russian_and_french_pages(self):
        self.c.get("/lang/ru?next=/")
        page = self.c.get("/").get_data(as_text=True)
        self.assertIn('lang="ru"', page)
        self.assertIn("Калькуляторы", page)
        self.assertIn("Калькулятор НДФЛ", self.c.get("/calculator/tax-ru").get_data(as_text=True))
        self.c.get("/lang/fr?next=/faq")
        self.assertIn("Questions et réponses", self.c.get("/faq").get_data(as_text=True))

    def test_messages_are_translated(self):
        self.c.get("/lang/ru?next=/")
        r = self.api("/api/calc/loan", {"amount": "x", "rate": 10, "months": 12})
        self.assertIn("Сумма кредита", r.json["errors"]["amount"])
        self.assertTrue(r.json and True)
        r = self.api("/api/calc/inflation", {"amount": 100, "rate": 5, "years": 3})
        self.assertIn("инфляции", r.json["sentence"])

    def test_js_catalog(self):
        js = self.c.get("/i18n/fr.js").get_data(as_text=True)
        data = json.loads(js[len("window.I18N="):-1])
        self.assertEqual(data["Share link copied."], "Lien copié.")
        self.assertIn("{0} months", data)
        self.assertEqual(self.c.get("/i18n/en.js").get_data(as_text=True), "window.I18N={};")
        self.assertEqual(self.c.get("/i18n/de.js").status_code, 404)

    def test_open_redirect_blocked(self):
        r = self.c.get("/lang/fr?next=//evil.example")
        self.assertEqual(r.headers["Location"], "/")

    def test_every_pattern_keeps_its_gaps(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for lang in ("ru", "fr"):
            with open(os.path.join(here, "translations", f"{lang}.json"), encoding="utf-8") as f:
                cat = json.load(f)
            for en, tr in cat.items():
                self.assertEqual(sorted(re.findall(r"\{\w+\}", en)), sorted(re.findall(r"\{\w+\}", tr)), en)


# ------------------------------------------------------------------ accounts
class TestAccounts(Base):
    def test_register_moves_browser_calculations(self):
        c = self.client()
        self.api("/api/saved", {"kind": "loan", "inputs": {"amount": 1000, "rate": 10, "months": 12}}, c)
        self.user(client=c)
        page = c.get("/saved").get_data(as_text=True)
        self.assertIn("Saved in your account", page)
        self.assertIn("Loan", page)
        other = self.client()                                          # another device, same account
        self.post("/login", {"email": "ana@mail.example", "password": "secret123"}, other)
        self.assertIn("Saved in your account", other.get("/saved").get_data(as_text=True))
        with self.store.connect() as con:
            self.assertEqual(con.execute("SELECT owner FROM saved").fetchone()[0][:2], "u:")

    def test_register_rules(self):
        r = self.post("/register", {"name": "A", "email": "a@mail.example", "password": "short", "password2": "short"})
        self.assertEqual(r.status_code, 400)
        self.user()
        r = self.post("/register", {"name": "B", "email": "ana@mail.example", "password": "secret123", "password2": "secret123"},
                      self.client())
        self.assertEqual(r.status_code, 400)

    def test_wrong_login(self):
        r = self.post("/login", {"email": "demo@calcwise.example", "password": "nope"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.c.get("/account").status_code, 302)

    def test_two_step_login(self):
        from generators import totp_state
        self.user()
        from accounts import new_totp_secret
        secret = new_totp_secret()
        uid = self.acc.login("ana@mail.example", "secret123")[0]["id"]
        code = totp_state({"secret": secret})["code"]
        self.acc.set_totp(uid, secret, code)
        c2 = self.client()
        r = self.post("/login", {"email": "ana@mail.example", "password": "secret123"}, c2)
        self.assertIn("6-digit code", r.get_data(as_text=True))
        self.assertNotIn("secret123", r.get_data(as_text=True))          # the password is not put in the page
        r = self.post("/login", {"code": "000000"}, c2)
        self.assertEqual(r.status_code, 400)
        r = self.post("/login", {"code": totp_state({"secret": secret})["code"]}, c2)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(c2.get("/account").status_code, 200)

    def test_rate_alert_fires(self):
        c = self.user()
        self.post("/account", {"action": "alert", "src": "USD", "dst": "RWF", "direction": "above", "target": "1300"}, c)
        self.post("/account", {"action": "alert", "src": "USD", "dst": "RWF", "direction": "below", "target": "1000"}, c)
        alerts = {a["direction"]: a for a in self.acc.alerts(self.acc.users()[0]["id"])}
        self.assertTrue(alerts["above"]["triggered_at"])                 # 1400 > 1300
        self.assertFalse(alerts["below"]["triggered_at"])
        self.assertEqual(alerts["above"]["last_rate"], 1400)
        self.post("/account", {"action": "alert", "src": "USD", "dst": "USD", "direction": "above", "target": "1"}, c)
        self.assertIn("two different currencies", c.get("/account").get_data(as_text=True))

    def test_export_and_delete(self):
        c = self.user()
        self.api("/api/saved", {"kind": "inflation", "inputs": {"amount": 100, "rate": 5, "years": 3}}, c)
        data = c.get("/account/my-data.json").json
        self.assertEqual(data["account"]["email"], "ana@mail.example")
        self.assertNotIn("password_hash", json.dumps(data))
        self.assertEqual(len(data["saved_calculations"]), 1)
        self.post("/account", {"action": "delete", "password": "wrong"}, c)
        self.assertEqual(len(self.acc.users("ana@")), 1)
        self.post("/account", {"action": "delete", "password": "secret123"}, c)
        self.assertEqual(self.acc.users("ana@"), [])
        with self.store.connect() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM saved").fetchone()[0], 0)

    def test_disabled_account_cannot_sign_in(self):
        self.user()
        uid = self.acc.users("ana@")[0]["id"]
        self.acc.set_disabled(uid, True, "test")
        r = self.post("/login", {"email": "ana@mail.example", "password": "secret123"}, self.client())
        self.assertEqual(r.status_code, 400)


# ------------------------------------------------------------------ back office
class TestBackOffice(Base):
    def test_login_required_and_roles(self):
        self.assertEqual(self.c.get("/admin").status_code, 302)
        ed = self.staff("editor@calcwise.example", "editor2026")
        for url in ["/admin", "/admin/texts", "/admin/pages", "/admin/faq", "/admin/notices", "/admin/calculators",
                    "/admin/calculators/bond", "/admin/taxes", "/admin/taxes/RU", "/admin/messages", "/admin/rates",
                    "/admin/usage", "/admin/me"]:
            self.assertEqual(ed.get(url).status_code, 200, url)
        for url in ["/admin/users", "/admin/staff", "/admin/backup", "/admin/audit", "/admin/backup.json"]:
            self.assertEqual(ed.get(url).status_code, 403, url)
        ad = self.staff()
        for url in ["/admin/users", "/admin/staff", "/admin/backup", "/admin/audit"]:
            self.assertEqual(ad.get(url).status_code, 200, url)

    def test_wrong_staff_password(self):
        r = self.post("/admin/login", {"email": "admin@calcwise.example", "password": "x"})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(any(a["action"] == "Failed staff sign-in" for a in self.store.audit_log()))

    def test_texts_and_translation(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        self.post("/admin/texts", {"hero_title": "Money made simple", "tr_ru_hero_title": "Деньги - это просто",
                                   "default_currency": "KES", "quick_pairs": "USD-KES, KES-UGX"}, ed)
        self.assertIn("Money made simple", self.c.get("/").get_data(as_text=True))
        self.assertIn('data-currency="KES"', self.c.get("/").get_data(as_text=True))
        self.assertIn('data-from="KES"', self.c.get("/converter").get_data(as_text=True))
        ru = self.client()
        ru.get("/lang/ru?next=/")
        self.assertNotIn("Деньги - это просто", ru.get("/").get_data(as_text=True))   # version 1.4: waits for a check
        self.post("/admin/review", {"item": [r["kind"] + "\x1f" + r["ref"] + "\x1f" + r["field"] + "\x1f" + r["lang"]
                                             for r in self.store.review_list()], "action": "approve"}, self.staff())
        self.assertIn("Деньги - это просто", ru.get("/").get_data(as_text=True))
        self.post("/admin/texts", {"quick_pairs": "USDRWF"}, ed)
        self.assertEqual(self.store.texts()["quick_pairs"], "USD-KES, KES-UGX")
        hist = self.store.history("text", "hero_title")
        self.assertEqual(hist[0]["data"]["value"], "Plan your money with confidence")
        self.post(f"/admin/history/{hist[0]['id']}/restore", {}, ed)
        self.assertEqual(self.store.texts()["hero_title"], "Plan your money with confidence")

    def test_pages_faq_notices(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        r = self.post("/admin/pages/new", {"slug": "school-fees", "title": "School fees", "body": "## Plan early\n- save **monthly**",
                                           "visible": "1", "in_footer": "1"}, ed)
        self.assertEqual(r.status_code, 302)
        page = self.c.get("/page/school-fees").get_data(as_text=True)
        self.assertIn("<strong>monthly</strong>", page)
        self.assertIn("/page/school-fees", self.c.get("/").get_data(as_text=True))       # footer link
        self.post("/admin/pages/school-fees", {"action": "translate", "lang": "fr", "title": "Frais scolaires", "body": "Bonjour"}, ed)
        fr = self.client()
        fr.get("/lang/fr?next=/")
        self.assertEqual(len(self.store.review_list()), 2)                               # version 1.4: title and text wait
        for r in self.store.review_list():
            self.store.review_decide(r["kind"], r["ref"], r["field"], r["lang"], True, "admin@calcwise.example")
        self.assertIn("Frais scolaires", fr.get("/page/school-fees").get_data(as_text=True))
        self.post("/admin/pages/school-fees", {"title": "School fees", "body": "x", "visible": ""}, ed)
        self.assertEqual(self.c.get("/page/school-fees").status_code, 404)              # hidden
        self.assertEqual(ed.get("/page/school-fees").status_code, 200)                  # staff can preview
        self.post("/admin/pages/school-fees", {"action": "delete"}, ed)
        self.assertIsNone(self.store.page("school-fees"))
        self.assertEqual(self.post("/admin/pages/new", {"slug": "Bad Slug!", "title": "x", "body": "y"}, ed).status_code, 400)

        self.post("/admin/faq/new", {"question": "Is CalcWise free?", "answer": "Yes, always.", "topic": "General",
                                     "position": "0", "visible": "1"}, ed)
        self.assertIn("Is CalcWise free?", self.c.get("/faq").get_data(as_text=True))
        self.assertIn("Is CalcWise free?", self.c.get("/faq?q=free").get_data(as_text=True))
        self.assertNotIn("Is CalcWise free?", self.c.get("/faq?q=zzzz").get_data(as_text=True))

        self.post("/admin/notices", {"title": "New", "body": "Tax calculators are here.", "style": "offer", "visible": "1"}, ed)
        self.assertIn("Tax calculators are here.", self.c.get("/").get_data(as_text=True))
        self.post("/admin/notices", {"title": "Old", "body": "Ended notice.", "style": "info", "visible": "1",
                                     "starts": "2020-01-01", "ends": "2020-01-31"}, ed)
        self.assertNotIn("Ended notice.", self.c.get("/").get_data(as_text=True))

    def test_calculator_settings(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        self.post("/admin/calculators/loan", {"c_title": "Car loan calculator", "f_rate_label": "Bank rate",
                                              "f_rate_default": "14", "f_months_help": "Most car loans: 36-60 months."}, ed)
        page = self.c.get("/calculator/loan").get_data(as_text=True)
        self.assertIn("Car loan calculator", page)
        self.assertIn("Bank rate", page)
        self.assertIn('value="14"', page)
        self.assertIn("Most car loans", page)
        self.post("/admin/calculators/loan", {"f_rate_default": "abc"}, ed)
        self.assertNotIn("abc", json.dumps(self.store.calc_settings()))
        self.post("/admin/calculators/inflation", {"hidden": "1"}, ed)
        self.assertEqual(self.c.get("/calculator/inflation").status_code, 404)
        self.assertNotIn("/calculator/inflation", self.c.get("/").get_data(as_text=True))
        self.post("/admin/calculators/loan", {"reset": "1"}, ed)
        self.assertIn("Personal &amp; car loan", self.c.get("/calculator/loan").get_data(as_text=True))

    def test_tax_table_change_is_used_at_once(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        r = self.post("/admin/taxes/RW", {"bands": "60000 0\n100000 10\nabove 20", "contributions": "RSSB pension; 6; 6",
                                          "valid_from": "2027-01-01", "source": "https://www.rra.gov.rw"}, ed)
        self.assertEqual(r.status_code, 302)
        net = self.api("/api/calc/tax-rw", {"amount": 300000, "payroll_year": "2027"}).json["summary"]
        self.assertEqual(net["tax"], 44000)                        # 4,000 + 200,000 x 20 %
        r = self.post("/admin/taxes/RW", {"bands": "60000 0\n50000 10", "valid_from": "2027-01-01"}, ed)
        self.assertEqual(r.status_code, 400)
        r = self.post("/admin/taxes/RW", {"bands": "100 1", "valid_from": "2027-01-01", "source": "http://insecure.example"}, ed)
        self.assertEqual(r.status_code, 400)
        hid = self.store.history("tax", "RW")[0]["id"]
        self.post(f"/admin/history/{hid}/restore", {}, ed)
        self.assertEqual(self.api("/api/calc/tax-rw", {"amount": 300000}).json["summary"]["tax"], 54000)

    def test_messages_inbox(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        mid = self.store.messages()[0]["id"]
        self.post("/admin/messages", {"id": mid, "status": "Answered", "note": "Replied by e-mail"}, ed)
        m = [x for x in self.store.messages() if x["id"] == mid][0]
        self.assertEqual((m["status"], m["handled_by"]), ("Answered", "editor@calcwise.example"))

    def test_staff_and_users(self):
        ad = self.staff()
        self.post("/admin/staff", {"action": "add", "name": "New Editor", "email": "new@calcwise.example",
                                   "role": "editor", "password": "newpass1"}, ad)
        self.staff("new@calcwise.example", "newpass1")
        me = [s for s in self.acc.staff() if s["email"] == "admin@calcwise.example"][0]
        self.post("/admin/staff", {"id": me["id"], "role": "editor"}, ad)
        self.assertEqual(self.acc.staff_member(me["id"])["role"], "admin")      # cannot demote yourself
        self.user()
        uid = self.acc.users("ana@")[0]["id"]
        self.post("/admin/users", {"id": uid, "disabled": "1"}, ad)
        self.assertEqual(self.acc.user(uid)["disabled"], 1)

    def test_backup_round_trip(self):
        ad = self.staff()
        self.store.save_texts({"hero_title": "Before backup"}, "test")
        data = ad.get("/admin/backup.json").get_data()
        self.store.save_texts({"hero_title": "After backup"}, "test")
        r = ad.post("/admin/backup", data={"csrf_token": "tok", "file": (io.BytesIO(data), "b.json")},
                    content_type="multipart/form-data")
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.store.texts()["hero_title"], "Before backup")
        ad.post("/admin/backup", data={"csrf_token": "tok", "file": (io.BytesIO(b"{}"), "x.json")},
                    content_type="multipart/form-data")
        self.assertEqual(self.store.texts()["hero_title"], "Before backup")

    def test_usage_is_counted(self):
        self.c.post("/api/calc/loan", json={"amount": 1000, "rate": 10, "months": 12},
                    headers={"X-CSRF-Token": "tok", "X-Count": "1"})
        self.c.post("/api/calc/loan", json={"amount": 1000, "rate": 10, "months": 12},
                    headers={"X-CSRF-Token": "tok", "X-Count": "0"})
        self.assertEqual(self.store.usage(1)["by_kind"].get("loan"), 1)
        self.assertIn("Loan", self.staff().get("/admin/usage").get_data(as_text=True))

    def test_staff_two_step(self):
        from accounts import new_totp_secret
        from generators import totp_state
        sid = [s for s in self.acc.staff() if s["role"] == "editor"][0]["id"]
        secret = new_totp_secret()
        self.acc.staff_totp(sid, secret, totp_state({"secret": secret})["code"])
        c = self.client()
        r = self.post("/admin/login", {"email": "editor@calcwise.example", "password": "editor2026"}, c)
        self.assertIn("6-digit code", r.get_data(as_text=True))
        self.assertEqual(c.get("/admin").status_code, 302)
        self.post("/admin/login", {"code": totp_state({"secret": secret})["code"]}, c)
        self.assertEqual(c.get("/admin").status_code, 200)


class TestOnlineSetup(unittest.TestCase):
    def test_admin_from_environment_and_no_demo(self):
        tmp = tempfile.TemporaryDirectory()
        os.environ.update(ADMIN_EMAIL="boss@calcwise.example", ADMIN_PASSWORD="strongpass9")
        try:
            app = create_app(target(os.path.join(tmp.name, "t.db")), rate_fetch=fake_fetch, demo=False)
        finally:
            os.environ.pop("ADMIN_EMAIL"), os.environ.pop("ADMIN_PASSWORD")
        emails = [s["email"] for s in app.accounts.staff()]
        self.assertEqual(emails, ["boss@calcwise.example"])
        self.assertEqual(app.accounts.users(), [])
        app.store.db.close()
        tmp.cleanup()

    def test_secret_key_shared_through_database(self):
        tmp = tempfile.TemporaryDirectory()
        path = target(os.path.join(tmp.name, "t.db"))
        a = create_app(path, rate_fetch=fake_fetch)
        b = create_app(path, rate_fetch=fake_fetch)
        self.assertEqual(a.config["SECRET_KEY"], b.config["SECRET_KEY"])
        a.store.db.close(), b.store.db.close()
        tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
