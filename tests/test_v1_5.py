"""Tests of CalcWise version 1.5: the administrator password from the secrets, SMS and WhatsApp alerts, goal tracking,
the scheduled jobs and the separate worker, passkeys (with a fake device), the widget and the colours of embedded
calculators, the tax calculators without internet (compared with taxes.py in Node.js), the e-mail check of new
accounts, the new-device notice, search engines and the launch checklist."""

import hashlib
import io
import json
import os
import random
import shutil
import struct
import subprocess
import sys
import time
import unittest
from datetime import date
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v2 import Base  # noqa: E402

import jobs  # noqa: E402
import passkeys as pk  # noqa: E402
import sms  # noqa: E402
import tracking  # noqa: E402
import v15  # noqa: E402
from store import StoreError  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
AT = {"AT_USERNAME": "sandbox", "AT_API_KEY": "at-key"}
TWILIO = {"TWILIO_ACCOUNT_SID": "AC123", "TWILIO_AUTH_TOKEN": "tw-token", "TWILIO_FROM": "+15005550006",
          "TWILIO_WHATSAPP_FROM": "+14155238886"}
PHONE = "+250788123456"


class FakeHTTP:
    """Answers like urlopen and keeps every request."""

    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, req, timeout=None):
        self.calls.append(req)
        if isinstance(self.answer, Exception):
            raise self.answer
        answer = self.answer

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return Resp(json.dumps(answer).encode())


AT_OK = {"SMSMessageData": {"Recipients": [{"statusCode": 101, "status": "Success", "messageId": "ATX1"}]}}


def outbox(store, channel=None):
    with store.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM outbox ORDER BY id")]
    return [r for r in rows if channel is None or r["channel"] == channel]


def uid_of(store, email):
    with store.connect() as c:
        return c.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]


# ====================================================================== 1. the administrator password from the secrets
class TestAdminSecrets(Base):
    def test_new_secret_resets_the_password(self):
        acc = self.acc
        self.assertEqual(acc.ensure_admin("admin@calcwise.example", "admin2026"), "")      # first start of 1.5: same password
        self.assertEqual(acc.ensure_admin("admin@calcwise.example", "admin2026"), "")      # unchanged secret: nothing
        self.assertEqual(acc.ensure_admin("admin@calcwise.example", "a-new-password-2026"), "reset")
        c = self.client()
        r = self.post("/admin/login", {"email": "admin@calcwise.example", "password": "admin2026"}, c)
        self.assertEqual(r.status_code, 400)
        self.staff("admin@calcwise.example", "a-new-password-2026")
        self.assertIn("Administrator password set from the ADMIN_PASSWORD secret", [a["action"] for a in self.store.audit_log()])

    def test_password_changed_in_the_back_office_is_kept(self):
        acc = self.acc
        acc.ensure_admin("admin@calcwise.example", "admin2026")
        with self.store.connect() as c:
            sid = c.execute("SELECT id FROM staff WHERE email = 'admin@calcwise.example'").fetchone()[0]
        with self.store.connect() as c:
            from werkzeug.security import generate_password_hash
            c.execute("UPDATE staff SET password_hash = ? WHERE id = ?", (generate_password_hash("chosen-later-99"), sid))
        self.assertEqual(acc.ensure_admin("admin@calcwise.example", "admin2026"), "")      # the same secret: no reset
        self.staff("admin@calcwise.example", "chosen-later-99")

    def test_new_email_makes_a_new_administrator_and_switches_on(self):
        with self.store.connect() as c:
            c.execute("UPDATE staff SET active = 0 WHERE email = 'admin@calcwise.example'")
        self.assertEqual(self.acc.ensure_admin("Owner@Mail.example", "owner-pass-2026"), "reset")
        self.staff("owner@mail.example", "owner-pass-2026")
        self.assertEqual(self.acc.ensure_admin("admin@calcwise.example", "back-in-2026"), "reset")
        self.staff("admin@calcwise.example", "back-in-2026")                                # switched on again


# ====================================================================== 2. SMS and WhatsApp
class TestSmsRules(unittest.TestCase):
    def test_normalize(self):
        self.assertEqual(sms.normalize("0788 123 456", "RW"), PHONE)
        self.assertEqual(sms.normalize("+254 712 345678"), "+254712345678")
        for bad in ("", "12", "+250 252 123 456", "hello"):              # empty, too short, a landline, letters
            with self.assertRaises(sms.SmsError):
                sms.normalize(bad, "RW")

    def test_test_numbers_and_mask(self):
        self.assertTrue(sms.is_test_number("+12025550123"))
        self.assertFalse(sms.is_test_number(PHONE))
        self.assertEqual(sms.masked(PHONE), "+2507 ••••• 456")

    def test_provider_choice(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(sms.provider(), "")
        with mock.patch.dict(os.environ, dict(AT, **TWILIO), clear=True):
            self.assertEqual(sms.provider(), "africastalking")
            with mock.patch.dict(os.environ, {"SMS_PROVIDER": "twilio"}):
                self.assertEqual(sms.provider(), "twilio")
        with mock.patch.dict(os.environ, TWILIO, clear=True):
            self.assertEqual(sms.provider(), "twilio")
            self.assertTrue(sms.whatsapp_configured())

    def test_africastalking_and_twilio_requests(self):
        with mock.patch.dict(os.environ, AT, clear=True):
            http = FakeHTTP(AT_OK)
            sms.deliver({"to_addr": PHONE, "body": "Hi", "channel": "sms"}, http)
            req = http.calls[0]
            self.assertEqual(req.full_url, sms.AT_SANDBOX_URL)
            self.assertEqual(req.get_header("Apikey"), "at-key")
            self.assertIn(b"to=%2B250788123456", req.data)
            with self.assertRaises(OSError):
                sms.deliver({"to_addr": PHONE, "body": "Hi", "channel": "sms"},
                            FakeHTTP({"SMSMessageData": {"Recipients": [{"statusCode": 405, "status": "InsufficientBalance"}]}}))
        with mock.patch.dict(os.environ, TWILIO, clear=True):
            http = FakeHTTP({"sid": "SM1"})
            sms.deliver({"to_addr": PHONE, "body": "Hi", "channel": "whatsapp"}, http)
            self.assertIn("/Accounts/AC123/Messages.json", http.calls[0].full_url)
            self.assertIn(b"To=whatsapp%3A%2B250788123456", http.calls[0].data)
            self.assertIn(b"From=whatsapp%3A%2B14155238886", http.calls[0].data)
            self.assertTrue(http.calls[0].get_header("Authorization").startswith("Basic "))

    def test_short(self):
        self.assertEqual(sms.short("Rate alert", "Your  alert\nwas reached."), "Rate alert: Your alert was reached.")
        self.assertEqual(len(sms.short("", "x" * 500)), 300)


class TestSmsOutbox(Base):
    def test_outbox_sends_retries_and_limits(self):
        with mock.patch.dict(os.environ, AT):
            sms.queue(self.store, PHONE, "Rate alert", "USD -> RWF reached", "sms")
            sms.queue(self.store, "+12025550123", "Rate alert", "test number", "sms")
            jobs.process_outbox(self.store, opener=FakeHTTP(AT_OK))
            st = {r["to_addr"]: r["status"] for r in outbox(self.store, "sms")}
            self.assertEqual(st[PHONE], "sent")
            self.assertEqual(st["+12025550123"], "not sent (test number)")
            sms.queue(self.store, PHONE, "Rate alert", "again", "sms")
            jobs.process_outbox(self.store, opener=FakeHTTP(OSError("down")))
            self.assertEqual(outbox(self.store, "sms")[-1]["status"], "retry")
            self.store.save_site({"sms_month_limit": "1"}, "test")
            with self.store.connect() as c:
                c.execute("UPDATE outbox SET next_try = 0")
            jobs.process_outbox(self.store, opener=FakeHTTP(AT_OK))
            self.assertEqual(outbox(self.store, "sms")[-1]["status"], "kept (monthly SMS limit)")
        sms.queue(self.store, PHONE, "x", "no provider", "sms")
        with mock.patch.dict(os.environ, {}, clear=True):
            jobs.process_outbox(self.store)
        self.assertEqual(outbox(self.store, "sms")[-1]["status"], "kept (no SMS provider)")

    def phone_user(self):
        c = self.user()
        uid = uid_of(self.store, "ana@mail.example")
        with mock.patch.dict(os.environ, AT):
            r = self.post("/account/phone", {"action": "set", "phone": "0788 123 456"}, c)
            self.assertEqual(r.status_code, 302)
        code_sms = outbox(self.store, "sms")[-1]
        self.assertEqual(code_sms["to_addr"], PHONE)
        code = "".join(ch for ch in code_sms["body"] if ch.isdigit())[:6]
        return c, uid, code

    def test_phone_code_flow(self):
        c, uid, code = self.phone_user()
        self.assertFalse(self.acc.user(uid)["phone_verified"])
        wrong = "000000" if code != "000000" else "111111"
        self.post("/account/phone", {"action": "verify", "code": wrong}, c)
        self.assertFalse(self.acc.user(uid)["phone_verified"])
        self.post("/account/phone", {"action": "verify", "code": code}, c)
        u = self.acc.user(uid)
        self.assertTrue(u["phone_verified"])
        self.assertTrue(u["sms_alerts"])
        with self.store.connect() as con:
            self.assertNotIn(code, con.execute("SELECT phone_code FROM users WHERE id = ?", (uid,)).fetchone()[0] or "")
        self.post("/account/phone", {"action": "remove"}, c)
        self.assertEqual(self.acc.user(uid)["phone"], "")

    def test_five_wrong_codes_lock_the_code(self):
        c, uid, code = self.phone_user()
        for _ in range(5):
            with self.assertRaises(StoreError):
                self.store.verify_phone(uid, "999999" if code != "999999" else "888888")
        with self.assertRaises(StoreError):
            self.store.verify_phone(uid, code)                                   # even the right code is refused now

    def test_code_too_old(self):
        c, uid, code = self.phone_user()
        with self.store.connect() as con:
            con.execute("UPDATE users SET phone_code_at = ? WHERE id = ?", (time.time() - 601, uid))
        with self.assertRaises(StoreError):
            self.store.verify_phone(uid, code)

    def test_alert_goes_by_sms_and_whatsapp(self):
        c, uid, code = self.phone_user()
        self.store.verify_phone(uid, code)
        self.store.set_phone_alerts(uid, True, True)
        with mock.patch.dict(os.environ, dict(AT, **TWILIO)):
            self.acc.add_alert(uid, "USD", "RWF", "above", "1", {"USD", "RWF"})
            self.app.fx.on_new_rates({"USD": 1.0, "RWF": 1400.0})
        chans = [r["channel"] for r in outbox(self.store) if r["kind"] == "alert"]
        self.assertIn("sms", chans)
        self.assertIn("whatsapp", chans)
        page = self.staff().get("/admin/outbox").get_data(as_text=True)          # the back office shows the number masked
        self.assertIn("+2507 ••••• 456", page)
        self.assertNotIn(PHONE, page)


# ====================================================================== 3. goal tracking and scheduled jobs
SG = {"target": "1,200,000", "current": "100000", "years": "2", "rate": "6"}


class TestTrackingMaths(unittest.TestCase):
    def test_plan_reaches_the_goal(self):
        p = tracking.plan_of("savings-goal", SG)
        self.assertEqual(p["months"], 24)
        self.assertAlmostEqual(tracking.grow(p["start"], p["monthly"], p["rate"], p["months"]), 1200000, delta=1)
        self.assertIsNone(tracking.plan_of("loan", {"amount": 5}))
        self.assertIsNone(tracking.plan_of("savings-goal", {"target": "x"}))

    def test_on_track_ahead_behind(self):
        p = tracking.plan_of("savings-goal", SG)
        m = round(p["monthly"])
        today = date(2026, 3, 15)
        on = tracking.progress(p, "2026-01", [{"month": f"2026-0{k}", "deposit": m, "balance": None} for k in (1, 2, 3)], today)
        self.assertEqual(on["summary"]["status"], "on_track")
        self.assertEqual(on["summary"]["months_left"], 21)
        behind = tracking.progress(p, "2026-01", [{"month": "2026-01", "deposit": m, "balance": None}], today)["summary"]
        self.assertEqual(behind["status"], "behind")
        self.assertGreater(behind["monthly_needed"], p["monthly"])
        # paying the catch-up amount from now on reaches the planned end
        self.assertAlmostEqual(tracking.grow(behind["balance"], behind["monthly_needed"], p["rate"], 21), behind["final_plan"], delta=1)
        ahead = tracking.progress(p, "2026-01", [{"month": "2026-01", "deposit": m, "balance": 900000}], today)["summary"]
        self.assertEqual(ahead["status"], "ahead")
        self.assertTrue(tracking.progress(p, "2026-01", [{"month": "2026-01", "deposit": m, "balance": 900000}], today)["rows"][0]["given"])

    def test_investment_and_retirement_plans(self):
        inv = tracking.plan_of("investment", {"principal": "1000", "monthly_deposit": "100", "rate": "12", "years": "2",
                                              "compounding": "monthly"})
        self.assertAlmostEqual(inv["rate"], 0.01)
        self.assertEqual(inv["months"], 24)
        ret = tracking.plan_of("retirement", {"age": "30", "retire_age": "60", "savings": "0", "monthly": "50", "return_before": "6"})
        self.assertEqual(ret["months"], 360)

    def test_reminder_text(self):
        t = tracking.reminder_text("Car", {"status": "behind", "difference": -5000, "monthly_needed": 300,
                                           "planned_balance": 10000, "balance": 5000}, "RWF", "https://x/1")
        self.assertIn("behind your plan by 5,000 RWF", t)
        self.assertIn("300 RWF a month", t)
        self.assertIn("https://x/1", t)


class TestTrackingPages(Base):
    def saved(self, client, kind="savings-goal", inputs=None):
        r = self.api("/api/saved", {"kind": kind, "name": "Car fund", "inputs": inputs or SG, "currency": "RWF"}, client)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        return r.get_json()["id"]

    def test_track_a_plan(self):
        c = self.user()
        sid = self.saved(c)
        page = c.get(f"/saved/{sid}/track").get_data(as_text=True)
        self.assertIn("Start tracking", page)
        self.post(f"/saved/{sid}/track", {"action": "start", "month": date.today().strftime("%Y-%m")}, c)
        self.post(f"/saved/{sid}/track", {"action": "entry", "month": date.today().strftime("%Y-%m"), "deposit": "40,000"}, c)
        page = c.get(f"/saved/{sid}/track").get_data(as_text=True)
        self.assertIn("track-chart", page)
        self.assertRegex(page, "You are behind your plan|You are on track|You are ahead")
        self.assertIn("📊 Progress", c.get("/saved").get_data(as_text=True))
        r = self.post(f"/saved/{sid}/track", {"action": "entry", "month": "2001-01", "deposit": "5"}, c)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(self.store.track_get(f"u:{uid_of(self.store, 'ana@mail.example')}", sid)["entries"]), 1)
        self.assertEqual(self.client().get(f"/saved/{sid}/track").status_code, 404)        # someone else
        self.post(f"/saved/{sid}/track", {"action": "stop"}, c)
        self.assertEqual(self.store.track_get(f"u:{uid_of(self.store, 'ana@mail.example')}", sid)["track_start"], "")

    def test_loan_cannot_be_tracked(self):
        c = self.user()
        sid = self.saved(c, "loan", {"amount": 1000000, "rate": 12, "months": 24})
        self.assertEqual(c.get(f"/saved/{sid}/track").status_code, 302)

    def test_monthly_e_mail_once_and_only_to_confirmed_addresses(self):
        c = self.user()
        uid = uid_of(self.store, "ana@mail.example")
        sid = self.saved(c)
        self.post(f"/saved/{sid}/track", {"action": "start", "month": date.today().strftime("%Y-%m")}, c)
        self.post(f"/saved/{sid}/track", {"action": "remind", "on": "1"}, c)
        self.assertEqual(self.app.monthly_plan_emails(), 0)                    # the e-mail is not confirmed yet
        with self.store.connect() as con:
            con.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (uid,))
        self.assertEqual(self.app.monthly_plan_emails(), 1)
        self.assertEqual(self.app.monthly_plan_emails(), 0)                    # once a month
        mail = [r for r in outbox(self.store) if r["kind"] == "plan"][-1]
        self.assertIn("Car fund", mail["subject"])
        self.assertIn(f"/saved/{sid}/track", mail["body"])

    def test_scheduled_jobs_and_heartbeat(self):
        calls = []
        sched = [("demo_job", lambda: calls.append(1) or 1, 3600)]
        jobs._LOOKED.pop("demo_job", None)
        jobs.run_scheduled(self.store, sched)
        jobs.run_scheduled(self.store, sched)                                  # not again within the hour
        self.assertEqual(len(calls), 1)
        self.assertIn("demo_job", self.store.jobs_state())
        w = jobs.Worker(self.store, None, scheduled=[], mode="process")
        w.tick()
        self.assertTrue(self.store.setting("worker.beat").endswith("|process"))

    def test_worker_module(self):
        src = open(os.path.join(ROOT, "worker.py")).read()
        self.assertIn('os.environ["CALCWISE_WORKER"] = "0"', src)
        self.assertIn("signal.SIGTERM", src)
        self.assertIn('worker = "python worker.py"', open(os.path.join(ROOT, "fly.toml")).read())


# ====================================================================== 4. passkeys with a fake device
def cbor(v):
    def head(major, n):
        if n < 24:
            return bytes([major << 5 | n])
        for info, size in ((24, 1), (25, 2), (26, 4), (27, 8)):
            if n < 1 << (8 * size):
                return bytes([major << 5 | info]) + n.to_bytes(size, "big")
    if v is None:
        return bytes([0xf6])
    if isinstance(v, bool):
        return bytes([0xf5 if v else 0xf4])
    if isinstance(v, int):
        return head(0, v) if v >= 0 else head(1, -1 - v)
    if isinstance(v, bytes):
        return head(2, len(v)) + v
    if isinstance(v, str):
        b = v.encode()
        return head(3, len(b)) + b
    if isinstance(v, list):
        return head(4, len(v)) + b"".join(cbor(x) for x in v)
    if isinstance(v, dict):
        return head(5, len(v)) + b"".join(cbor(k) + cbor(x) for k, x in v.items())
    raise TypeError(v)


class Device:
    """A passkey device: makes keys, signs like a phone would."""

    def __init__(self, rsa_key=False):
        self.rsa = rsa_key
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048) if rsa_key else ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(16)
        self.count = 0
        self.user_handle = None

    def cose(self):
        if self.rsa:
            n = self.key.public_key().public_numbers()
            return {1: 3, 3: -257, -1: n.n.to_bytes(256, "big"), -2: n.e.to_bytes(3, "big")}
        n = self.key.public_key().public_numbers()
        return {1: 2, 3: -7, -1: 1, -2: n.x.to_bytes(32, "big"), -3: n.y.to_bytes(32, "big")}

    def auth_data(self, rp_id, flags, with_cred=False):
        self.count += 1
        out = hashlib.sha256(rp_id.encode()).digest() + bytes([flags]) + struct.pack(">I", self.count)
        if with_cred:
            out += b"\0" * 16 + struct.pack(">H", len(self.cred_id)) + self.cred_id + cbor(self.cose())
        return out

    def create(self, opts, origin="http://localhost", rp_id="localhost"):
        self.user_handle = opts["user"]["id"]
        cd = json.dumps({"type": "webauthn.create", "challenge": opts["challenge"], "origin": origin}).encode()
        att = cbor({"fmt": "none", "attStmt": {}, "authData": self.auth_data(rp_id, 0x45, True)})
        return {"id": pk.b64u(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": pk.b64u(cd), "attestationObject": pk.b64u(att)}}

    def get(self, opts, origin="http://localhost", rp_id="localhost", flags=0x05, count=None):
        cd = json.dumps({"type": "webauthn.get", "challenge": opts["challenge"], "origin": origin}).encode()
        ad = self.auth_data(rp_id, flags)
        if count is not None:
            ad = ad[:33] + struct.pack(">I", count)
        msg = ad + hashlib.sha256(cd).digest()
        sig = self.key.sign(msg, padding.PKCS1v15(), hashes.SHA256()) if self.rsa else self.key.sign(msg, ec.ECDSA(hashes.SHA256()))
        return {"id": pk.b64u(self.cred_id), "type": "public-key",
                "response": {"clientDataJSON": pk.b64u(cd), "authenticatorData": pk.b64u(ad), "signature": pk.b64u(sig),
                             "userHandle": self.user_handle}}


class TestPasskeys(Base):
    def json(self, url, body, client):
        return client.post(url, json=body, headers={"X-CSRF-Token": "tok"})

    def add(self, client, dev, name="My phone"):
        opts = self.json("/passkeys/register/options", {}, client).get_json()
        self.assertEqual(opts["rp"]["id"], "localhost")
        self.assertEqual([p["alg"] for p in opts["pubKeyCredParams"]], [-7, -257])
        return self.json("/passkeys/register", {"name": name, "credential": dev.create(opts)}, client)

    def login(self, dev, client=None, **kw):
        c = client or self.client()
        opts = self.json("/passkeys/login/options", {}, c).get_json()
        return c, self.json("/passkeys/login", {"credential": dev.get(opts, **kw)}, c)

    def test_register_and_sign_in(self):
        c = self.user()
        dev = Device()
        r = self.add(c, dev)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        page = c.get("/account").get_data(as_text=True)
        self.assertIn("My phone", page)
        api_part = page.split("Developer API keys", 1)[1] if "Developer API keys" in page else ""
        self.assertNotIn("My phone", api_part)                       # the passkey must not appear among the API keys
        c2, r = self.login(dev)
        self.assertEqual(r.status_code, 200, r.get_data(as_text=True))
        self.assertEqual(r.get_json()["next"], "/saved")
        self.assertIn("Ana", c2.get("/account").get_data(as_text=True))
        with self.store.connect() as con:
            row = con.execute("SELECT * FROM user_passkeys").fetchone()
        self.assertIn("BEGIN PUBLIC KEY", row["public_key"])
        self.assertGreater(row["sign_count"], 0)

    def test_rsa_passkey(self):
        c = self.user()
        dev = Device(rsa_key=True)
        self.assertEqual(self.add(c, dev).status_code, 200)
        self.assertEqual(self.login(dev)[1].status_code, 200)

    def test_attacks_are_refused(self):
        c = self.user()
        dev = Device()
        self.add(c, dev)
        self.assertEqual(self.login(dev, origin="https://evil.example")[1].status_code, 400)      # another website
        self.assertEqual(self.login(dev, rp_id="evil.example")[1].status_code, 400)               # key of another site
        self.assertEqual(self.login(dev, flags=0x00)[1].status_code, 400)                          # nobody pressed
        self.assertEqual(self.login(dev, count=1)[1].status_code, 400)                             # copied (old counter)
        c3 = self.client()
        opts = self.json("/passkeys/login/options", {}, c3).get_json()
        cred = dev.get(opts)
        cred["response"]["signature"] = pk.b64u(b"\x30\x06\x02\x01\x01\x02\x01\x01")               # a false signature
        self.assertEqual(self.json("/passkeys/login", {"credential": cred}, c3).status_code, 400)
        c4 = self.client()                                                                          # no options asked
        self.assertEqual(self.json("/passkeys/login", {"credential": dev.get({"challenge": "x"})}, c4).status_code, 400)
        stranger = Device()
        self.assertEqual(self.login(stranger)[1].status_code, 400)                                  # unknown passkey
        cred = dev.get(self.json("/passkeys/login/options", {}, c3).get_json())
        cred["response"]["userHandle"] = pk.user_handle(999)
        self.assertEqual(self.json("/passkeys/login", {"credential": cred}, c3).status_code, 400)

    def test_challenge_used_once(self):
        c = self.user()
        dev = Device()
        self.add(c, dev)
        c2 = self.client()
        opts = self.json("/passkeys/login/options", {}, c2).get_json()
        cred = dev.get(opts)
        self.assertEqual(self.json("/passkeys/login", {"credential": cred}, c2).status_code, 200)
        c2.post("/logout", data={"csrf_token": "tok"})
        with c2.session_transaction() as s:
            s["csrf"] = "tok"
        self.assertEqual(self.json("/passkeys/login", {"credential": cred}, c2).status_code, 400)   # replayed

    def test_two_step_still_asked_without_fingerprint(self):
        c = self.user()
        dev = Device()
        self.add(c, dev)
        uid = uid_of(self.store, "ana@mail.example")
        with self.store.connect() as con:
            con.execute("UPDATE users SET totp_secret = 'JBSWY3DPEHPK3PXP' WHERE id = ?", (uid,))
        _, r = self.login(dev, flags=0x01)                                     # present, but no fingerprint / PIN
        self.assertEqual(r.get_json()["next"], "/login?code=1")
        _, r = self.login(dev, flags=0x05)                                     # with fingerprint: no code needed
        self.assertEqual(r.get_json()["next"], "/saved")

    def test_last_way_in_cannot_be_removed(self):
        c = self.user()
        dev = Device()
        self.add(c, dev)
        uid = uid_of(self.store, "ana@mail.example")
        with self.store.connect() as con:
            con.execute("UPDATE users SET password_set = 0 WHERE id = ?", (uid,))
            pid = con.execute("SELECT id FROM user_passkeys").fetchone()[0]
        self.post(f"/account/passkeys/{pid}/delete", {}, c)
        self.assertEqual(len(self.store.passkeys(uid)), 1)
        with self.store.connect() as con:
            con.execute("UPDATE users SET password_set = 1 WHERE id = ?", (uid,))
        self.post(f"/account/passkeys/{pid}/delete", {}, c)
        self.assertEqual(self.store.passkeys(uid), [])

    def test_cbor_and_cose(self):
        self.assertEqual(pk.cbor_decode(cbor({1: [-7, b"ab", "x", True, None]}))[0], {1: [-7, b"ab", "x", True, None]})
        with self.assertRaises(pk.PasskeyError):
            pk.cbor_decode(b"\x5a\x00\x00\x00\x09ab")                         # cut off
        with self.assertRaises(pk.PasskeyError):
            pk.cose_to_pem({1: 1, 3: -8})                                     # Ed25519 is not supported

    def test_switched_off(self):
        self.store.save_site({"passkeys": ""}, "test")
        self.assertEqual(self.json("/passkeys/login/options", {}, self.c).status_code, 404)
        self.assertNotIn("pkLogin", self.c.get("/login").get_data(as_text=True))


# ====================================================================== 5. widget, embed colours, API languages
class TestWidget(Base):
    def test_widget_js(self):
        r = self.c.get("/widget.js")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["Access-Control-Allow-Origin"], "*")
        self.assertIn("attachShadow", r.get_data(as_text=True))
        self.assertIn("data-calcwise", self.c.get("/calculator/loan").get_data(as_text=True))

    def test_api_in_other_languages(self):
        j = self.c.get("/api/v1/calculators?lang=fr").get_json()
        loan = next(c for c in j["calculators"] if c["kind"] == "loan")
        self.assertEqual(loan["fields"][0]["label"], "Montant du prêt")
        self.assertIn("monthly_payment", j["labels"])
        r = self.c.post("/api/v1/calc/loan?lang=ru", json={"amount": "", "rate": 12, "months": 24})
        self.assertIn("обязательно", r.get_json()["errors"]["amount"])
        r = self.c.post("/api/v1/calc/loan?lang=xx", json={"amount": 1000, "rate": 12, "months": 24})
        self.assertTrue(r.get_json()["sentence"].startswith("Your EMI"))

    def test_embed_colours(self):
        page = self.c.get("/embed/loan?accent=ff0000&bg=fff&text=111111&radius=40&font=serif&theme=dark").get_data(as_text=True)
        self.assertIn("--accent:#ff0000", page)
        self.assertIn("--bg:#fff", page)
        self.assertIn("--r:30px", page)                                         # at most 30
        self.assertIn('data-theme="dark"', page)
        self.assertIn("own-font", page)
        bad = self.c.get('/embed/loan?accent=red;background:url(x)&font=comic&radius=-3').get_data(as_text=True)
        self.assertNotIn("url(x)", bad)
        self.assertNotIn("comic", bad)
        self.assertIn("ResizeObserver", self.c.get("/static/app.js").get_data(as_text=True))


# ====================================================================== 6. tax calculators without internet
@unittest.skipUnless(NODE, "Node.js is needed for the offline tax calculators")
class TestOfflineTaxes(Base):
    def test_same_answers_as_the_server(self):
        self.store.save_site({"limit_api": "10000"}, "test")
        tt = self.c.get("/tax-tables.json").get_json()
        self.assertEqual(set(tt["calcs"]), {"tax-rw", "tax-ru", "tax-ke", "tax-ug", "tax-in", "tax-tz", "tax-ng"})
        rnd = random.Random(15)
        cases = []
        for kind in sorted(tt["calcs"]):
            for _ in range(40):
                d = {"amount": rnd.choice([0, 1000, 55555.55, 250000, 1.5e6, 6e6, 5.085e6, 2.5e7]),
                     "amount_type": rnd.choice(["gross", "net"]), "period": rnd.choice(["month", "year"]),
                     "allowances": rnd.choice([0, 0, 5000, 120000]), "benefits": rnd.choice([0, 8000, 300000]),
                     "rent": rnd.choice([0, 1.2e6]), "own_deductions": rnd.choice([0, 150000])}
                if kind == "tax-in":
                    d["regime"] = rnd.choice(["new", "old", "x"])
                cases.append((kind, d))
        cases += [("tax-ke", {"amount": ""}), ("tax-in", {"amount": "abc"}), ("tax-rw", {"amount": -5}),
                  ("tax-ng", {"amount": 100, "period": "week"})]
        script = ("const OC=require(process.argv[1]);const inp=JSON.parse(require('fs').readFileSync(0,'utf8'));"
                  "OC.setTaxTables(inp.t);process.stdout.write(JSON.stringify(inp.c.map(([k,d])=>{try{return OC.calculate(k,d)}"
                  "catch(e){return {error:e.message,field:e.field}}})));")
        out = json.loads(subprocess.run([NODE, "-e", script, os.path.join(ROOT, "static", "offline_calc.js")],
                                        input=json.dumps({"t": tt, "c": cases}), capture_output=True, text=True, check=True).stdout)
        for (kind, d), js in zip(cases, out):
            r = self.api(f"/api/calc/{kind}", d)
            py = r.get_json()
            if r.status_code != 200:
                self.assertEqual(js.get("error"), py["errors"][js["field"]], (kind, d))
                continue
            for key in ("summary", "schedule", "contributions"):
                self.assertEqual(py[key], js[key], (kind, d, key))

    def test_tables_follow_the_editor_and_are_cached(self):
        r = self.c.get("/tax-tables.json")
        etag = r.headers["ETag"]
        self.assertEqual(self.c.get("/tax-tables.json", headers={"If-None-Match": etag}).status_code, 304)
        sw = self.c.get("/sw.js").get_data(as_text=True)
        self.assertIn("'/tax-tables.json'", sw)
        self.assertIn("'/calculator/tax-ke'", sw)
        self.assertIn("Salary tax", self.c.get("/offline").get_data(as_text=True))
        self.store.save_site({"offline_taxes": ""}, "test")
        self.assertEqual(self.c.get("/tax-tables.json").status_code, 404)


# ====================================================================== 7. e-mail check, new-device notice
class TestAccounts15(Base):
    def test_new_account_confirms_its_e_mail(self):
        with mock.patch.dict(os.environ, {"SMTP_HOST": "smtp.test", "MAIL_FROM": "no-reply@calcwise.example"}):
            c = self.user("ana@mail.example")
            uid = uid_of(self.store, "ana@mail.example")
            self.assertFalse(self.acc.user(uid)["email_verified"])
            self.assertIn("Please confirm your e-mail address", c.get("/account").get_data(as_text=True))
        mail = [r for r in outbox(self.store) if r["kind"] == "verify"][-1]
        link = mail["body"].split("http://localhost", 1)[1].split()[0]
        token = link.rsplit("/", 1)[1]
        bad = token[:-1] + ("0" if token[-1] != "0" else "1")
        self.client().get("/verify/" + bad)
        self.assertFalse(self.acc.user(uid)["email_verified"])
        self.client().get(link)
        self.assertTrue(self.acc.user(uid)["email_verified"])

    def test_old_link_and_other_account(self):
        secret = self.app.config["SECRET_KEY"]
        self.user("ana@mail.example")
        uid = uid_of(self.store, "ana@mail.example")
        old = v15.verify_token(secret, uid, "ana@mail.example", time.time() - 8 * 86400)
        self.assertIsNone(v15.check_verify_token(secret, old, lambda u: "ana@mail.example"))
        tok = v15.verify_token(secret, uid, "ana@mail.example")
        self.assertIsNone(v15.check_verify_token(secret, tok, lambda u: "other@mail.example"))   # e-mail changed
        self.assertEqual(v15.check_verify_token(secret, tok, lambda u: "ana@mail.example"), uid)

    def test_unconfirmed_address_gets_no_alert_e_mail(self):
        self.user("ana@mail.example")
        uid = uid_of(self.store, "ana@mail.example")
        self.acc.add_alert(uid, "USD", "RWF", "above", "1", {"USD", "RWF"})
        self.app.fx.on_new_rates({"USD": 1.0, "RWF": 1400.0})
        self.assertFalse([r for r in outbox(self.store) if r["kind"] == "alert"])
        with self.store.connect() as con:
            con.execute("UPDATE users SET email_verified = 1 WHERE id = ?", (uid,))
            con.execute("UPDATE rate_alerts SET triggered_at = ''")
        self.app.fx.on_new_rates({"USD": 1.0, "RWF": 1401.0})
        self.assertTrue([r for r in outbox(self.store) if r["kind"] == "alert"])

    def test_old_accounts_count_as_confirmed(self):
        self.store.save_site({"email_verify": ""}, "test")
        self.user("bob@mail.example")
        self.assertTrue(self.acc.user(uid_of(self.store, "bob@mail.example"))["email_verified"])

    def test_new_device_notice(self):
        c = self.user("ana@mail.example")
        c.get("/account")                                                       # the first device: no notice
        self.assertFalse([r for r in outbox(self.store) if r["kind"] == "notice"])
        c2 = self.client()
        r = self.post("/login", {"email": "ana@mail.example", "password": "secret123"}, c2)
        self.assertEqual(r.status_code, 302)
        c2.get("/account")
        notes = [r for r in outbox(self.store) if r["kind"] == "notice"]
        self.assertEqual(len(notes), 1)
        self.assertIn("new device", notes[0]["body"])
        c2.get("/saved")
        self.assertEqual(len([r for r in outbox(self.store) if r["kind"] == "notice"]), 1)   # once


# ====================================================================== 7b. times are kept exactly (PostgreSQL: no 4-byte REAL)
class TestExactTimes(Base):
    def test_time_columns_keep_seconds(self):
        t = 1765000000.25
        with self.store.connect() as c:
            c.execute("INSERT INTO outbox (to_addr, subject, body, kind, created_at, next_try) VALUES ('a@b.example', 's', 'b', 'x', 'now', ?)", (t,))
            back = c.execute("SELECT next_try FROM outbox ORDER BY id DESC LIMIT 1").fetchone()[0]
        self.assertAlmostEqual(back, t, places=2)
        if self.store.db.is_postgres:
            with self.store.connect() as c:
                n = c.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema = current_schema() "
                              "AND data_type = 'real'").fetchone()[0]
            self.assertEqual(n, 0)


# ====================================================================== 8. search engines and the launch checklist
class TestLaunch(Base):
    def test_robots_sitemap_security(self):
        robots = self.c.get("/robots.txt").get_data(as_text=True)
        self.assertIn("Disallow: /admin", robots)
        self.assertIn("Sitemap: http://localhost/sitemap.xml", robots)
        sm = self.c.get("/sitemap.xml").get_data(as_text=True)
        self.assertIn("<loc>http://localhost/calculator/loan</loc>", sm)
        self.assertNotIn("/admin", sm)
        sec = self.c.get("/.well-known/security.txt").get_data(as_text=True)
        self.assertIn("Contact: http://localhost/contact", sec)
        self.assertIn("Expires: ", sec)

    def test_share_tags_and_structured_data(self):
        page = self.c.get("/").get_data(as_text=True)
        self.assertIn('property="og:image" content="http://localhost/static/img/og.png"', page)
        self.assertIn('"@type": "WebApplication"', page)
        self.assertIn('<link rel="canonical" href="http://localhost/">', page)
        self.assertEqual(self.c.get("/static/img/og.png").status_code, 200)
        self.assertIn('"@type": "FAQPage"', self.c.get("/faq").get_data(as_text=True))

    def test_launch_page(self):
        c = self.staff()
        page = c.get("/admin/launch").get_data(as_text=True)
        self.assertIn("Launch checklist", page)
        self.assertIn("Mail server", page)
        self.assertIn("No demo staff accounts are active", page)
        self.assertIn("No mail server is set", c.get("/admin").get_data(as_text=True))
        r = self.post("/admin/launch", {}, c)
        self.assertEqual(r.status_code, 302)
        self.assertIn("test", [r["kind"] for r in outbox(self.store)])
        ed = self.staff("editor@calcwise.example", "editor2026")
        self.assertNotEqual(ed.get("/admin/launch").status_code, 200)


if __name__ == "__main__":
    unittest.main()
