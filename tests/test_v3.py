"""Tests of CalcWise version 1.3: taxes of Kenya, Uganda and India, the QR code maker with 37 kinds,
site settings, maintenance mode, forgotten passwords, the e-mail outbox, the administrator managing
every account (also his own details), sign-out everywhere, interface translations, what-if, heavy tails
and the upgrade of a version 1.2 database."""

import io
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v2 import Base  # noqa: E402

import mailer  # noqa: E402
import qrcodes  # noqa: E402
from calculators import simulate  # noqa: E402
from store import StoreError  # noqa: E402


LOAN = {"amount": "5000000", "rate": "16", "months": "36", "fee": "1.5"}


def tiny_png():
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (40, 30), "#0d9488").save(buf, "PNG")
    buf.seek(0)
    return buf


# ------------------------------------------------------------------ taxes
class TestNewTaxes(Base):
    def tax(self, country, amount, **kw):
        r = self.c.get(f"/api/v1/tax/{country}", query_string={"amount": amount, **kw})
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()["summary"]

    def test_kenya_100000(self):
        s = self.tax("KE", 100000)          # NSSF 6,000 + SHIF 2,750 + housing 1,500 before PAYE; relief 2,400
        self.assertAlmostEqual(s["tax"], 19308.35, places=2)
        self.assertAlmostEqual(s["net"], 70441.65, places=2)
        self.assertAlmostEqual(s["relief"], 2400, places=2)

    def test_kenya_nssf_cap(self):
        s = self.tax("KE", 300000)
        rows = {c["name"]: c for c in self.c.get("/api/v1/tax/KE?amount=300000").get_json()["contributions"]}
        nssf = next(v for k, v in rows.items() if "NSSF" in k)
        self.assertAlmostEqual(nssf["employee"], 6480, places=2)
        self.assertGreater(s["tax"], 0)

    def test_uganda_1m(self):
        s = self.tax("UG", 1000000)
        self.assertAlmostEqual(s["tax"], 188250, places=2)

    def test_uganda_low_income_pays_nothing(self):
        self.assertEqual(self.tax("UG", 300000)["tax"], 0)

    def test_india_new_regime(self):
        self.assertAlmostEqual(self.tax("IN", 1500000)["tax"], 97500, places=2)
        self.assertEqual(self.tax("IN", 1275000)["tax"], 0)              # 87A rebate up to 12 lakh taxable
        self.assertAlmostEqual(self.tax("IN", 1300000)["tax"], 26000, places=2)   # marginal relief
        self.assertNotIn("rebate", self.tax("RW", 500000))                        # only the rules a country uses
        self.assertNotIn("cess", self.tax("KE", 100000))

    def test_tax_pages_and_editor_rules(self):
        for k in ("tax-ke", "tax-ug", "tax-in"):
            self.assertEqual(self.c.get(f"/calculator/{k}").status_code, 200)
        a = self.staff()
        r = a.get("/admin/taxes/IN")
        self.assertIn(b'name="rule_cess"', r.data)
        self.assertIn(b"before tax", a.get("/admin/taxes/KE").data)
        form = {"name": "India", "bands": "400000 0\n800000 5\n1200000 10\n1600000 15\n2000000 20\n2400000 25\nabove 30",
                "contributions": "", "valid_from": "2026-04-01", "source": "https://www.incometax.gov.in", "notes": "",
                "rule_deduction": "75000", "rule_rebate_limit": "1200000", "rule_cess": "4"}
        self.assertEqual(self.post("/admin/taxes/IN", form, a).status_code, 302)
        self.assertGreater(self.tax("IN", 1300000)["tax"], 26000)     # marginal relief switched off -> more tax
        form["rule_cess"] = "abc"
        self.assertEqual(self.post("/admin/taxes/IN", form, a).status_code, 400)


class TestHeavyTails(unittest.TestCase):
    def test_fat_tails_have_wider_extremes(self):
        args = dict(principal=1000, monthly=50, month_rate=0.08 / 12, volatility=15, years=20, inflation=0)
        n = simulate(**args, model="normal")
        f = simulate(**args, model="fat")
        self.assertEqual(n, simulate(**args, model="normal"))        # repeatable
        self.assertNotEqual(n, f)


# ------------------------------------------------------------------ QR codes
class TestQR(Base):
    def test_37_kinds_in_9_groups(self):
        self.assertEqual(len(qrcodes.CATEGORIES), 37)
        self.assertEqual(len(qrcodes.GROUPS), 9)
        for code, (group, icon, label, fields) in qrcodes.CATEGORIES.items():
            self.assertIn(group, qrcodes.GROUPS)
            self.assertEqual(self.c.get(f"/qr/{code}").status_code, 200, code)

    def test_payloads(self):
        p = qrcodes.payload
        self.assertTrue(p("vcard", {"first": "Ana", "last": "Test", "phone": "+250 788 000 000"}).startswith("BEGIN:VCARD"))
        self.assertEqual(p("wifi", {"ssid": "Cafe", "password": "abc;defgh", "security": "WPA"}), r"WIFI:T:WPA;S:Cafe;P:abc\;defgh;;")
        self.assertIn("wa.me/250788000000", p("whatsapp", {"phone": "+250 788 000 000"}))
        self.assertTrue(p("event", {"summary": "Meeting", "start": "2026-12-01T10:00"}).startswith("BEGIN:VEVENT"))
        self.assertTrue(p("upi", {"pa": "shop@bank", "pn": "Shop"}).startswith("upi://pay?"))
        with self.assertRaises(qrcodes.QRError):
            p("epc", {"name": "X", "iban": "DE00 1234"})                  # wrong IBAN check digits
        with self.assertRaises(qrcodes.QRError):
            p("url", {"url": "javascript:alert(1)"})

    def test_preview_download_formats_and_logo(self):
        body = {"category": "url", "data": {"url": "https://calcwise.fly.dev"}, "style": {"dark": "#123456", "label": "Scan me"}}
        r = self.api("/api/qr/preview", body)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["png"].startswith("data:image/png;base64,"))
        for fmt, start in (("png", b"\x89PNG"), ("svg", b"<?xml"), ("pdf", b"%PDF"), ("eps", b"%!PS")):
            r = self.api("/api/qr/download", dict(body, format=fmt))
            self.assertEqual(r.status_code, 200, fmt)
            self.assertTrue(r.data.startswith(start), fmt)
        import base64
        logo = "data:image/png;base64," + base64.b64encode(tiny_png().read()).decode()
        r = self.api("/api/qr/preview", dict(body, logo=logo))
        self.assertEqual(r.get_json()["error"].lower(), "h")             # a logo forces the strongest correction

    def test_errors_point_to_the_field(self):
        r = self.api("/api/qr/preview", {"category": "email", "data": {"to": ""}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["field"], "to")

    def test_batch_zip(self):
        r = self.post("/api/qr/batch", {"category": "url", "lines": "https://a.example\nhttps://b.example"})
        self.assertEqual(r.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(r.data)).namelist()
        self.assertEqual(sorted(names), ["list.txt", "qr_001.png", "qr_002.png"])

    def test_save_open_delete(self):
        r = self.api("/api/qr/save", {"category": "phone", "data": {"phone": "+250788000000"}, "name": "Shop phone"})
        qid = r.get_json()["id"]
        page = self.c.get(f"/qr/phone?load={qid}").get_data(as_text=True)
        self.assertIn("Shop phone", page)
        self.assertIn("+250788000000", page)
        other = self.client()
        self.assertEqual(self.post(f"/qr/saved/{qid}/delete", client=other).status_code, 404)   # not his
        self.assertEqual(self.post(f"/qr/saved/{qid}/delete").status_code, 302)

    def test_admin_switches_a_kind_off(self):
        a = self.staff()
        on = [c for c in qrcodes.CATEGORIES if c != "bitcoin"]
        r = a.post("/admin/qr", data={"csrf_token": "tok", "on": on, "color": "#112233"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.c.get("/qr/bitcoin").status_code, 404)
        self.assertEqual(self.api("/api/qr/preview", {"category": "bitcoin", "data": {}}).status_code, 400)
        self.assertIn("#112233", self.c.get("/qr").get_data(as_text=True))

    def test_editor_cannot_change_qr_kinds(self):
        a = self.staff()
        self.post("/admin/staff", {"action": "add", "name": "Ed Itor", "email": "ed@calcwise.example", "role": "editor",
                                   "password": "editor2026x"}, a)
        e = self.staff("ed@calcwise.example", "editor2026x")
        self.assertEqual(e.get("/admin/qr").status_code, 200)
        self.assertEqual(self.post("/admin/qr", {"on": "url"}, e).status_code, 403)


# ------------------------------------------------------------------ settings and maintenance
class TestSettings(Base):
    def test_site_name_colour_social_and_footer(self):
        a = self.staff()
        r = self.post("/admin/settings", {"site_name": "MoneyMath", "accent": "#aa3300", "social_links": "LinkedIn | https://www.linkedin.com/in/demo",
                                          "footer_copyright": "© MoneyMath demo", "registration_open": "1", "langs_enabled": ["en", "fr"]}, a)
        self.assertEqual(r.status_code, 302)
        page = self.c.get("/").get_data(as_text=True)
        for text in ("MoneyMath", "--accent:#aa3300", "https://www.linkedin.com/in/demo", "© MoneyMath demo"):
            self.assertIn(text, page)
        self.assertNotIn('href="/lang/ru', page)                       # Russian switched off
        self.assertEqual(self.store.site("langs_enabled"), "en,fr")

    def test_bad_values_are_refused(self):
        for bad in ({"accent": "red"}, {"max_saved": "5"}, {"social_links": "x | http://insecure"}, {"site_name": ""}):
            with self.assertRaises(StoreError):
                self.store.save_site(bad, "test")

    def test_logo_upload(self):
        a = self.staff()
        r = a.post("/admin/settings", data={"csrf_token": "tok", "site_name": "CalcWise", "logo": (tiny_png(), "logo.png")},
                   content_type="multipart/form-data")
        self.assertEqual(r.status_code, 302)
        r = self.c.get("/brand/logo.png")
        self.assertEqual(r.mimetype, "image/png")
        self.assertTrue(r.data.startswith(b"\x89PNG"))

    def test_registration_closed(self):
        self.store.save_site({"registration_open": ""}, "test")
        self.post("/register", {"name": "No One", "email": "no@mail.example", "password": "secret123", "password2": "secret123"})
        self.assertFalse(any(u["email"] == "no@mail.example" for u in self.acc.users()))

    def test_maintenance_mode(self):
        self.store.save_site({"maintenance": "1", "maintenance_text": "Back at 10:00."}, "test")
        r = self.c.get("/calculator/loan")
        self.assertEqual(r.status_code, 503)
        self.assertIn("Back at 10:00.", r.get_data(as_text=True))
        self.assertEqual(self.c.get("/admin/login").status_code, 200)
        a = self.staff()
        self.assertEqual(a.get("/calculator/loan").status_code, 200)     # staff can still test the site

    def test_limits_from_settings(self):
        self.store.save_site({"max_qr": "5"}, "test")
        for i in range(5):
            self.assertEqual(self.api("/api/qr/save", {"category": "text", "data": {"text": f"t{i}"}}).status_code, 200)
        self.assertEqual(self.api("/api/qr/save", {"category": "text", "data": {"text": "6"}}).status_code, 400)

    def test_backup_has_site_settings(self):
        a = self.staff()
        self.store.save_site({"site_name": "Backup Test"}, "test")
        data = a.get("/admin/backup.json").get_json()
        self.assertEqual(data["version"], 3)
        self.assertIn({"key": "site.site_name", "value": "Backup Test"}, data["tables"]["site_settings"])
        self.assertIn("rules", data["tables"]["tax_tables"][0])


# ------------------------------------------------------------------ e-mails and passwords
class TestMailAndReset(Base):
    def test_test_addresses_are_never_sent(self):
        for addr in ("a@b.example", "x@shop.test", "me@example.com", "y@host.localhost"):
            self.assertTrue(mailer.is_test_address(addr))
        self.assertFalse(mailer.is_test_address("someone@company.rw"))
        self.assertEqual(mailer.send(self.store, "a@b.example", "Hi", "Body"), "not sent (test address)")
        os.environ.pop("SMTP_HOST", None)
        self.assertEqual(mailer.send(self.store, "someone@company.rw", "Hi", "Body"), "kept (no mail server)")
        self.assertEqual(self.store.outbox()[0]["status"], "kept (no mail server)")

    def test_forgotten_password_flow(self):
        self.user()
        r = self.post("/forgot", {"email": "ana@mail.example"})
        self.assertEqual(r.status_code, 302)
        mail = self.store.outbox()[0]
        self.assertEqual(mail["to_addr"], "ana@mail.example")
        token = mail["body"].split("/reset/")[1].split()[0]
        self.assertEqual(self.c.get("/reset/" + token).status_code, 200)
        self.assertEqual(self.post("/reset/" + token, {"new": "newpass123", "new2": "newpass123"}).status_code, 302)
        self.assertEqual(self.c.get("/reset/" + token).status_code, 302)          # used once only
        r = self.post("/login", {"email": "ana@mail.example", "password": "newpass123"}, self.client())
        self.assertEqual(r.status_code, 302)

    def test_unknown_email_says_the_same(self):
        r = self.post("/forgot", {"email": "nobody@mail.example"}, follow_redirects=True)
        self.assertIn(b"If an account uses this e-mail", r.data)
        self.assertEqual(self.store.outbox(), [])

    def test_staff_reset_link_does_not_work_for_visitors(self):
        a = self.staff()
        self.post("/admin/forgot", {"email": "admin@calcwise.example"}, self.client())
        token = self.store.outbox()[0]["body"].split("/admin/reset/")[1].split()[0]
        self.assertEqual(self.c.get("/reset/" + token).status_code, 302)          # a staff token is not a visitor token
        self.assertEqual(self.c.get("/admin/reset/" + token).status_code, 200)
        self.assertEqual(a.get("/admin/outbox").status_code, 200)

    def test_reply_to_message_goes_to_outbox(self):
        self.post("/contact", {"name": "Eric Demo", "email": "eric@mail.example", "topic": "Question", "body": "How is the EMI worked out?"})
        a = self.staff()
        mine = lambda: [m for m in self.store.messages() if m["email"] == "eric@mail.example"]
        mid = mine()[0]["id"]
        self.post("/admin/messages", {"id": mid, "action": "reply", "reply": "Hello Eric, it is the standard formula."}, a)
        m = mine()[0]
        self.assertEqual(m["status"], "Answered")
        self.assertEqual(self.store.outbox()[0]["to_addr"], "eric@mail.example")
        self.post("/admin/messages", {"id": mid, "action": "delete"}, a)
        self.assertEqual(mine(), [])


# ------------------------------------------------------------------ the administrator manages everything
class TestAdminManages(Base):
    def test_own_profile_photo_and_language(self):
        a = self.staff()
        r = self.post("/admin/me", {"action": "profile", "name": "Amani U.", "email": "admin@calcwise.example", "phone": "+250 788 111 222",
                                    "job_title": "Head of content", "lang": "fr", "notes": "Works Monday to Friday."}, a)
        self.assertEqual(r.status_code, 302)
        st = self.acc.staff_member(1)
        self.assertEqual((st["name"], st["job_title"], st["phone"], st["lang"]), ("Amani U.", "Head of content", "+250 788 111 222", "fr"))
        r = a.post("/admin/me", data={"csrf_token": "tok", "action": "photo", "photo": (tiny_png(), "me.png")}, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(a.get("/admin/photo/1.png").data.startswith(b"\x89PNG"))
        self.assertIn("Tableau de bord", a.get("/admin").get_data(as_text=True))    # the back office in French

    def test_own_email_change_needs_password(self):
        a = self.staff()
        base = {"action": "profile", "name": "Amani", "email": "boss@calcwise.example"}
        self.post("/admin/me", base, a)
        self.assertEqual(self.acc.staff_member(1)["email"], "admin@calcwise.example")
        self.post("/admin/me", dict(base, password="admin2026"), a)
        self.assertEqual(self.acc.staff_member(1)["email"], "boss@calcwise.example")

    def test_bad_photo_is_refused(self):
        a = self.staff()
        r = a.post("/admin/me", data={"csrf_token": "tok", "action": "photo", "photo": (io.BytesIO(b"not a picture"), "x.png")},
                   content_type="multipart/form-data", follow_redirects=True)
        self.assertIn(b"Please choose a PNG", r.data)

    def test_sign_out_everywhere(self):
        a = self.staff()
        b = self.staff()
        self.post("/admin/me", {"action": "sign_out_all"}, a)
        self.assertEqual(b.get("/admin").status_code, 302)                   # the other browser is signed out too

    def test_admin_edits_a_visitor_fully(self):
        u = self.user()
        uid = self.acc.users()[0]["id"]
        self.api("/api/saved", {"kind": "loan", "name": "Car", "inputs": LOAN}, u)
        a = self.staff()
        self.assertEqual(a.get(f"/admin/users/{uid}").status_code, 200)
        self.post(f"/admin/users/{uid}", {"action": "details", "name": "Ana New", "email": "ana2@mail.example", "lang": "ru",
                                          "currency": "KES", "admin_note": "VIP", "email_alerts": "1"}, a)
        x = self.acc.user(uid)
        self.assertEqual((x["name"], x["email"], x["lang"], x["currency"], x["admin_note"]), ("Ana New", "ana2@mail.example", "ru", "KES", "VIP"))
        self.post(f"/admin/users/{uid}", {"action": "password", "password": "fresh1234", "password2": "fresh1234"}, a)
        self.assertEqual(u.get("/account").status_code, 302)                 # old session refused after a new password
        self.post(f"/admin/users/{uid}", {"action": "reset_link"}, a)
        self.assertEqual(self.store.outbox()[0]["to_addr"], "ana2@mail.example")
        self.post(f"/admin/users/{uid}", {"action": "delete", "confirm": "wrong@mail.example"}, a)
        self.assertIsNotNone(self.acc.user(uid))
        self.post(f"/admin/users/{uid}", {"action": "delete", "confirm": "ana2@mail.example"}, a)
        self.assertIsNone(self.acc.user(uid))

    def test_admin_edits_staff_and_keeps_one_admin(self):
        a = self.staff()
        self.post("/admin/staff", {"action": "add", "name": "Ed Itor", "email": "ed@calcwise.example", "role": "editor", "password": "editor2026x"}, a)
        sid = next(s["id"] for s in self.acc.staff() if s["email"] == "ed@calcwise.example")
        self.post(f"/admin/staff/{sid}", {"action": "details", "name": "Ed", "email": "ed@calcwise.example", "role": "editor",
                                          "active": "1", "job_title": "Translator", "lang": "fr"}, a)
        self.assertEqual(self.acc.staff_member(sid)["job_title"], "Translator")
        with self.assertRaises(StoreError):
            self.acc.staff_delete(1, 1, "test")                              # not himself
        self.post(f"/admin/staff/{sid}", {"action": "delete"}, a)
        self.assertIsNone(self.acc.staff_member(sid))
        self.assertEqual(a.get("/admin/staff/1").status_code, 302)          # own page -> My profile

    def test_saved_data_page_deletes(self):
        self.api("/api/saved", {"kind": "loan", "name": "Old", "inputs": LOAN})
        a = self.staff()
        self.assertIn(b"Old", a.get("/admin/saved").data)
        with self.store.connect() as c:
            sid = c.execute("SELECT id FROM saved WHERE name = 'Old'").fetchone()[0]
        self.post("/admin/saved", {"what": "calc", "id": str(sid)}, a)
        self.assertNotIn(b">Old<", a.get("/admin/saved").data)

    def test_interface_translation_override(self):
        a = self.staff()
        self.post("/admin/translations", {"lang": "fr", "english": "Saved", "value": "Mes favoris"}, a)   # a text of the menu
        self.c.get("/lang/fr")
        self.assertIn("Mes favoris", self.c.get("/").get_data(as_text=True))
        with self.assertRaises(StoreError):
            self.store.save_ui_override("Version {0}", "fr", "Version", "test")       # gaps must stay
        self.assertEqual(a.get("/admin/translations?lang=fr&q=compare").status_code, 200)

    def test_every_admin_page_opens(self):
        a = self.staff()
        for url in ("/admin", "/admin/me", "/admin/settings", "/admin/translations", "/admin/outbox", "/admin/qr", "/admin/saved",
                    "/admin/users", "/admin/staff", "/admin/usage", "/admin/backup", "/admin/audit", "/admin/taxes", "/admin/messages"):
            self.assertEqual(a.get(url).status_code, 200, url)

    def test_editor_cannot_open_admin_pages(self):
        a = self.staff()
        self.post("/admin/staff", {"action": "add", "name": "Ed Itor", "email": "ed@calcwise.example", "role": "editor", "password": "editor2026x"}, a)
        e = self.staff("ed@calcwise.example", "editor2026x")
        for url in ("/admin/settings", "/admin/outbox", "/admin/saved", "/admin/users/1", "/admin/staff/1"):
            self.assertEqual(e.get(url).status_code, 403, url)
        self.assertEqual(e.get("/admin/translations").status_code, 200)


# ------------------------------------------------------------------ what-if, visitors, account, upgrade
class TestMore(Base):
    def test_what_if(self):
        self.assertEqual(self.c.get("/what-if/loan").status_code, 200)
        r = self.api("/api/whatif/loan", {"field": "rate", "from": 10, "to": 22, "inputs": {"amount": "5000000", "months": "36"}})
        pts = r.get_json()["points"]
        self.assertEqual(len(pts), 13)
        pays = [p["summary"]["monthly_payment"] for p in pts]
        self.assertEqual(pays, sorted(pays))                                 # a higher rate never makes the payment smaller
        self.assertEqual(self.api("/api/whatif/loan", {"field": "rate", "from": 5, "to": 1}).status_code, 400)
        self.assertEqual(self.api("/api/whatif/loan", {"field": "password", "from": 1, "to": 2}).status_code, 400)

    def test_unique_visitors(self):
        for _ in range(3):
            self.c.get("/")
        self.client().get("/")
        self.assertEqual(sum(self.store.visitors(1).values()), 2)

    def test_visitor_signs_out_everywhere_and_email_alerts(self):
        u = self.user()
        uid = self.acc.users()[0]["id"]
        self.post("/account", {"action": "email_alerts", "on": "0"}, u)
        self.assertEqual(self.acc.user(uid)["email_alerts"], 0)
        other = self.client()
        self.post("/login", {"email": "ana@mail.example", "password": "secret123"}, other)
        self.post("/account", {"action": "sign_out_all"}, u)
        self.assertEqual(other.get("/account").status_code, 302)

    def test_upgrade_of_a_version_2_database(self):
        with self.store.connect() as c:
            for table, col in (("staff", "photo"), ("staff", "session_ver"), ("users", "admin_note"), ("tax_tables", "rules")):
                c.execute(f"ALTER TABLE {table} DROP COLUMN {col}")
        self.store.migrate()
        with self.store.connect() as c:
            self.assertIn("photo", c.columns("staff"))
            self.assertIn("rules", c.columns("tax_tables"))
        self.assertIn("IN", self.store.tax_tables())
        self.assertEqual(self.staff().get("/admin/me").status_code, 200)


if __name__ == "__main__":
    unittest.main()
