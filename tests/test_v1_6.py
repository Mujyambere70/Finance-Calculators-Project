"""Tests of CalcWise version 1.6, the super app: everyday tools (bill split, GPA, BMI, age, break-even, subnet, home
price), amounts in words, math with steps, the money tracker and the receipt reader, MarketPulse (prices with fake
providers, statistics, learning models, news and its mood), ScanIt PDFs, EventPass (tickets, answers, seats, the
door, chat, calendar file, reminders, cards) and the security headers of the camera pages."""

import io
import json
import math
import os
import re
import sys
import unittest
from datetime import date, datetime, timedelta

from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v2 import Base  # noqa: E402

import events as ev  # noqa: E402
import market as mk  # noqa: E402
import mathtools  # noqa: E402
import money  # noqa: E402
import quick  # noqa: E402
import scanpdf  # noqa: E402
import words  # noqa: E402
from calculators import CalcError  # noqa: E402

TODAY = date(2026, 12, 16)


def jpeg(w=400, h=600, color="white"):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "JPEG")
    return b.getvalue()


def series(n=150, start=100.0):
    day = date(2026, 1, 1)
    return [((day + timedelta(days=i)).isoformat(), start + 10 * math.sin(i / 9) + i * 0.1, 1000.0) for i in range(n)]


class FakeGet:
    """Answers like market.http_get: a dict of url part -> bytes or an exception."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, url, timeout=12):
        self.calls.append(url)
        for part, ans in self.answers.items():
            if part in url:
                if isinstance(ans, Exception):
                    raise ans
                return ans
        raise OSError("no answer for " + url)


# ------------------------------------------------------------------ amounts in words
class TestWords(unittest.TestCase):
    def test_english(self):
        r = words.amount_in_words(1234567.5, "USD", "en")
        self.assertEqual(r["words"], "One million two hundred thirty-four thousand five hundred sixty-seven US dollars and fifty cents only")
        self.assertEqual(r["figures"], "1,234,567.50")
        self.assertEqual(words.amount_in_words(1.01, "USD")["words"], "One US dollar and one cent only")

    def test_indian_lakh_crore(self):
        r = words.amount_in_words(12345678, "INR", "en-IN")
        self.assertEqual(r["words"], "One crore twenty-three lakh forty-five thousand six hundred seventy-eight rupees only")
        self.assertEqual(r["figures"], "1,23,45,678")
        self.assertEqual(words.indian(10 ** 9), "one hundred crore")

    def test_russian_endings(self):
        self.assertEqual(words.amount_in_words(21001, "RUB", "ru")["words"], "Двадцать одна тысяча один рубль 00 копеек")
        self.assertEqual(words.amount_in_words(2000, "RUB", "ru")["words"], "Две тысячи рублей 00 копеек")
        self.assertEqual(words.amount_in_words(11.11, "RUB", "ru")["words"], "Одиннадцать рублей 11 копеек")
        self.assertEqual(words.ru_form(22, ("рубль", "рубля", "рублей")), "рубля")

    def test_french_rwanda(self):
        cases = {71: "Soixante et onze", 80: "Quatre-vingts", 81: "Quatre-vingt-un", 200: "Deux cents", 201: "Deux cent un",
                 80000: "Quatre-vingt mille", 1000: "Mille"}
        for n, start in cases.items():
            self.assertTrue(words.amount_in_words(n, "RWF", "fr")["words"].startswith(start), n)
        self.assertEqual(words.amount_in_words(2000000, "RWF", "fr")["words"], "Deux millions de francs rwandais")
        self.assertEqual(words.amount_in_words(1000000, "EUR", "fr")["words"], "Un million d'euros")

    def test_no_cents_currency(self):
        self.assertIn("50/100", words.amount_in_words(15.5, "UGX")["words"])

    def test_bad_amounts(self):
        for bad in ("abc", "-5", "1000000000000"):
            with self.assertRaises(words.WordsError):
                words.amount_in_words(bad)


# ------------------------------------------------------------------ math with steps
class TestMath(unittest.TestCase):
    def test_one_solution_with_check(self):
        r = mathtools.solve_system("2 1 -1 | 8\n-3 -1 2 | -11\n-2 1 2 | -3")
        self.assertEqual(r["kind"], "one")
        self.assertEqual(r["solution"], ["x = 2", "y = 3", "z = -1"])
        self.assertTrue(all(c["ok"] for c in r["check"]))
        self.assertTrue(r["steps"])

    def test_fractions_stay_exact(self):
        r = mathtools.solve_system("3 0 | 1\n0 1 | 2")
        self.assertTrue(r["solution"][0].startswith("x = 1/3"))

    def test_none_and_many(self):
        self.assertEqual(mathtools.solve_system("1 1 | 2\n1 1 | 3")["kind"], "none")
        r = mathtools.solve_system("1 1 | 2\n2 2 | 4")
        self.assertEqual(r["kind"], "many")
        self.assertEqual(r["free"], ["y"])

    def test_inverse_and_determinant(self):
        r = mathtools.inverse("4 7\n2 6")
        self.assertEqual(r["inverse"], [["3/5", "-7/10"], ["-1/5", "2/5"]])
        self.assertTrue(r["check"])
        self.assertEqual(r["det"], "10")
        self.assertFalse(mathtools.inverse("1 2\n2 4")["invertible"])
        self.assertEqual(mathtools.determinant("0 2\n3 4")["det"], "-6")

    def test_quadratic(self):
        self.assertEqual(mathtools.quadratic(1, -3, 2)["roots"], ["1", "2"])
        self.assertEqual(mathtools.quadratic(1, 2, 1)["roots"], ["-1"])
        self.assertEqual(mathtools.quadratic(1, 0, 1)["roots"], ["0 − 1i", "0 + 1i"])
        self.assertEqual(mathtools.quadratic(0, 2, 4)["roots"], ["-2"])

    def test_wrong_input(self):
        for text in ("", "1 2\n3", "a b | c", "\n".join(["1 " * 8] * 8)):
            with self.assertRaises(mathtools.MathError):
                mathtools.solve_system(text)
        with self.assertRaises(mathtools.MathError):
            mathtools.inverse("1 2 3\n4 5 6")


# ------------------------------------------------------------------ everyday tools
class TestQuick(unittest.TestCase):
    def test_split_bill(self):
        s = quick.split_bill({"total": "87.40", "tip": "15", "people": "3", "round_to": "1"})["summary"]
        self.assertEqual((s["tip"], s["total"], s["per_person"], s["collected"]), (13.11, 100.51, 34.0, 102.0))
        rows = quick.split_bill({"total": "100", "tip": "0", "shares": "Ana 2, Ben 1, Chris 1"})["rows"]
        self.assertEqual([r["pays"] for r in rows], [50.0, 25.0, 25.0])
        with self.assertRaises(CalcError):
            quick.split_bill({"total": "100", "shares": "Ana two"})

    def test_split_parts_add_up_to_the_bill(self):
        b = quick.split_bill({"total": "87.40", "tip": "10", "shares": "Ana 2, Ben 1, Chris 1"})
        self.assertEqual([r["pays"] for r in b["rows"]], [48.07, 24.04, 24.03])
        self.assertEqual((b["summary"]["collected"], b["summary"]["extra"]), (96.14, 0.0))
        b = quick.split_bill({"total": "100", "tip": "0", "people": "3"})
        self.assertEqual([r["pays"] for r in b["rows"]], [33.34, 33.33, 33.33])

    def test_gpa_scales(self):
        self.assertEqual(quick.gpa({"scale": "us4", "courses": "Math, 4, A\nPhysics, 3, B+\nHistory, 2, C"})["summary"]["gpa"], 3.32)
        s = quick.gpa({"scale": "in10", "courses": "DS, 4, O\nOS, 3, A"})["summary"]
        self.assertEqual((s["gpa"], s["percentage_cbse"]), (9.14, 86.9))
        self.assertEqual(quick.gpa({"scale": "ru5", "courses": "Физика, 5, отл\nМатематика, 5, 4"})["summary"]["gpa"], 4.5)
        with self.assertRaises(CalcError):
            quick.gpa({"scale": "us4", "courses": "Math, 4, Z"})

    def test_gpa_standing_uses_the_shown_value(self):
        # 33.3 / 9 is 3.6999... and is shown as 3.70, so it must be in the magna cum laude range
        s = quick.gpa({"scale": "us4", "courses": "Mathematics, 4, A\nPhysics, 3, B+\nEnglish, 2, A-"})["summary"]
        self.assertEqual((s["gpa"], s["standing"]), (3.7, "Magna cum laude range at many colleges"))
        s = quick.gpa({"scale": "us4", "courses": "Math, 4, B\nPhysics, 3, B"})["summary"]
        self.assertEqual(s["standing"], "Good standing")

    def test_bmi(self):
        s = quick.bmi({"weight": "70", "height": "175"})["summary"]
        self.assertEqual((s["bmi"], s["group"], s["healthy_from"], s["healthy_to"]), (22.9, "Normal weight", 56.7, 76.3))
        self.assertEqual(quick.bmi({"units": "imperial", "weight": "154", "height": "69"})["summary"]["bmi"], 22.7)

    def test_age_and_29_february(self):
        s = quick.age({"born": "2000-07-23", "on": "2026-12-16"})["summary"]
        self.assertEqual((s["years"], s["months"], s["days"], s["born_on"], s["days_to_birthday"]), (26, 4, 23, "Sunday", 219))
        self.assertEqual(quick.age({"born": "2004-02-29", "on": "2027-02-28"})["summary"]["years"], 23)
        with self.assertRaises(CalcError):
            quick.age({"born": "2030-01-01", "on": "2026-01-01"})

    def test_break_even(self):
        s = quick.break_even({"fixed": "200000", "price": "1500", "variable": "900", "target": "60000", "expected": "500"})["summary"]
        self.assertEqual((s["units"], s["units_target"], s["expected_profit"], s["safety_margin"]), (334, 434, 100000.0, 33.3))            # (500 - 333.33) / 500
        with self.assertRaises(CalcError):
            quick.break_even({"fixed": "1", "price": "5", "variable": "9"})

    def test_subnet(self):
        r = quick.subnet({"address": "192.168.1.10/26", "subnets": "4"})
        s = r["summary"]
        self.assertEqual((s["network"], s["broadcast"], s["hosts"], s["mask"], s["private"]), ("192.168.1.0", "192.168.1.63", 62, "255.255.255.192", True))
        self.assertEqual([x["subnet"] for x in r["rows"]], ["192.168.1.0/28", "192.168.1.16/28", "192.168.1.32/28", "192.168.1.48/28"])
        with self.assertRaises(CalcError):
            quick.subnet({"address": "300.1.1.1/24"})

    def test_home_price(self):
        sales = "80, 2, 96000\n100, 3, 121000\n60, 2, 73000\n120, 4, 142000\n95, 3, 113000\n70, 2, 85000"
        s = quick.home_price({"size": "90", "rooms": "3", "sales": sales})["summary"]
        self.assertEqual(s["method"], "least squares on size and rooms")
        self.assertTrue(100000 < s["estimate"] < 115000)
        self.assertLess(s["low"], s["estimate"])
        s2 = quick.home_price({"size": "90", "sales": "80,2,96000\n100,3,121000"})["summary"]
        self.assertEqual((s2["method"], s2["estimate"]), ("median price per m²", 108450.0))
        with self.assertRaises(CalcError):
            quick.home_price({"size": "90", "sales": "80,2,96000"})


# ------------------------------------------------------------------ receipts
class TestReceipts(unittest.TestCase):
    def test_rwanda_receipt(self):
        text = "SIMBA SUPERMARKET\nDate: 12/12/2026 14:31\nMilk 1L  1,200\nSUBTOTAL 12,500\nVAT 18% 2,250\nTOTAL RWF 12,500\nCASH 15,000\nCHANGE 2,500"
        r = money.parse_receipt(text, TODAY)
        self.assertEqual((r["merchant"], r["date"], r["total"], r["currency"], r["category"]),
                         ("SIMBA SUPERMARKET", "2026-12-12", 12500.0, "RWF", "groceries"))

    def test_russian_and_french(self):
        r = money.parse_receipt('ООО "Пятёрочка"\nКассовый чек 05.12.2026\nМолоко 89.99\nИТОГ =135,49\nНаличными 200,00\nСдача 64,51', TODAY)
        self.assertEqual((r["total"], r["date"], r["category"]), (135.49, "2026-12-05", "groceries"))
        r = money.parse_receipt("Cafe de Paris\n2026-11-30\nCroissant 3,50\nTOTAL TTC 5,70 €\nTVA 10% 0,52", TODAY)
        self.assertEqual((r["total"], r["currency"], r["category"]), (5.7, "EUR", "eating_out"))

    def test_indian_grouping_and_no_keyword(self):
        self.assertEqual(money.parse_receipt("BIG BAZAAR\nGrand Total Rs. 1,23,456.50", TODAY)["total"], 123456.5)
        self.assertEqual(money.parse_receipt("Shop\nTea 2.50\nCake 4.75", TODAY)["total"], 4.75)
        self.assertEqual(money.amounts_in("Milk 1L  1,200  qty 2 12.50"), [1.0, 1200.0, 2.0, 12.5])

    def test_future_dates_ignored(self):
        self.assertEqual(money.find_date("Valid until 01/01/2030", TODAY), "")


# ------------------------------------------------------------------ market maths and news
class TestMarketMaths(unittest.TestCase):
    def test_stats(self):
        s = mk.stats(series())
        self.assertEqual(s["days"], 150)
        self.assertIsNotNone(s["volatility"])
        self.assertLessEqual(s["drawdown"], 0)
        self.assertIn(s["trend"], ("up", "down"))

    def test_crypto_comes_in_two_parts(self):
        import time as _time
        day0 = int(_time.time()) // 86400 * 86400
        candles = [[day0 - k * 86400, 1, 2, 1, 100 + k, 5] for k in range(1, 401)]
        get = FakeGet({"coinbase.com/products/BTC-USD": json.dumps(candles).encode()})
        rows, info = mk.fetch_crypto("BTC-USD", get=get)
        self.assertEqual(len(get.calls), 2)                       # at most 300 candles per answer
        self.assertEqual(len(rows), 400)                          # the same day twice is kept once
        self.assertEqual(info["source"], "Coinbase Exchange")

    def test_periods_are_calendar_days(self):
        from datetime import date as _d, timedelta as _t
        start = _d(2025, 1, 1)
        daily = [((start + _t(days=i)).isoformat(), 100.0 + i) for i in range(400)]          # crypto: every day
        s = mk.stats(daily)
        self.assertEqual(s["change_1w"], round((499 / 492 - 1) * 100, 2))                   # 7 days back, not 5 rows
        self.assertEqual(s["change_1y"], round((499 / 134 - 1) * 100, 2))
        self.assertEqual(s["low"], 134.0)                                                    # 52-week range
        week = [(d, v) for d, v in daily if _d.fromisoformat(d).weekday() < 5]             # shares: weekdays only
        self.assertEqual(mk.stats(week)["change_1w"], s["change_1w"])                       # same week, fewer rows
        # the same random walk has about the same volatility whether it has weekends or not
        import random
        rnd = random.Random(3)
        v, a = 100.0, []
        for i in range(700):
            v *= 1 + rnd.gauss(0, 0.02)
            a.append(((start + _t(days=i)).isoformat(), v))
        crypto = mk.stats(a)["volatility"]
        self.assertAlmostEqual(crypto, 2 * 365 ** 0.5, delta=3)

    def test_models_walk_forward(self):
        m = mk.models(series())
        self.assertEqual(m["tested_days"], 60)
        self.assertEqual(len(m["models"]), 4)
        self.assertEqual(sum(1 for x in m["models"] if x["best"]), 1)
        self.assertIsNone(m["models"][0]["direction"])        # "tomorrow = today" has no direction

    def test_mood(self):
        self.assertEqual(mk.mood("Inflation eases as growth remains strong")["label"], "hopeful")
        self.assertEqual(mk.mood("Board fines bank for violations")["label"], "worried")
        self.assertEqual(mk.mood("Inflation is not easing")["label"], "worried")      # negation flips
        self.assertEqual(mk.mood("Board meeting on Tuesday")["label"], "neutral")

    def test_feeds_rss_atom_and_entity_bomb(self):
        rss = b'<rss><channel><item><title>A</title><link>https://x.org/a</link><pubDate>Wed, 01 Apr 2026 11:30:00 +0200</pubDate></item></channel></rss>'
        self.assertEqual(mk.parse_feed(rss, "X")[0]["published"], "2026-04-01 11:30")
        atom = b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>B</title><link href="https://x.org/b"/><updated>2026-04-02T10:00:00Z</updated></entry></feed>'
        self.assertEqual(mk.parse_feed(atom, "X")[0]["link"], "https://x.org/b")
        bomb = b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aa"><!ENTITY b "&a;&a;">]><rss><channel><item><title>&b;</title></item></channel></rss>'
        with self.assertRaises(mk.MarketError):
            mk.parse_feed(bomb, "B")
        js = b'<rss><channel><item><title>C</title><link>javascript:alert(1)</link></item></channel></rss>'
        self.assertEqual(mk.parse_feed(js, "X"), [])

    def test_symbols_and_csv(self):
        self.assertEqual(mk.kind_of("btc-usd"), ("crypto", "BTC-USD"))
        self.assertEqual(mk.kind_of("aapl"), ("stock", "AAPL"))
        with self.assertRaises(mk.MarketError):
            mk.kind_of("<script>")
        rows = mk.parse_price_csv("Date,Open,Close\n2026-12-02,1,312.5\n2026-12-01,1,310")
        self.assertEqual(rows[0], ("2026-12-01", 310.0, 0.0))
        with self.assertRaises(mk.MarketError):
            mk.parse_price_csv("date,close\n2026-12-01,abc")

    def test_chart_svg(self):
        svg = mk.chart_svg(series())
        self.assertTrue(svg.startswith("<svg") and 'class="s20"' in svg and 'class="s50"' in svg)
        self.assertIn('class="spark', mk.sparkline(series()))


# ------------------------------------------------------------------ scan to PDF
class TestScanPdf(unittest.TestCase):
    def test_pdf_with_watermark_and_password(self):
        pdf = scanpdf.build_pdf([jpeg(), jpeg(800, 500, "gray")], watermark="КОПИЯ", password="secret1")
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertIn(b"/Encrypt", pdf)

    def test_refuses_other_files(self):
        with self.assertRaises(scanpdf.ScanError):
            scanpdf.build_pdf([b"GIF89a fake"])
        with self.assertRaises(scanpdf.ScanError):
            scanpdf.build_pdf([])
        with self.assertRaises(scanpdf.ScanError):
            scanpdf.build_pdf([jpeg()] * 21)
        with self.assertRaises(scanpdf.ScanError):
            scanpdf.build_pdf([jpeg()], password="abc")


# ------------------------------------------------------------------ the pages
class TestPages(Base):
    def test_all_pages_open(self):
        for url in ("/services", "/money", "/markets", "/markets/news", "/scan", "/qr/read", "/vision", "/events"):
            self.assertEqual(self.c.get(url).status_code, 200, url)
        for slug in ("split-bill", "gpa", "bmi", "age", "break-even", "subnet", "home-price", "words", "equations", "matrix", "quadratic"):
            r = self.c.get("/tools/" + slug)
            self.assertEqual(r.status_code, 200, slug)
            self.assertNotIn(b"err-box", r.data, slug)
        self.assertEqual(self.c.get("/tools/nothing").status_code, 404)

    def test_tool_answers_from_the_address(self):
        r = self.c.get("/tools/words?amount=21001&currency=RUB&style=ru")
        self.assertTrue("Двадцать одна тысяча один рубль".encode() in r.data)
        r = self.c.get("/tools/equations?m=1+1+|+2%0A1+1+|+3")
        self.assertTrue(b"no solution" in r.data)
        r = self.c.get("/tools/bmi?weight=abc&height=175")
        self.assertTrue(b"err-box" in r.data)

    def test_menu_and_switch_off(self):
        r = self.c.get("/")
        self.assertTrue(b'href="/vision"' in r.data)
        self.store.save_site({"vision_on": ""}, "test")
        self.assertEqual(self.c.get("/vision").status_code, 404)
        self.assertNotIn(b'href="/vision"', self.c.get("/services").data)
        self.assertNotIn(b'href="/vision"', self.c.get("/").data)

    def test_camera_pages_headers(self):
        r = self.c.get("/scan")
        self.assertIn("camera=(self)", r.headers["Permissions-Policy"])
        self.assertIn("'wasm-unsafe-eval'", r.headers["Content-Security-Policy"])
        r = self.c.get("/money")
        self.assertIn("camera=()", r.headers["Permissions-Policy"])
        self.assertNotIn("unsafe-eval", r.headers["Content-Security-Policy"])

    def test_vendor_files(self):
        r = self.c.get("/vendor/opencv.js", headers={"Accept-Encoding": "gzip"})
        self.assertEqual((r.status_code, r.headers.get("Content-Encoding"), r.mimetype), (200, "gzip", "application/javascript"))
        self.assertIn("immutable", r.headers["Cache-Control"])
        r = self.c.get("/vendor/jsQR.js")                         # a browser without gzip gets the plain file
        self.assertIsNone(r.headers.get("Content-Encoding"))
        self.assertIn(b"jsQR", r.data[:5000] + r.data[-5000:])
        self.assertEqual(self.c.get("/vendor/tess/lang/eng.traineddata.gz").status_code, 200)
        for bad in ("/vendor/../app.py", "/vendor/LICENSES.txt", "/vendor/nothing.js"):
            self.assertEqual(self.c.get(bad).status_code, 404, bad)


class TestSections(Base):
    """The redesign of 1.6: one website in sections, every service in exactly one place."""

    def test_every_service_is_in_one_section_only(self):
        import sections
        keys = [it[0] for sec in sections.SECTIONS for it in sec["items"]]
        self.assertEqual(len(keys), len(set(keys)))
        endpoints = [(it[4], tuple(sorted(it[5].items()))) for sec in sections.SECTIONS for it in sec["items"]]
        self.assertEqual(len(endpoints), len(set(endpoints)))          # no page is listed twice under two names
        for sec in sections.SECTIONS:
            self.assertEqual(self.c.get("/services/" + sec["slug"]).status_code, 200, sec["slug"])
        self.assertEqual(self.c.get("/services/nothing").status_code, 404)

    def test_every_page_links_work(self):
        page = self.c.get("/services").get_data(as_text=True)
        links = set(re.findall(r'class="svc" href="([^"]+)"', page))
        self.assertGreaterEqual(len(links), 40)
        for url in links:
            self.assertEqual(self.c.get(url).status_code, 200, url)

    def test_old_addresses_go_to_the_new_place(self):
        for old, new in (("/apps", "/services"), ("/tools", "/services/tools"), ("/scan?mode=qr", "/qr/read"),
                         ("/generators/qr", "/qr")):
            r = self.c.get(old)
            self.assertEqual((r.status_code, r.headers["Location"]), (301, new), old)

    def test_one_place_for_qr_codes(self):
        self.assertNotIn(b'data-mode="qr"', self.c.get("/scan").data)               # the scanner reads documents only
        self.assertNotIn(b'href="/generators/qr"', self.c.get("/generators").data)  # no second QR maker
        r = self.c.get("/qr/read")
        self.assertIn("camera=(self)", r.headers["Permissions-Policy"])
        self.assertNotIn("unsafe-eval", r.headers["Content-Security-Policy"])     # jsQR needs no WebAssembly
        self.assertIn(b"qrread.js", r.data)

    def test_section_bar_and_menu(self):
        page = self.c.get("/calculator/tax-ke").get_data(as_text=True)
        bar = page[page.index('class="secbar"'):page.index("</nav>", page.index('class="secbar"'))]
        self.assertIn('href="/services/tax"', bar)
        self.assertIn('aria-current="page"', bar)
        self.assertIn('href="/calculator/vat"', bar)
        self.assertNotIn('href="/calculator/bond"', bar)                       # only the services of this section
        self.assertNotIn('class="secbar"', self.c.get("/").get_data(as_text=True))
        self.assertIn('Plan your net pay with 50/30/20', page)                  # "works with"

    def test_merged_services(self):
        r = self.c.get("/markets?amount=50&from=EUR&to=USD").get_data(as_text=True)
        self.assertIn('class="conv-out"', r)
        self.assertIn(" USD</b>", r)
        self.assertIn("The amount must be a number.", self.c.get("/markets?amount=abc").get_data(as_text=True))
        self.post("/money", {"action": "profile", "income": "1000", "currency": "USD",
                             "needs_pct": "50", "wants_pct": "30", "savings_pct": "20"})
        self.post("/money", {"action": "add", "amount": "400", "currency": "USD", "category": "housing"})
        page = self.c.get("/money").get_data(as_text=True)
        self.assertIn("/calculator/budget?", page)
        link = re.search(r'href="(/calculator/budget\?[^"]+)"', page).group(1).replace("&amp;", "&")
        for part in ("income=1000", "needs=400", "wants=0", "savings=0"):
            self.assertIn(part, link)
        self.assertEqual(self.c.get(link).status_code, 200)

    def test_search_data_and_translation(self):
        page = self.c.get("/").get_data(as_text=True)
        data = json.loads(page[page.index('id="svcData">') + 13:page.index("</script>", page.index('id="svcData">'))])
        self.assertTrue(any(d["u"] == "/qr/read" for d in data))
        self.c.get("/lang/ru")
        page = self.c.get("/services/tax").get_data(as_text=True)
        self.assertIn("<h1>Налог</h1>", page)
        self.assertIn("Налог на зарплату в Кении", page)


class TestMoneyPages(Base):
    def test_add_summary_delete_and_csv(self):
        month = date.today().strftime("%Y-%m")
        self.post("/money", {"action": "profile", "income": "1000", "currency": "USD", "needs_pct": "50", "wants_pct": "30", "savings_pct": "20"})
        for amount, cat in (("400", "housing"), ("350", "eating_out"), ("150", "savings")):
            r = self.post("/money", {"action": "add", "amount": amount, "currency": "USD", "category": cat, "note": "=cmd"})
            self.assertEqual(r.status_code, 302)
        s = self.app.v16["book"].month_summary(self._owner(), month)
        bars = {b["kind"]: b for b in s["bars"]}
        self.assertEqual((bars["needs"]["ok"], bars["wants"]["ok"], bars["savings"]["ok"]), (True, False, False))
        self.assertIn("Wants are above", s["advice"])
        csv = self.c.get("/money.csv?m=" + month).data.decode()
        self.assertIn("'=cmd", csv)                              # no formula in Excel
        with self.store.connect() as c:
            eid = c.execute("SELECT id FROM expenses ORDER BY id LIMIT 1").fetchone()[0]
        self.post("/money", {"action": "delete", "id": str(eid)})
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0], 2)

    def _owner(self):
        with self.store.connect() as c:
            return c.execute("SELECT owner FROM expenses LIMIT 1").fetchone()[0]

    def test_wrong_entries(self):
        for form in ({"amount": "-1"}, {"amount": "abc"}, {"amount": "5", "day": "2999-01-01"}, {"amount": "5", "currency": "<b>"}):
            r = self.post("/money", {"action": "add", **form}, follow_redirects=True)
            self.assertIn(b"flash error", r.data, form)
        r = self.post("/money", {"action": "profile", "income": "100", "needs_pct": "60", "wants_pct": "30", "savings_pct": "20"}, follow_redirects=True)
        self.assertTrue(b"add up to 100" in r.data)

    def test_other_people_cannot_delete(self):
        self.post("/money", {"action": "add", "amount": "5", "category": "fun"})
        with self.store.connect() as c:
            eid = c.execute("SELECT id FROM expenses").fetchone()[0]
        other = self.client()
        self.post("/money", {"action": "delete", "id": str(eid)}, other)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM expenses").fetchone()[0], 1)

    def test_receipt_endpoint_and_prefill(self):
        r = self.api("/money/receipt", {"text": "SHOP\nTOTAL 1,500.00 KES"})
        self.assertEqual((r.json["total"], r.json["currency"]), (1500.0, "KES"))
        r = self.c.get("/money?amount=1500&currency=KES&source=receipt&note=SHOP")
        self.assertTrue(b"Read from a receipt" in r.data)
        self.assertEqual(self.c.post("/money/receipt", json={"text": "x"}).status_code, 400)       # no CSRF token

    def test_entries_move_into_the_account(self):
        self.post("/money", {"action": "add", "amount": "12", "category": "groceries"})
        self.post("/markets", {"action": "add", "symbol": "BTC-USD"})
        self.user(client=self.c)
        with self.store.connect() as c:
            self.assertTrue(c.execute("SELECT owner FROM expenses").fetchone()[0].startswith("u:"))
            self.assertTrue(c.execute("SELECT owner FROM market_watch").fetchone()[0].startswith("u:"))


class TestMarketPages(Base):
    def setUp(self):
        super().setUp()
        rows = series(120, 60000)
        candles = [[int(datetime.fromisoformat(d).timestamp()), v - 1, v + 1, v, v, vol] for d, v, vol in rows][::-1]
        rss = b'<rss><channel><item><title>Growth stays strong</title><link>https://fed.example/1</link><pubDate>Wed, 01 Apr 2026 11:30:00 +0200</pubDate></item>' \
              b'<item><title>Risks to banks rise</title><link>https://fed.example/2</link></item></channel></rss>'
        self.get = FakeGet({"coinbase.com/products/BTC-USD": json.dumps(candles).encode(),
                            "alphavantage": json.dumps({"Note": "Thank you for using Alpha Vantage! Our standard API call frequency is 25 requests per day."}).encode(),
                            "federalreserve.gov": rss, "ecb.europa.eu": OSError("timed out")})
        self.app.v16["markets"].get = self.get
        self.store.save_site({"market_symbols": "BTC-USD, AAPL"}, "test")

    def test_dashboard_crypto_stock_and_news(self):
        r = self.c.get("/markets")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(b"Coinbase Exchange" in r.data)
        self.assertTrue(b"ALPHAVANTAGE_KEY" in r.data)          # the key is missing: explained
        self.assertTrue(b"Growth stays strong" in r.data)
        m = self.app.v16["markets"].news_mood()
        self.assertEqual((m["total"], m["counts"].get("hopeful")), (2, 1))
        self.assertIn("timed out", self.app.v16["markets"].news_errors())

    def test_cache_is_used(self):
        self.c.get("/markets/s/BTC-USD")
        n = len([u for u in self.get.calls if "coinbase" in u])
        self.c.get("/markets/s/BTC-USD")
        self.assertEqual(len([u for u in self.get.calls if "coinbase" in u]), n)

    def test_symbol_page_with_models(self):
        r = self.c.get("/markets/s/BTC-USD")
        self.assertTrue(b"Learning models" in r.data)
        self.assertTrue(b"mp-chart" in r.data)
        self.assertEqual(self.c.get("/markets/s/%3Cx%3E").status_code, 404)

    def test_watch_list(self):
        self.post("/markets", {"action": "add", "symbol": "eth-usd"})
        self.post("/markets", {"action": "add", "symbol": "bad symbol!"})
        owner = self._owner()
        self.assertEqual(self.app.v16["markets"].watch(owner), ["ETH-USD"])
        self.post("/markets", {"action": "remove", "symbol": "ETH-USD"})
        self.assertEqual(self.app.v16["markets"].watch(owner), [])

    def _owner(self):
        with self.store.connect() as c:
            r = c.execute("SELECT owner FROM market_watch LIMIT 1").fetchone()
        return r[0]

    def test_admin_csv_upload(self):
        st = self.staff()
        r = self.post("/admin/superapp", {"action": "prices", "name": "rse-bk", "text": "date,close\n2026-12-01,310\n2026-12-02,312.5"}, st)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(b"312.50" in self.c.get("/markets/s/CSV:RSE-BK").data)
        self.assertEqual(st.get("/admin/superapp").status_code, 200)
        self.assertEqual(self.c.get("/admin/superapp").status_code, 302)          # visitors go to the staff login


class TestScanPages(Base):
    def test_pdf_route(self):
        data = {"csrf_token": "tok", "title": "My scan", "watermark": "COPY",
                "pages": [(io.BytesIO(jpeg()), "p1.jpg"), (io.BytesIO(jpeg()), "p2.jpg")]}
        r = self.c.post("/scan/pdf", data=data, content_type="multipart/form-data")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertIn("My-scan.pdf", r.headers["Content-Disposition"])
        r = self.c.post("/scan/pdf", data={"csrf_token": "tok", "pages": [(io.BytesIO(b"not a picture"), "x.jpg")]},
                        content_type="multipart/form-data")
        self.assertEqual(r.status_code, 400)


class TestEvents(Base):
    def setUp(self):
        super().setUp()
        self.org = self.user("org@mail.example")
        r = self.post("/events", {"title": "Graduation party", "starts": (datetime.now() + timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M"),
                                  "place": "Hall 2", "capacity": "6", "tables": "2", "seats": "3", "open_signup": "1", "chat_on": "1"}, self.org)
        self.eid = int(r.headers["Location"].rstrip("/").split("/")[-1])
        self.book = self.app.v16["events"]
        self.e = self.book.get(self.eid)

    def add(self, text):
        return self.post(f"/events/{self.eid}", {"action": "guests", "lines": text}, self.org, follow_redirects=True)

    def guests(self):
        return self.book.guests(self.eid)

    def test_guests_seats_and_capacity(self):
        self.add("Ana Uwase, ana@mail.example, , Family\nBen, , , Family\nChloé, , , Friends\nДмитрий, , , Work")
        g = self.guests()
        self.assertEqual([(x["table_no"], x["seat_no"]) for x in g], [(1, 1), (1, 2), (1, 3), (2, 1)])
        self.assertEqual(len({x["token"] for x in g}), 4)
        r = self.add("Aa1\nAa2\nAa3")
        self.assertTrue(b"Only 2 places are left" in r.data)
        r = self.add("Ana, not-an-email")
        self.assertTrue(b"Line 1" in r.data)

    def test_only_the_organizer(self):
        other = self.user("other@mail.example")
        self.assertEqual(other.get(f"/events/{self.eid}").status_code, 404)
        self.assertEqual(other.get(f"/events/{self.eid}/guests.csv").status_code, 404)
        self.assertEqual(self.client().get(f"/events/{self.eid}").status_code, 302)        # sign in first

    def test_ticket_answer_and_freed_seat(self):
        self.add("Ana\nBen")
        ana = self.guests()[0]
        r = self.c.get("/t/" + ana["token"])
        self.assertTrue(b"<svg" in r.data)
        self.post("/t/" + ana["token"], {"action": "rsvp", "rsvp": "no"})
        self.assertEqual((self.book.guest(ana["token"])["rsvp"], self.book.guest(ana["token"])["table_no"]), ("no", 0))
        self.post("/t/" + ana["token"], {"action": "rsvp", "rsvp": "yes"})
        self.assertEqual(self.book.guest(ana["token"])["table_no"], 1)
        self.assertEqual(self.c.get("/t/nonexistenttoken000").status_code, 404)

    def test_door(self):
        self.add("Ana\nBen")
        ana, ben = self.guests()
        url = f"/checkin/{self.e['code']}/{self.e['checkin_key']}"
        self.assertEqual(self.c.get(f"/checkin/{self.e['code']}/wrong-key").status_code, 404)
        r = self.api(url, {"token": f"https://calcwise.fly.dev/t/{ana['token']}", "by": "Door 1"})
        self.assertEqual((r.json["status"], r.json["guest"]["table"], r.json["arrived"]), ("welcome", 1, 1))
        self.assertEqual(self.api(url, {"token": ana["token"]}).json["status"], "again")
        self.assertEqual(self.api(url, {"token": "abc"}).json["status"], "unknown")
        self.post("/t/" + ben["token"], {"action": "rsvp", "rsvp": "no"})
        self.assertEqual(self.api(url, {"token": ben["token"]}).json["status"], "declined")
        # a ticket of another event
        r = self.post("/events", {"title": "Other", "starts": "2026-12-30T10:00", "capacity": "5"}, self.org)
        other = self.book.get(int(r.headers["Location"].split("/")[-1]))
        self.book.add_guests(other, [ev.check_guest({"name": "Zoe"})])
        zoe = self.book.guests(other["id"])[0]
        self.assertEqual(self.api(url, {"token": zoe["token"]}).json["status"], "other_event")
        s = self.book.stats(self.e)
        self.assertEqual((s["arrived"], len(s["timeline"])), (2, 1))
        # a new secret link stops the old one
        self.post(f"/events/{self.eid}", {"action": "new_key"}, self.org)
        self.assertEqual(self.c.get(url).status_code, 404)

    def test_self_registration_and_full(self):
        r = self.post(f"/e/{self.e['code']}", {"name": "Walk In", "email": "walk@mail.example"})
        self.assertIn("/t/", r.headers["Location"])
        self.assertEqual(self.guests()[0]["rsvp"], "yes")
        self.add("Aa\nBb\nCc\nDd\nEe")
        self.assertIn(b"full", self.c.get(f"/e/{self.e['code']}").data)
        self.post(f"/events/{self.eid}", {"action": "update", "title": "Graduation party", "starts": self.e["starts"], "capacity": "6",
                                         "tables": "2", "seats": "3"}, self.org)
        self.assertEqual(self.post(f"/e/{self.e['code']}", {"name": "Late"}).status_code, 403)       # sign-up closed

    def test_chat(self):
        self.add("Ana\nBen")
        ana, ben = self.guests()
        self.post("/t/" + ana["token"], {"action": "say", "body": "Hello <b>all</b>"})
        msgs = self.c.get(f"/t/{ben['token']}/chat.json").json
        self.assertEqual((msgs[0]["author"], msgs[0]["body"]), ("Ana", "Hello <b>all</b>"))
        self.assertFalse(b"<b>all</b>" in self.c.get("/t/" + ben["token"]).data)                     # escaped on the page
        self.post(f"/events/{self.eid}", {"action": "hide", "mid": str(msgs[0]["id"])}, self.org)
        self.assertEqual(self.c.get(f"/t/{ben['token']}/chat.json").json, [])
        r = self.post("/t/" + ana["token"], {"action": "say", "body": "again"}, follow_redirects=True)
        self.assertTrue(b"Wait a few seconds" in r.data)

    def test_files(self):
        self.add("Ana Uwase, ana@mail.example, , Family\n=SUM(A1), , , x")
        r = self.c.get(f"/e/{self.e['code']}.ics")
        self.assertTrue(b"BEGIN:VEVENT" in r.data)
        self.assertTrue(b"SUMMARY:Graduation party" in r.data)
        self.assertTrue(all(len(line.encode()) <= 75 for line in r.data.decode().split("\r\n")))
        csv = self.org.get(f"/events/{self.eid}/guests.csv").data.decode()
        self.assertIn("'=SUM(A1)", csv)
        for kind in ("invitations", "tables"):
            r = self.org.get(f"/events/{self.eid}/cards.pdf?kind={kind}")
            self.assertTrue(r.data.startswith(b"%PDF"), kind)

    def test_invitations_and_reminders(self):
        self.add("Ana, ana@mail.example\nBen")
        self.post(f"/events/{self.eid}", {"action": "invite"}, self.org)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM outbox WHERE kind = 'event'").fetchone()[0], 1)
        self.assertEqual(self.app.event_reminders(), 1)                 # the event starts in 5 hours
        self.assertEqual(self.app.event_reminders(), 0)                 # only once

    def test_delete(self):
        self.add("Ana")
        tok = self.guests()[0]["token"]
        self.post(f"/events/{self.eid}", {"action": "delete"}, self.org)
        self.assertIsNone(self.book.get(self.eid))
        self.assertEqual(self.c.get("/t/" + tok).status_code, 404)


if __name__ == "__main__":
    unittest.main()
