"""Tests of CalcWise version 1.4: the background outbox with retries, Telegram alerts, Tanzania and Nigeria tax,
India's old regime and surcharge, allowances and benefits in kind, real past returns, the new calculators
(debt payoff, rent or buy, budget, VAT), dynamic QR codes, notes / tags / share links, embedded calculators,
developer API keys, near-live exchange rates, translation review, dark mode, the offline page, gzip and caching."""

import gzip
import json
import os
import smtplib
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v2 import Base  # noqa: E402

import app as app_module  # noqa: E402
import calculators  # noqa: E402
import jobs  # noqa: E402
import mailer  # noqa: E402
import return_data  # noqa: E402
import taxes  # noqa: E402
import telegram  # noqa: E402
from rates import RateService  # noqa: E402
from store import DEFAULT_TAXES, StoreError, check_target, parse_returns, parse_surcharge  # noqa: E402
from support import FAKE_RATES  # noqa: E402

DEBTS = "Card, 300000, 24, 15000\nCar, 2000000, 14, 60000\nPhone, 150000, 30, 10000"


def table(code):
    t = dict(DEFAULT_TAXES[code])
    t["rules"] = t.get("rules", {})
    return t


class FakeSMTP:
    """A mail server for tests: it remembers the messages, or fails when told to."""
    sent, fail = [], False

    def __init__(self, host, port, timeout=None):
        if FakeSMTP.fail:
            raise OSError("connection refused")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self, context=None):
        pass

    def login(self, u, p):
        pass

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


class SmtpEnv:
    def setUp(self):
        super().setUp()
        FakeSMTP.sent, FakeSMTP.fail = [], False
        os.environ.update(SMTP_HOST="smtp.test-server.rw", MAIL_FROM="noreply@calcwise.rw")

    def tearDown(self):
        for k in ("SMTP_HOST", "MAIL_FROM", "TELEGRAM_BOT_TOKEN", "TELEGRAM_BOT_NAME", "TELEGRAM_WEBHOOK_SECRET"):
            os.environ.pop(k, None)
        super().tearDown()


# ------------------------------------------------------------------ 1. background outbox
class TestOutbox(SmtpEnv, Base):
    def test_send_only_queues_and_worker_sends(self):
        self.assertEqual(mailer.send(self.store, "eric@company.rw", "Hi", "Body"), "queued")
        self.assertEqual(self.store.outbox()[0]["status"], "queued")
        self.assertEqual(FakeSMTP.sent, [])                                  # nobody waited for the mail server
        self.assertEqual(jobs.process_outbox(self.store, smtp_class=FakeSMTP), 1)
        self.assertEqual(self.store.outbox()[0]["status"], "sent")
        self.assertEqual(FakeSMTP.sent[0]["To"], "eric@company.rw")

    def test_failed_mail_is_retried_with_backoff_then_failed(self):
        self.post("/admin/settings", {"mail_retries": "2"}, self.staff())
        mailer.send(self.store, "eric@company.rw", "Hi", "Body")
        FakeSMTP.fail = True
        jobs.process_outbox(self.store, smtp_class=FakeSMTP)
        m = self.store.outbox()[0]
        self.assertEqual((m["status"], m["attempts"]), ("retry", 1))
        self.assertGreater(m["next_try"], 0)
        self.assertEqual(jobs.process_outbox(self.store, smtp_class=FakeSMTP), 0)     # not due yet
        for _ in range(2):
            with self.store.connect() as c:
                c.execute("UPDATE outbox SET next_try = 0")
            jobs.process_outbox(self.store, smtp_class=FakeSMTP)
        m = self.store.outbox()[0]
        self.assertEqual((m["status"], m["attempts"]), ("failed", 3))
        self.assertIn("connection refused", m["error"])

    def test_admin_can_retry_a_failed_mail(self):
        mailer.send(self.store, "eric@company.rw", "Hi", "Body")
        mid = self.store.outbox()[0]["id"]
        with self.store.connect() as c:
            c.execute("UPDATE outbox SET status = 'failed', attempts = 6 WHERE id = ?", (mid,))
        self.assertEqual(self.store.retry_now(mid, "admin@calcwise.example"), 1)
        jobs.process_outbox(self.store, smtp_class=FakeSMTP)
        self.assertEqual(self.store.outbox()[0]["status"], "sent")
        self.assertEqual(self.store.retry_now(mid, "admin@calcwise.example"), 0)      # a sent e-mail is not sent twice

    def test_claim_prevents_double_sending(self):
        mailer.send(self.store, "eric@company.rw", "Hi", "Body")
        first, second = self.store.claim_due(), self.store.claim_due()
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])                                         # another process gets nothing

    def test_stuck_sending_is_released(self):
        mailer.send(self.store, "eric@company.rw", "Hi", "Body")
        self.store.claim_due()
        with self.store.connect() as c:
            c.execute("UPDATE outbox SET next_try = 1")                      # the process died 5 minutes ago
        jobs.process_outbox(self.store, smtp_class=FakeSMTP)
        self.assertEqual(self.store.outbox()[0]["status"], "sent")

    def test_test_addresses_are_never_sent(self):
        self.assertEqual(mailer.send(self.store, "ana@mail.example", "Hi", "Body"), "not sent (test address)")
        jobs.process_outbox(self.store, smtp_class=FakeSMTP)
        self.assertEqual(FakeSMTP.sent, [])

    def test_weekly_report(self):
        from datetime import date
        self.assertEqual(jobs.send_weekly_report(self.store, today=date(2026, 11, 24)), 0)   # a Tuesday
        n = jobs.send_weekly_report(self.store, today=date(2026, 11, 23))                   # Monday
        self.assertEqual(n, 1)
        self.assertEqual(jobs.send_weekly_report(self.store, today=date(2026, 11, 23)), 0)   # once a week
        mail = self.store.outbox()[0]
        self.assertIn("weekly report", mail["subject"])
        self.assertIn("Calculations:", mail["body"])

    def test_outbox_page_actions(self):
        a = self.staff()
        mailer.send(self.store, "eric@company.rw", "Hi", "Body")
        self.assertEqual(self.post("/admin/outbox", {"action": "weekly"}, a).status_code, 302)
        page = a.get("/admin/outbox").get_data(as_text=True)
        self.assertIn("Send what is waiting now", page)
        self.assertIn("weekly report", page)

    def test_worker_tick_logs_no_error(self):
        w = jobs.Worker(self.store, self.app.fx, interval=999)
        w.tick()
        self.assertEqual([e for e in self.store.errors() if e["path"] == "background"], [])


# ------------------------------------------------------------------ 2. Telegram
class TestTelegram(SmtpEnv, Base):
    def setUp(self):
        super().setUp()
        os.environ.update(TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_BOT_NAME="CalcWiseBot", TELEGRAM_WEBHOOK_SECRET="hook-secret-1")

    def link(self, u):
        self.post("/account", {"action": "telegram_code"}, u)
        page = u.get("/account").get_data(as_text=True)
        code = page.split("/start ")[1][:10]
        r = u.post("/telegram/hook-secret-1", json={"message": {"text": f"/start {code}", "chat": {"id": 987654}}})
        self.assertEqual(r.status_code, 200)
        return code

    def test_link_account_with_start_code(self):
        u = self.user()
        self.link(u)
        with self.store.connect() as c:
            row = c.execute("SELECT telegram_chat, alert_channel FROM users WHERE email = 'ana@mail.example'").fetchone()
        self.assertEqual((row["telegram_chat"], row["alert_channel"]), ("987654", "both"))
        self.assertIn("Connected", u.get("/account").get_data(as_text=True))
        self.assertTrue(any(m["channel"] == "telegram" for m in self.store.outbox()))   # "connected" message

    def test_webhook_needs_the_secret(self):
        self.assertEqual(self.c.post("/telegram/wrong", json={}).status_code, 404)
        os.environ.pop("TELEGRAM_WEBHOOK_SECRET")
        self.assertEqual(self.c.post("/telegram/", json={}).status_code, 404)

    def test_wrong_code_links_nothing(self):
        self.c.post("/telegram/hook-secret-1", json={"message": {"text": "/start CWAAAAAAAA", "chat": {"id": 5}}})
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM users WHERE telegram_chat != ''").fetchone()[0], 0)

    def test_alert_goes_to_telegram(self):
        u = self.user()
        self.link(u)
        self.post("/account", {"action": "alert_channel", "channel": "telegram"}, u)
        self.post("/account", {"action": "alert", "src": "USD", "dst": "RWF", "direction": "above", "target": "1300"}, u)
        self.app.fx.on_new_rates(FAKE_RATES["rates"])
        msgs = [m for m in self.store.outbox() if m["kind"] == "alert"]
        self.assertTrue(msgs and all(m["channel"] == "telegram" for m in msgs))

        class Opener:
            calls = []

            def __call__(self, req, timeout=None):
                Opener.calls.append(json.loads(req.data))
                import io
                return io.BytesIO(b'{"ok": true}')
        op = Opener()
        jobs.process_outbox(self.store, opener=op)
        self.assertEqual(Opener.calls[-1]["chat_id"], "987654")
        self.assertTrue(all(m["status"] == "sent" for m in self.store.outbox() if m["channel"] == "telegram"))

    def test_unlink(self):
        u = self.user()
        self.link(u)
        self.post("/account", {"action": "telegram_unlink"}, u)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT telegram_chat FROM users").fetchone()[0], "")

    def test_hidden_without_bot(self):
        os.environ.pop("TELEGRAM_BOT_TOKEN")
        self.assertNotIn("Connect Telegram", self.user().get("/account").get_data(as_text=True))


# ------------------------------------------------------------------ 3. taxes
class TestTaxesV4(unittest.TestCase):
    def run_tax(self, code, **d):
        return taxes.income_tax(d, table(code))["summary"]

    def test_tanzania(self):
        s = self.run_tax("TZ", amount=1500000)
        self.assertEqual((s["tax"], s["before_tax"], s["taxable"]), (233000, 150000, 1350000))
        self.assertEqual(self.run_tax("TZ", amount=250000)["tax"], 0)
        self.assertAlmostEqual(self.run_tax("TZ", amount=520000 / 0.9)["tax"], 20000, places=2)   # TRA table: 520,000 -> 20,000
        self.assertEqual(s["employer_cost"], 1500000 + 150000 + 52500 + 7500)                    # NSSF + SDL + WCF

    def test_nigeria_bands_and_rent_relief(self):
        s = self.run_tax("NG", amount=6000000, rent=1200000)
        self.assertEqual((s["rent_relief"], s["taxable"], s["tax"]), (240000, 5280000, 740400))
        self.assertEqual(self.run_tax("NG", amount=6000000, rent=5000000)["rent_relief"], 500000)  # at most 500,000
        self.assertEqual(self.run_tax("NG", amount=840000)["tax"], 0)                            # minimum wage pays nothing

    def test_nigeria_monthly(self):
        s = self.run_tax("NG", amount=500000, period="month", rent=100000)
        self.assertAlmostEqual(s["tax"], self.run_tax("NG", amount=6000000, rent=1200000)["tax"] / 12, places=2)

    def test_india_surcharge_marginal_relief(self):
        s = self.run_tax("IN", amount=5085000)                     # taxable 50.10 lakh
        self.assertAlmostEqual(s["surcharge"], 7000, places=2)    # not 108,300: crossing 50 lakh costs at most the extra income
        self.assertAlmostEqual(s["tax"], 1133600, places=2)
        self.assertEqual(self.run_tax("IN", amount=5075000)["surcharge"], 0)

    def test_india_surcharge_full_rate_far_above(self):
        s = self.run_tax("IN", amount=30075000)                   # 3 crore taxable -> 25 %
        base = taxes.progressive(30000000, table("IN")["bands"])[0]
        self.assertAlmostEqual(s["surcharge"], base * 0.25, places=0)

    def test_india_old_regime(self):
        s = self.run_tax("IN-OLD", amount=1500000, own_deductions=150000)
        self.assertEqual((s["taxable"], s["tax"]), (1300000, 210600))
        self.assertEqual(self.run_tax("IN-OLD", amount=550000)["tax"], 0)          # 87A: taxable 5 lakh
        self.assertEqual(self.run_tax("IN", amount=1500000, own_deductions=150000)["tax"],
                         self.run_tax("IN", amount=1500000)["tax"])                  # no own deductions in the new regime

    def test_kenya_allowances_and_benefits(self):
        plain = self.run_tax("KE", amount=100000)
        s = self.run_tax("KE", amount=100000, allowances=10000, benefits=8000)
        self.assertEqual(s["benefits_taxed"], 3000)                                  # 5,000 a month are free
        self.assertEqual(s["taxable"], 102750)
        self.assertEqual(s["employee_contributions"], plain["employee_contributions"])   # no NSSF on allowances
        self.assertAlmostEqual(s["net"], 100000 + 10000 - s["tax"] - s["employee_contributions"], places=2)
        self.assertEqual(self.run_tax("KE", amount=100000, benefits=4000)["tax"], plain["tax"])

    def test_uganda_benefits_fully_taxed(self):
        self.assertGreater(self.run_tax("UG", amount=1000000, benefits=100000)["tax"],
                           self.run_tax("UG", amount=1000000)["tax"])

    def test_net_to_gross_with_allowances(self):
        s = self.run_tax("KE", amount=90000, amount_type="net", allowances=10000)
        self.assertAlmostEqual(s["net"], 90000, places=1)

    def test_parse_surcharge(self):
        self.assertEqual(parse_surcharge("5000000 10, 10000000 15"), [[5000000, 10], [10000000, 15]])
        with self.assertRaises(StoreError):
            parse_surcharge("100 10, 50 15")


class TestTaxPagesV4(Base):
    def test_new_tax_pages_and_api(self):
        for k in ("tax-tz", "tax-ng"):
            self.assertEqual(self.c.get(f"/calculator/{k}").status_code, 200)
        r = self.c.get("/api/v1/tax/NG", query_string={"amount": 6000000, "rent": 1200000}).get_json()
        self.assertEqual(r["summary"]["tax"], 740400)
        self.assertEqual(self.c.get("/api/v1/tax/TZ?amount=1500000").get_json()["summary"]["tax"], 233000)

    def test_india_regime_comparison(self):
        r = self.api("/api/calc/tax-in", {"amount": 1500000, "regime": "new"}).get_json()["summary"]
        self.assertEqual(r["regime"], "new")
        self.assertEqual(r["other_regime"]["regime"], "old")
        self.assertEqual(r["other_regime"]["better"], "this")             # 97,500 new vs more in the old regime
        r = self.api("/api/calc/tax-in", {"amount": 1500000, "regime": "old", "own_deductions": 500000}).get_json()["summary"]
        self.assertEqual(r["regime"], "old")
        self.assertIn(r["other_regime"]["better"], ("this", "new"))

    def test_editor_sets_surcharge_and_benefit_rules(self):
        a = self.staff()
        self.assertIn(b'name="rule_surcharge"', a.get("/admin/taxes/IN").data)
        self.assertIn(b"5000000 10", a.get("/admin/taxes/IN").data)
        form = {"name": "Kenya", "bands": "24000 10\n32333 25\n500000 30\n800000 32.5\nabove 35",
                "contributions": "NSSF pension; 6; 6; max 6480; before tax", "valid_from": "2026-02-01",
                "source": "https://www.kra.go.ke", "notes": "", "rule_relief": "2400", "rule_benefits_free": "3000"}
        self.assertEqual(self.post("/admin/taxes/KE", form, a).status_code, 302)
        self.assertEqual(self.store.tax_tables()["KE"]["rules"]["benefits_free"], 3000)

    def test_old_database_gets_v4_rules(self):
        with self.store.connect() as c:
            c.execute("UPDATE tax_tables SET rules = ? WHERE country = 'KE'", (json.dumps({"relief": 2400}),))
            c.execute("DELETE FROM tax_tables WHERE country IN ('TZ', 'NG', 'IN-OLD')")
            c.execute("DELETE FROM settings WHERE key = 'upgrade.v4_rules'")
        self.store.seed()
        tables = self.store.tax_tables()
        self.assertEqual(tables["KE"]["rules"]["benefits_free"], 5000)
        self.assertTrue({"TZ", "NG", "IN-OLD"} <= set(tables))


# ------------------------------------------------------------------ 4. real past returns
class TestHistory(Base):
    def test_data_is_complete(self):
        self.assertEqual(len(return_data.YEARS), 98)
        self.assertEqual(return_data.column(1)[2008], -36.55)
        self.assertEqual(return_data.column(0)[2008], round(0.6 * -36.55 + 0.4 * 20.10, 2))
        sets = {r["code"] for r in self.store.return_sets()}
        self.assertEqual(sets, {"sp500", "tbond", "mix6040"})

    def test_bootstrap_and_real_periods(self):
        r = self.api("/api/calc/investment", {"principal": 100000, "monthly_deposit": 5000, "rate": 8, "years": 20,
                                              "interest_type": "compound", "compounding": "annually", "model": "history",
                                              "returns_set": "sp500"}).get_json()
        h = r["summary"]["history"]
        self.assertEqual((h["first"], h["last"], h["periods"]), (1928, 2025, 79))
        self.assertAlmostEqual(h["geo_mean"], 10.02, places=2)
        self.assertLess(h["worst"], h["median"])
        self.assertLess(h["median"], h["best"])
        self.assertLess(r["summary"]["range"]["low"], r["summary"]["range"]["high"])
        self.assertEqual(len(r["spread"]), 20)

    def test_same_inputs_same_answer(self):
        body = {"principal": 100000, "rate": 8, "years": 10, "model": "history", "returns_set": "tbond"}
        a = self.api("/api/calc/investment", body).get_json()["summary"]["range"]
        self.assertEqual(a, self.api("/api/calc/investment", body).get_json()["summary"]["range"])

    def test_fat_tail_degrees(self):
        args = (100000, 1000, 0.006, 0.18, 10, 0)
        fat3 = calculators.simulate(*args, model="fat", nu=3)["final"]
        fat30 = calculators.simulate(*args, model="fat", nu=30)["final"]
        self.assertNotEqual(fat3, fat30)
        r = self.api("/api/calc/investment", {"principal": 100000, "rate": 8, "years": 10, "volatility": 18, "model": "fat",
                                              "tail_df": 2})
        self.assertEqual(r.status_code, 400)                                   # at least 3

    def test_admin_edits_data_sets(self):
        a = self.staff()
        self.assertEqual(a.get("/admin/returns").status_code, 200)
        self.assertIn(b"Growth per year", a.get("/admin/returns/sp500").data)
        lines = "\n".join(f"{y} {v}" for y, v in zip(range(2010, 2022), [10, -5, 8, 12, 3, -2, 7, 15, -8, 20, 9, 4]))
        r = self.post("/admin/returns/new", {"code": "nse", "name": "Nairobi NSE 20", "returns": lines, "visible": "1",
                                             "source": "https://www.nse.co.ke"}, a)
        self.assertEqual(r.status_code, 302)
        self.assertIn(b'value="nse"', self.c.get("/calculator/investment").data)
        self.assertEqual(self.post("/admin/returns/new", {"code": "x y", "name": "X", "returns": lines}, a).status_code, 400)
        self.assertEqual(self.post("/admin/returns/sp500", {"action": "delete"}, a).status_code, 400)
        self.assertEqual(self.post("/admin/returns/nse", {"action": "delete"}, a).status_code, 302)

    def test_parse_returns(self):
        self.assertEqual(len(parse_returns("\n".join(f"{2000 + i}, {i}%" for i in range(12)))), 12)
        for bad in ("2000 5", "\n".join(f"{2000 + i} -150" for i in range(12))):
            with self.assertRaises(StoreError):
                parse_returns(bad)


# ------------------------------------------------------------------ 5. new calculators
class TestNewCalculators(unittest.TestCase):
    def test_debt_avalanche_and_snowball(self):
        a = calculators.debt_payoff({"debts": DEBTS, "extra": 20000, "method": "avalanche", "start": "2027-01"})
        s = calculators.debt_payoff({"debts": DEBTS, "extra": 20000, "method": "snowball", "start": "2027-01"})
        self.assertLessEqual(a["summary"]["total_interest"], s["summary"]["total_interest"])
        self.assertEqual(a["order"][0]["name"], "Phone")                     # 30 % is the highest rate
        self.assertGreater(a["summary"]["interest_saved"], 0)               # the extra money saves interest
        self.assertAlmostEqual(a["summary"]["total_paid"], 2450000 + a["summary"]["total_interest"], places=0)
        self.assertEqual(a["schedule"][-1]["balance"], 0)

    def test_snowball_pays_the_smallest_first(self):
        debts = "Big, 1000000, 30, 30000\nSmall, 100000, 10, 5000"
        self.assertEqual(calculators.debt_payoff({"debts": debts, "extra": 10000, "method": "snowball"})["order"][0]["name"], "Small")
        a = calculators.debt_payoff({"debts": debts, "extra": 10000, "method": "avalanche"})["summary"]
        b = calculators.debt_payoff({"debts": debts, "extra": 10000, "method": "snowball"})["summary"]
        self.assertLess(a["total_interest"], b["total_interest"])           # the extra money went to the 30 % debt

    def test_debt_errors(self):
        for bad in ("", "Card, x, 24, 100", "Card, 100000, 24", "Card, 1000000, 36, 100"):
            with self.assertRaises(calculators.CalcError):
                calculators.debt_payoff({"debts": bad, "extra": 0})

    def test_rent_vs_buy(self):
        base = {"price": 60000000, "deposit_pct": 20, "rate": 16, "term": 20, "rent": 350000, "rent_growth": 5,
                "price_growth": 6, "invest_return": 10, "owner_costs": 1.5, "buy_costs": 5, "sell_costs": 3, "horizon": 10}
        r = calculators.rent_vs_buy(base)
        self.assertEqual(len(r["schedule"]), 10)
        self.assertEqual(r["summary"]["better"], "rent")                   # 16 % loans make renting better here
        cheap = calculators.rent_vs_buy(dict(base, rate=6, rent=600000, horizon=25))
        self.assertEqual(cheap["summary"]["better"], "buy")
        self.assertIsNotNone(cheap["summary"]["breakeven_year"])

    def test_budget(self):
        s = calculators.budget({"income": 1000000, "needs": 500000, "wants": 300000, "savings": 200000})["summary"]
        self.assertEqual((s["needs_pct"], s["wants_pct"], s["savings_pct"], s["verdict"]), (50, 30, 20, "good"))
        self.assertEqual(calculators.budget({"income": 100, "needs": 90, "wants": 30})["summary"]["verdict"], "over")
        self.assertEqual(calculators.budget({"income": 100, "needs": 60, "wants": 20, "savings": 20})["summary"]["verdict"], "needs_high")

    def test_vat(self):
        s = calculators.vat({"amount": 100000, "rate": 18, "mode": "add"})["summary"]
        self.assertEqual((s["vat"], s["gross_price"]), (18000, 118000))
        s = calculators.vat({"amount": 118000, "rate": 18, "mode": "remove", "quantity": 3})["summary"]
        self.assertEqual((s["net_price"], s["vat"], s["gross_total"]), (100000, 18000, 354000))


class TestNewCalculatorPages(Base):
    def test_pages_api_save_and_pdf(self):
        for kind, body in (("debt-payoff", {"debts": DEBTS, "extra": 20000, "method": "avalanche"}),
                           ("rent-vs-buy", {"price": 60000000, "deposit_pct": 20, "rate": 16, "term": 20, "rent": 350000, "horizon": 10}),
                           ("budget", {"income": 800000, "needs": 450000, "wants": 200000, "savings": 150000}),
                           ("vat", {"amount": 100000, "rate": 18, "mode": "add", "quantity": 1})):
            self.assertEqual(self.c.get(f"/calculator/{kind}").status_code, 200, kind)
            self.assertEqual(self.api(f"/api/calc/{kind}", body).status_code, 200, kind)
            r = self.api("/api/saved", {"kind": kind, "name": f"My {kind}", "inputs": body, "currency": "RWF"})
            self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
            pdf = self.post(f"/api/pdf/{kind}", {k: str(v) for k, v in body.items()})
            self.assertEqual(pdf.mimetype, "application/pdf", kind)
        saved = self.c.get("/saved").get_data(as_text=True)
        self.assertIn("My debt-payoff", saved)
        with self.store.connect() as c:                                      # the whole list of debts is kept
            inputs = json.loads(c.execute("SELECT inputs FROM saved WHERE kind = 'debt-payoff'").fetchone()[0])
        self.assertEqual(inputs["debts"], DEBTS)

    def test_what_if_new_kinds(self):
        r = self.api("/api/whatif/rent-vs-buy", {"field": "horizon", "from": 5, "to": 25, "inputs": {
            "price": 60000000, "deposit_pct": 20, "rate": 16, "term": 20, "rent": 350000}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.get_json()["points"]), 13)


# ------------------------------------------------------------------ 6. dynamic QR codes
class TestDynamicQR(Base):
    def make(self, client=None):
        r = self.api("/api/qr/save", {"category": "url", "name": "Menu", "data": {"url": "https://cafe.example/menu"}}, client)
        return r.get_json()["id"]

    def test_make_dynamic_redirect_and_count(self):
        qid = self.make()
        self.assertEqual(self.post(f"/qr/saved/{qid}/dynamic", {"target": "https://cafe.example/menu"}).status_code, 302)
        item = self.store.qr_get(self.store.qr_list(self.c.get_cookie("cw_owner").value)[0]["owner"], qid)
        short = item["short"]
        self.assertRegex(short, r"^[a-z0-9]{7}$")
        for _ in range(3):
            r = self.client().get(f"/q/{short}")
            self.assertEqual((r.status_code, r.headers["Location"]), (302, "https://cafe.example/menu"))
        self.post(f"/qr/saved/{qid}/dynamic", {"target": "https://cafe.example/new-menu"})
        self.assertEqual(self.client().get(f"/q/{short}").headers["Location"], "https://cafe.example/new-menu")
        page = self.c.get(f"/qr/saved/{qid}/dynamic").get_data(as_text=True)
        self.assertIn("Scans: 4", page)
        self.assertEqual(self.c.get(f"/qr/saved/{qid}/dynamic.png").mimetype, "image/png")

    def test_only_the_owner_and_safe_targets(self):
        qid = self.make()
        other = self.client()
        self.assertEqual(other.get(f"/qr/saved/{qid}/dynamic").status_code, 404)
        self.post(f"/qr/saved/{qid}/dynamic", {"target": "javascript:alert(1)"})
        self.assertEqual(self.store.qr_get(self.c.get_cookie("cw_owner").value, qid)["short"], "")
        for bad in ("javascript:alert(1)", "ftp://x.rw", "https://localhost/admin", "https://a b"):
            with self.assertRaises(StoreError):
                check_target(bad)
        self.assertEqual(self.c.get("/q/zzzzzzz").status_code, 404)

    def test_switched_off(self):
        qid = self.make()
        self.post("/admin/settings", {"qr_dynamic": ""}, self.staff())
        self.assertEqual(self.c.get(f"/qr/saved/{qid}/dynamic").status_code, 404)


# ------------------------------------------------------------------ 7. notes, tags, share links
class TestSavedExtras(Base):
    def save(self):
        r = self.api("/api/saved", {"kind": "loan", "name": "Car", "inputs": {"amount": "5000000", "rate": "16", "months": "36", "fee": "1.5"},
                                    "currency": "RWF"})
        return r.get_json()["id"]

    def test_notes_and_tags(self):
        sid = self.save()
        self.post(f"/saved/{sid}/note", {"notes": "Ask the bank about 15 %", "tags": "Car, 2027, car"})
        with self.store.connect() as c:
            row = c.execute("SELECT notes, tags FROM saved WHERE id = ?", (sid,)).fetchone()
        self.assertEqual((row["notes"], row["tags"]), ("Ask the bank about 15 %", "car, 2027"))
        page = self.c.get("/saved").get_data(as_text=True)
        self.assertIn('data-tag="car"', page)
        self.assertIn("savedSearch", page)
        self.assertEqual(self.client().post(f"/saved/{sid}/note", data={"csrf_token": "tok", "notes": "x"}).status_code, 404)

    def test_share_link(self):
        sid = self.save()
        self.post(f"/saved/{sid}/share", {"on": "1"})
        with self.store.connect() as c:
            token = c.execute("SELECT share_token FROM saved WHERE id = ?", (sid,)).fetchone()[0]
        r = self.client().get(f"/s/{token}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("read only", r.get_data(as_text=True))
        self.assertEqual(r.headers["X-Robots-Tag"], "noindex")
        self.post(f"/saved/{sid}/share", {"on": "0"})
        self.assertEqual(self.client().get(f"/s/{token}").status_code, 404)
        self.assertEqual(self.client().get("/s/bad").status_code, 404)


# ------------------------------------------------------------------ 8. embed, API keys, rates
class TestEmbedAndKeys(Base):
    def test_embed_may_be_framed(self):
        r = self.c.get("/embed/loan")
        self.assertEqual(r.status_code, 200)
        self.assertIn("frame-ancestors *", r.headers["Content-Security-Policy"])
        self.assertNotIn("X-Frame-Options", r.headers)
        self.assertIn('data-api="v1"', r.get_data(as_text=True))
        self.assertIn("frame-ancestors 'none'", self.c.get("/").headers["Content-Security-Policy"])
        self.assertEqual(self.c.get("/").headers["X-Frame-Options"], "DENY")
        self.assertIn("&lt;iframe", self.c.get("/calculator/loan").get_data(as_text=True))
        self.post("/admin/settings", {"embed_widgets": ""}, self.staff())
        self.assertEqual(self.c.get("/embed/loan").status_code, 404)

    def test_api_keys(self):
        u = self.user()
        self.post("/account", {"action": "api_key_new", "name": "My app"}, u)
        page = u.get("/account").get_data(as_text=True)
        key = page.split("cw_", 1)[1].split("<", 1)[0]
        key = "cw_" + key
        self.assertNotIn(key, u.get("/account").get_data(as_text=True))       # shown once only
        r = self.c.get("/api/v1/calculators", headers={"X-API-Key": key})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.store.api_keys(self.store_user_id())[0]["calls"], 1)
        self.assertEqual(self.c.get("/api/v1/calculators", headers={"X-API-Key": "cw_wrong"}).status_code, 401)
        kid = self.store.api_keys(self.store_user_id())[0]["id"]
        self.post("/account", {"action": "api_key_revoke", "id": str(kid)}, u)
        self.assertEqual(self.c.get("/api/v1/calculators", headers={"X-API-Key": key}).status_code, 401)

    def store_user_id(self):
        with self.store.connect() as c:
            return c.execute("SELECT id FROM users WHERE email = 'ana@mail.example'").fetchone()[0]

    def test_key_limit(self):
        u = self.user()
        for i in range(4):
            self.post("/account", {"action": "api_key_new", "name": f"k{i}"}, u)
        self.assertEqual(len(self.store.api_keys(self.store_user_id())), 3)       # at most 3 by default

    def test_openapi_mentions_key(self):
        spec = self.c.get("/api/openapi.json").get_json()
        self.assertIn("ApiKey", spec["components"]["securitySchemes"])
        self.assertIn("TZ", json.dumps(spec))


class TestRatesV4(unittest.TestCase):
    def fetch(self, live_rwf=1410.0, er_down=False, fawaz_down=True):
        def f(url, timeout=10):
            if "er-api" in url:
                if er_down:
                    raise OSError("down")
                return FAKE_RATES
            if "coinbase" in url:
                return {"data": {"currency": "USD", "rates": {"RWF": str(live_rwf), "EUR": "0.91", "KES": "500"}}}
            if "frankfurter" in url:
                return {"base": "USD", "date": "2026-11-27", "rates": {"EUR": 0.92, "GBP": 0.79}}
            raise OSError("offline")
        return f

    def service(self, path, **kw):
        fx = RateService(path, fetch=self.fetch(**kw))
        fx.live = True
        return fx

    def test_live_rates_checked_against_daily(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            data = self.service(os.path.join(d, "r.db")).latest()
            self.assertEqual(data["rates"]["RWF"], 1410.0)                   # near-live
            self.assertEqual(data["rates"]["KES"], 130.0)                    # 500 is too far from 130: ignored
            self.assertEqual(data["sources"][0]["name"], "Coinbase (near-live)")

    def test_frankfurter_when_daily_sources_are_down(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            fx = self.service(os.path.join(d, "r.db"), er_down=True)
            fx.live = False
            data = fx.latest()
            self.assertEqual(data["rates"]["EUR"], 0.92)
            self.assertIn("Frankfurter (ECB)", [s["name"] for s in data["sources"]])


# ------------------------------------------------------------------ 9. translation review
class TestTranslationReview(Base):
    def test_editor_translation_waits_admin_does_not(self):
        ed = self.staff("editor@calcwise.example", "editor2026")
        self.post("/admin/translations", {"english": "Compare", "lang": "fr", "value": "Comparer ici"}, ed)
        self.assertNotIn("Comparer ici", self.store.ui_overrides("fr").values())
        self.assertEqual(self.store.review_count(), 1)
        a = self.staff()
        self.assertIn("Comparer ici", a.get("/admin/review").get_data(as_text=True))
        self.assertEqual(ed.get("/admin/review").status_code, 403)
        self.post("/admin/translations", {"english": "Converter", "lang": "fr", "value": "Convertisseur ici"}, a)
        self.assertIn("Convertisseur ici", self.store.ui_overrides("fr").values())      # the administrator: at once

    def test_english_change_marks_translations(self):
        a = self.staff()
        self.post("/admin/pages/new", {"slug": "fees", "title": "Fees", "body": "Text", "visible": "1"}, a)
        self.post("/admin/pages/fees", {"action": "translate", "lang": "fr", "title": "Frais", "body": "Texte"}, a)
        self.assertEqual(self.store.review_count(), 0)
        self.post("/admin/pages/fees", {"title": "Fees", "body": "New text", "visible": "1"}, a)
        rows = self.store.review_list()
        self.assertEqual([(r["field"], r["by_who"]) for r in rows], [("body", "English changed")])
        fr = self.client()
        fr.get("/lang/fr?next=/")
        page = fr.get("/page/fees").get_data(as_text=True)
        self.assertIn("New text", page)                                   # the old French text is not shown
        self.assertIn("Frais", page)                                      # the title did not change
        key = "\x1f".join((rows[0]["kind"], rows[0]["ref"], rows[0]["field"], rows[0]["lang"]))
        self.post("/admin/review", {"item": key, "action": "reject"}, a)
        self.assertEqual(self.store.review_count(), 0)

    def test_review_can_be_switched_off(self):
        self.post("/admin/settings", {"review_translations": ""}, self.staff())
        ed = self.staff("editor@calcwise.example", "editor2026")
        self.post("/admin/translations", {"english": "Compare", "lang": "fr", "value": "Comparer ici"}, ed)
        self.assertIn("Comparer ici", self.store.ui_overrides("fr").values())


# ------------------------------------------------------------------ 10. speed, PWA, dark mode, dashboard
class TestSpeedAndApp(Base):
    def test_gzip(self):
        r = self.c.get("/calculator/investment", headers={"Accept-Encoding": "gzip, br"})
        self.assertEqual(r.headers["Content-Encoding"], "gzip")
        self.assertIn(b"<!doctype html>", gzip.decompress(r.data))
        self.assertIn("Accept-Encoding", r.headers["Vary"])
        self.assertNotIn("Content-Encoding", self.c.get("/calculator/investment").headers)

    def test_static_cache_and_versions(self):
        page = self.c.get("/").get_data(as_text=True)
        self.assertIn("/static/app.js?v=" + app_module.ASSET_VERSION, page)
        r = self.c.get("/static/app.js?v=" + app_module.ASSET_VERSION)
        self.assertIn("max-age=604800", r.headers["Cache-Control"])
        r.close()

    def test_pwa_offline_and_manifest(self):
        self.assertEqual(self.c.get("/offline").status_code, 200)
        m = json.loads(self.c.get("/manifest.webmanifest").data)
        self.assertEqual(len(m["shortcuts"]), 4)
        sw = self.c.get("/sw.js")
        self.assertIn(("calcwise-" + app_module.VERSION).encode(), sw.data)
        self.assertIn(b"/offline", sw.data)
        sw.close()

    def test_dark_mode_assets(self):
        page = self.c.get("/").get_data(as_text=True)
        self.assertIn('id="themeBtn"', page)
        self.assertLess(page.index("theme.js"), page.index("</head>"))      # before the page is drawn
        css = self.c.get("/static/style.css")
        self.assertIn(b"[data-theme=dark]", css.data)
        css.close()

    def test_dashboard_chart_and_counts(self):
        page = self.staff().get("/admin").get_data(as_text=True)
        self.assertIn("The last 30 days", page)
        self.assertIn("E-mails waiting", page)
        week = self.store.week_report()
        self.assertTrue({"visitors", "calculations", "new_users", "qr_scans"} <= set(week))

    def test_new_settings_exist(self):
        page = self.staff().get("/admin/settings").get_data(as_text=True)
        for key in ("live_rates", "mail_retries", "review_translations", "qr_dynamic", "limit_api_key", "embed_widgets"):
            self.assertIn(f'name="{key}"', page)

    def test_indexes_made(self):
        with self.store.connect() as c:
            if c.is_postgres:
                names = {r[0] for r in c.execute("SELECT indexname FROM pg_indexes")}
            else:
                names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertTrue({"idx_outbox_next", "idx_qr_short", "idx_saved_share", "idx_outbox_status"} <= names)


if __name__ == "__main__":
    unittest.main()
