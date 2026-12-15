"""Tests of CalcWise version 1.4: sign-in with Google, Microsoft, Apple, Facebook, Yandex and GitHub (sso.py and
social.py), the calculators that work without internet (static/offline_calc.js, checked against calculators.py with
Node.js), the service worker that keeps them, and the new version names (1.1 ... 1.4)."""

import base64
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import unittest

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_v2 import Base  # noqa: E402

import app as app_module  # noqa: E402
import calculators  # noqa: E402
import generators  # noqa: E402
import sso  # noqa: E402
from store import StoreError  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B64 = sso.b64url
GOOGLE = {"GOOGLE_CLIENT_ID": "gid.apps", "GOOGLE_CLIENT_SECRET": "g-secret"}
CB = "http://localhost/auth/google/callback"


# ====================================================================== a fake provider
class FakeHTTP:
    """Answers like urlopen: {address start: dict / list / exception}."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, req, timeout=None):
        url = req.full_url if hasattr(req, "full_url") else req
        self.calls.append(req)
        for start, answer in self.routes.items():
            if url.startswith(start):
                if isinstance(answer, Exception):
                    raise answer

                class Resp(io.BytesIO):
                    def __enter__(self):
                        return self

                    def __exit__(self, *a):
                        return False
                return Resp(json.dumps(answer).encode())
        raise OSError("no route " + url)


class Idp:
    """A Google-like provider with its own RSA key."""

    def __init__(self):
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        nums = self.key.public_key().public_numbers()
        self.jwks = {"keys": [{"kty": "RSA", "kid": "k1", "alg": "RS256",
                               "n": B64(nums.n.to_bytes(256, "big")), "e": B64(nums.e.to_bytes(3, "big"))}]}

    def token(self, nonce, sub="g-123", email="new.person@realmail.local", verified=True, **extra):
        head = B64(json.dumps({"alg": "RS256", "kid": "k1", "typ": "JWT"}).encode())
        claims = dict({"iss": "https://accounts.google.com", "aud": "gid.apps", "sub": sub, "email": email,
                       "email_verified": verified, "name": "New Person", "nonce": nonce, "exp": time.time() + 600}, **extra)
        body = B64(json.dumps(claims).encode())
        sig = self.key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{head}.{body}.{B64(sig)}"

    def http(self, saved, **kw):
        tok = self.token(**dict({"nonce": saved["nonce"]}, **kw))
        return FakeHTTP({"https://oauth2.googleapis.com/token": {"id_token": tok, "access_token": "at"},
                         "https://www.googleapis.com/oauth2/v3/certs": self.jwks})


class SocialBase(Base):
    def setUp(self):
        super().setUp()
        self.social = self.app.social
        self.social.env = dict(GOOGLE)
        self.idp = Idp()

    def run_flow(self, **kw):
        _, saved = sso.start(self.social.config("google"), CB)
        self.social.http = self.idp.http(saved, **kw)
        return self.social.finish("google", saved, {"state": saved["state"], "code": "c1"}, CB)

    def browser_flow(self, client, extra_args="", **kw):
        """The whole way through the pages: our button, the provider, back to our callback."""
        r = client.get("/auth/google" + extra_args)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].startswith("https://accounts.google.com/"))
        with client.session_transaction() as s:
            saved = dict(s["sso"])
        self.social.http = self.idp.http(saved, **kw)
        return client.get(f"/auth/google/callback?state={saved['state']}&code=c1")


# ====================================================================== 1. the rules (store level)
class TestSocialRules(SocialBase):
    def test_buttons_only_with_keys(self):
        self.assertEqual([p["id"] for p in self.social.providers()], ["google"])
        self.assertEqual(sso.enabled({}), [])
        both = sso.enabled(dict(GOOGLE, MICROSOFT_CLIENT_ID="m", MICROSOFT_CLIENT_SECRET="s", GITHUB_CLIENT_ID="x"))
        self.assertEqual([p["id"] for p in both], ["google", "microsoft"])              # GitHub has no secret
        with self.assertRaises(StoreError):
            self.social.config("facebook")

    def test_start_has_state_nonce_and_pkce(self):
        url, saved = sso.start(self.social.config("google"), CB)
        for part in ("state=" + saved["state"], "nonce=" + saved["nonce"], "code_challenge_method=S256",
                     "prompt=select_account"):
            self.assertIn(part, url)
        self.assertNotIn(saved["verifier"], url)                                         # the secret half stays here

    def test_new_account_has_no_password_until_chosen(self):
        who = self.run_flow()
        self.assertEqual((who["email"], who["verified"], who["subject"]), ("new.person@realmail.local", True, "g-123"))
        self.assertEqual(self.social.resolve("google", who), ("new", None))
        uid = self.social.register("google", who, "New Person", "fr")
        m = self.social.methods(uid)
        self.assertFalse(m["password"])
        self.assertEqual([r["provider"] for r in m["logins"]], ["google"])
        self.assertEqual(self.acc.user(uid)["lang"], "fr")
        self.assertEqual(self.social.resolve("google", who), ("user", uid))                # next time: at once
        with self.assertRaises(StoreError):
            self.acc.login("new.person@realmail.local", "")                              # nobody knows the password
        with self.assertRaises(StoreError):
            self.social.first_password(uid, "Chosen123", "Other123")
        self.social.first_password(uid, "Chosen123", "Chosen123")
        self.assertEqual(self.acc.login("new.person@realmail.local", "Chosen123")[0]["id"], uid)
        with self.assertRaises(StoreError):
            self.social.first_password(uid, "Again1234", "Again1234")

    def test_verified_email_links_existing_account_and_tells_owner(self):
        uid, _ = self.acc.register({"name": "Old User", "email": "old.user@realmail.local", "password": "secret123",
                                    "password2": "secret123"})
        who = self.run_flow(email="old.user@realmail.local", sub="g-old")
        self.assertEqual(self.social.resolve("google", who), ("link", uid))
        with self.store.connect() as c:
            subjects = [r[0] for r in c.execute("SELECT subject FROM outbox WHERE to_addr = ?", ("old.user@realmail.local",))]
        self.assertIn("Google was linked to your CalcWise account", subjects)

    def test_unverified_email_never_links(self):
        uid, _ = self.acc.register({"name": "Old User", "email": "old.user@realmail.local", "password": "secret123",
                                    "password2": "secret123"})
        who = self.run_flow(email="old.user@realmail.local", verified=False, sub="g-x")
        self.assertEqual(self.social.resolve("google", who), ("new", None))
        with self.assertRaises(StoreError):                                               # and the e-mail is taken
            self.social.register("google", who)
        self.assertEqual(self.social.methods(uid)["logins"], [])

    def test_bad_answers_are_refused(self):
        _, saved = sso.start(self.social.config("google"), CB)
        cases = [({"aud": "another.app"}, "another application"), ({"iss": "https://evil.example"}, "another issuer"),
                 ({"exp": time.time() - 3600}, "expired"), ({"nonce": "other"}, "does not match")]
        for extra, words in cases:
            self.social.http = self.idp.http(saved, **extra)
            with self.assertRaises(StoreError) as e:
                self.social.finish("google", saved, {"state": saved["state"], "code": "c"}, CB)
            self.assertIn(words, str(e.exception))
        self.social.http = self.idp.http(saved)
        with self.assertRaises(StoreError):                                               # another browser's answer
            self.social.finish("google", saved, {"state": "forged", "code": "c"}, CB)
        with self.assertRaises(StoreError):                                               # too slow
            self.social.finish("google", dict(saved, at=time.time() - 3600), {"state": saved["state"], "code": "c"}, CB)
        other = Idp()                                                                     # signed with another key
        self.social.http = FakeHTTP({"https://oauth2.googleapis.com/token": {"id_token": other.token(saved["nonce"])},
                                     "https://www.googleapis.com/oauth2/v3/certs": self.idp.jwks})
        with self.assertRaises(StoreError) as e:
            self.social.finish("google", saved, {"state": saved["state"], "code": "c"}, CB)
        self.assertIn("signature", str(e.exception))
        self.social.http = FakeHTTP({"https://oauth2.googleapis.com/token": OSError("down")})
        with self.assertRaises(StoreError) as e:
            self.social.finish("google", saved, {"state": saved["state"], "code": "c"}, CB)
        self.assertIn("cannot be reached", str(e.exception))
        head = B64(json.dumps({"alg": "none", "kid": "k1"}).encode())                     # "alg": "none" is refused
        with self.assertRaises(sso.SignInError):
            sso.verify_jwt(head + "." + B64(b"{}") + ".", self.idp.jwks)

    def test_github_and_yandex_profiles(self):
        env = {"GITHUB_CLIENT_ID": "gh", "GITHUB_CLIENT_SECRET": "x", "YANDEX_CLIENT_ID": "ya", "YANDEX_CLIENT_SECRET": "y"}
        http = FakeHTTP({"https://api.github.com/user/emails": [{"email": "Dev@RealMail.local", "primary": True, "verified": True},
                                                                 {"email": "x@other.local", "primary": False, "verified": True}],
                         "https://api.github.com/user": {"id": 77, "login": "devname", "name": None}})
        who = sso.read_profile(sso.config(env, "github"), "tok", http)
        self.assertEqual(who, {"subject": "77", "email": "dev@realmail.local", "verified": True, "name": "devname"})
        http = FakeHTTP({"https://login.yandex.ru/info": {"id": "5", "default_email": "ivan@yandex.example", "real_name": "Ivan"}})
        self.assertEqual(sso.read_profile(sso.config(env, "yandex"), "tok", http)["email"], "ivan@yandex.example")
        self.assertEqual(http.calls[0].headers["Authorization"], "OAuth tok")

    def test_apple_client_secret_is_a_signed_es256_token(self):
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
        env = {"APPLE_CLIENT_ID": "com.calcwise.web", "APPLE_TEAM_ID": "TEAM123456", "APPLE_KEY_ID": "KEY1",
               "APPLE_PRIVATE_KEY": pem}
        tok = sso.apple_client_secret(env)
        claims = json.loads(sso.b64url_decode(tok.split(".")[1]))
        self.assertEqual((claims["iss"], claims["sub"]), ("TEAM123456", "com.calcwise.web"))
        pub = key.public_key().public_numbers()
        jwks = {"keys": [{"kty": "EC", "crv": "P-256", "kid": "KEY1", "x": B64(pub.x.to_bytes(32, "big")),
                          "y": B64(pub.y.to_bytes(32, "big"))}]}
        self.assertEqual(sso.verify_jwt(tok, jwks)["sub"], "com.calcwise.web")             # a real ES256 signature

    def test_unlink_keeps_a_way_in(self):
        who = self.run_flow(sub="g-only", email="only.google@realmail.local")
        uid = self.social.register("google", who)
        login = self.social.methods(uid)["logins"][0]
        with self.assertRaises(StoreError):
            self.social.unlink(uid, login["id"])                                          # it is the only way in
        self.social.first_password(uid, "Chosen123", "Chosen123")
        self.social.unlink(uid, login["id"])
        self.assertEqual(self.social.methods(uid)["logins"], [])
        other, _ = self.acc.register({"name": "Other", "email": "other.one@realmail.local", "password": "secret123",
                                      "password2": "secret123"})
        with self.assertRaises(StoreError):
            self.social.unlink(other, login["id"])                                        # not his to remove
        self.assertTrue(self.social.link(other, "google", who))
        with self.assertRaises(StoreError):
            self.social.link(uid, "google", who)                                          # one Google, one CalcWise

    def test_account_without_password_confirms_with_email(self):
        uid = self.social.register("google", self.run_flow(sub="g-del", email="del.me@realmail.local"))
        u = self.acc.user(uid)
        self.assertFalse(self.acc.confirms(u, "wrong@realmail.local"))
        self.assertTrue(self.acc.confirms(u, " Del.Me@realmail.local "))
        self.assertEqual(self.acc.export(uid)["sign_in_with"][0]["provider"], "google")
        self.acc.delete(uid, "del.me@realmail.local")
        self.assertIsNone(self.acc.user(uid))
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM user_logins").fetchone()[0], 0)

    def test_admin_password_and_reset_count_as_own_password(self):
        uid = self.social.register("google", self.run_flow(sub="g-adm", email="adm.set@realmail.local"))
        self.acc.admin_set_password("users", uid, "Given1234", "admin@calcwise.example")
        self.assertTrue(self.social.methods(uid)["password"])


# ====================================================================== 2. the pages
class TestSocialPages(SocialBase):
    def test_no_buttons_without_keys(self):
        self.social.env = {}
        self.assertNotIn("Continue with", self.c.get("/login").get_data(as_text=True))
        r = self.c.get("/auth/google")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/login", r.headers["Location"])
        self.assertEqual(self.c.get("/auth/nothing").status_code, 404)

    def test_buttons_on_login_and_register(self):
        for url in ("/login", "/register"):
            page = self.c.get(url).get_data(as_text=True)
            self.assertIn('href="/auth/google', page)
            self.assertIn("We never see its password", page)

    def test_new_person_makes_an_account(self):
        c = self.client()
        self.api("/api/saved", {"kind": "loan", "name": "Car", "inputs": {"amount": 5000, "rate": 10, "months": 24}}, c)
        r = self.browser_flow(c, sub="g-new", email="fresh.person@realmail.local")
        self.assertEqual(r.headers["Location"], "/auth/complete")
        page = c.get("/auth/complete").get_data(as_text=True)
        self.assertIn("fresh.person@realmail.local", page)
        self.assertIn('value="New Person"', page)
        r = self.post("/auth/complete", {"name": "Fresh Person", "lang": "en"}, c)             # the box is not ticked
        self.assertEqual(r.status_code, 400)
        with c.session_transaction() as s:
            s["csrf"] = "tok"
        r = self.post("/auth/complete", {"name": "Fresh Person", "lang": "en", "agree": "1"}, c)
        self.assertEqual(r.status_code, 302)
        with c.session_transaction() as s:
            uid = s["uid"]
            s["csrf"] = "tok"
        self.assertEqual(self.acc.user(uid)["name"], "Fresh Person")
        account = c.get("/account").get_data(as_text=True)
        self.assertIn("Sign-in methods", account)
        self.assertIn("No password", account)
        self.assertNotIn("Present password", account)                                     # nothing to change yet
        self.assertIn("Type your e-mail to confirm", account)

    def test_known_person_signs_in_and_two_step_is_still_asked(self):
        c = self.client()
        r = self.browser_flow(c, sub="g-k", email="known@realmail.local")
        self.post("/auth/complete", {"name": "Known", "lang": "en", "agree": "1"}, c)
        with c.session_transaction() as s:
            uid = s["uid"]
        self.acc.set_totp(uid, "JBSWY3DPEHPK3PXP", generators.totp(base64.b32decode("JBSWY3DPEHPK3PXP")))
        c2 = self.client()
        r = self.browser_flow(c2, sub="g-k", email="known@realmail.local")
        self.assertEqual(r.status_code, 200)
        self.assertIn("6-digit code", r.get_data(as_text=True))                           # not signed in yet
        with c2.session_transaction() as s:
            self.assertNotIn("uid", s)
            self.assertEqual(s["pending_login"]["uid"], uid)

    def test_switched_off_account_cannot_use_google(self):
        c = self.client()
        self.browser_flow(c, sub="g-off", email="off@realmail.local")
        self.post("/auth/complete", {"name": "Off", "lang": "en", "agree": "1"}, c)
        with c.session_transaction() as s:
            uid = s["uid"]
        self.acc.set_disabled(uid, True, "admin@calcwise.example")
        c2 = self.client()
        r = self.browser_flow(c2, sub="g-off", email="off@realmail.local")
        self.assertIn("/login", r.headers["Location"])
        with c2.session_transaction() as s:
            self.assertNotIn("uid", s)

    def test_link_from_the_account_page_and_remove(self):
        c = self.client()
        self.user(client=c)
        with c.session_transaction() as s:
            uid = s["uid"]
            s["csrf"] = "tok"
        r = self.browser_flow(c, "?link=1", sub="g-link", email="another@realmail.local")
        self.assertTrue(r.headers["Location"].endswith("/account#sign-in"))
        login = self.social.methods(uid)["logins"][0]
        self.assertEqual(login["provider"], "google")
        with c.session_transaction() as s:
            s["csrf"] = "tok"
        self.post("/account/sign-in", {"action": "unlink", "id": login["id"]}, c)
        self.assertEqual(self.social.methods(uid)["logins"], [])

    def test_forged_state_is_refused(self):
        c = self.client()
        c.get("/auth/google")
        r = c.get("/auth/google/callback?state=forged&code=c1")
        self.assertIn("/login", r.headers["Location"])
        with c.session_transaction() as s:
            self.assertNotIn("uid", s)
        self.assertEqual(self.store.audit_log(1)[0]["action"], "Sign-in failed")

    def test_apple_post_goes_on_as_get(self):
        r = self.c.post("/auth/apple/callback", data={"code": "c", "state": "s", "user": '{"name": {}}'})  # no CSRF token
        self.assertEqual(r.status_code, 303)
        self.assertTrue(r.headers["Location"].startswith("/auth/apple/callback?"))

    def test_closed_registration_stops_new_people(self):
        self.store.save_site({"registration_open": "0"}, "admin@calcwise.example")
        c = self.client()
        r = self.browser_flow(c, sub="g-closed", email="closed@realmail.local")
        self.assertIn("/login", r.headers["Location"])

    def test_admin_sees_the_providers(self):
        uid = self.social.register("google", self.run_flow(sub="g-a", email="seen@realmail.local"))
        page = self.staff().get(f"/admin/users/{uid}").get_data(as_text=True)
        self.assertIn("Signs in with", page)
        self.assertIn(">Google<", page)


# ====================================================================== 3. calculators without internet
NODE = shutil.which("node")


def run_js(cases):
    """Runs static/offline_calc.js in Node.js on [(kind, data)] and returns [result or {"error": ...}]."""
    script = ("const OC = require(process.argv[1]); const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
              "process.stdout.write(JSON.stringify(cases.map(([k, d]) => { try { return OC.calculate(k, d); }"
              " catch (e) { return {error: e.message, field: e.field}; } })));")
    out = subprocess.run([NODE, "-e", script, os.path.join(ROOT, "static", "offline_calc.js")], input=json.dumps(cases),
                         capture_output=True, text=True, timeout=120, check=True)
    return json.loads(out.stdout)


def same(a, b, path=""):
    """Equal, with numbers allowed to differ by 0.011 (the last cent after rounding)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b or (path, a, b)
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 0.011 or (path, a, b)
    if isinstance(a, dict) and isinstance(b, dict):
        if set(a) != set(b):
            return (path, sorted(set(a) ^ set(b)))
        for k in a:
            r = same(a[k], b[k], f"{path}.{k}")
            if r is not True:
                return r
        return True
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return (path, "length", len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            r = same(x, y, f"{path}[{i}]")
            if r is not True:
                return r
        return True
    return a == b or (path, a, b)


def cases(seed=14, n=40):
    rnd = random.Random(seed)
    out = []
    for _ in range(n):
        out += [
            ("investment", {"principal": rnd.choice([0, 1000, 25000.5, 1e6]), "monthly_deposit": rnd.choice([0, 50, 333.33]),
                            "rate": rnd.choice([0, 3.5, 8, 12.25]), "years": rnd.randint(1, 40),
                            "interest_type": rnd.choice(["simple", "compound"]),
                            "compounding": rnd.choice(list(calculators.COMPOUNDING)),
                            "inflation": rnd.choice([0, 2.5, 7]), "tax_rate": rnd.choice([0, 15, 30])}),
            ("bond", {"price": rnd.choice([150000, 2.5e6, 80e6]), "deposit": rnd.choice([0, 10000, 50000]),
                      "rate": rnd.choice([0, 6.9, 11.75, 16]), "term": rnd.randint(1, 30), "term_unit": "years",
                      "extra": rnd.choice([0, 0, 500]), "property_tax": rnd.choice([0, 1200]), "insurance": rnd.choice([0, 600]),
                      "income": rnd.choice([0, 5000, 90000]), "start": "2027-03"}),
            ("loan", {"amount": rnd.choice([1000, 45000, 2e6]), "rate": rnd.choice([0, 9.5, 18, 36]),
                      "months": rnd.randint(1, 120), "fee": rnd.choice([0, 1, 2.5])}),
            ("inflation", {"amount": rnd.choice([1, 100, 50000]), "rate": rnd.choice([-3, 0, 2.5, 18]), "years": rnd.randint(1, 50)}),
            ("retirement", {"age": 30, "retire_age": rnd.randint(55, 67), "life_expectancy": rnd.randint(80, 95),
                            "savings": rnd.choice([0, 20000]), "monthly": rnd.choice([0, 300, 1500]),
                            "return_before": rnd.choice([0, 6, 9]), "return_after": rnd.choice([0, 3, 5]),
                            "inflation": rnd.choice([0, 3]), "income_wanted": rnd.choice([0, 2000, 6000])}),
            ("rent-vs-buy", {"price": rnd.choice([200000, 45e6]), "deposit_pct": rnd.choice([0, 10, 20]), "rate": rnd.choice([0, 7, 14]),
                             "term": rnd.randint(5, 30), "rent": rnd.choice([800, 150000]), "rent_growth": rnd.choice([0, 3, 8]),
                             "price_growth": rnd.choice([-2, 0, 4]), "invest_return": rnd.choice([0, 6, 10]),
                             "owner_costs": rnd.choice([0, 1, 2]), "buy_costs": rnd.choice([0, 3]),
                             "sell_costs": rnd.choice([0, 6]), "horizon": rnd.randint(1, 30)}),
            ("budget", {"income": rnd.choice([1, 2500, 800000]), "needs": rnd.choice([0, 1200, 500000]),
                        "wants": rnd.choice([0, 700]), "savings": rnd.choice([0, 400, 300000])}),
            ("vat", {"amount": rnd.choice([0, 99.99, 118, 1e6]), "rate": rnd.choice([0, 7.5, 18, 20]),
                     "mode": rnd.choice(["add", "remove"]), "quantity": rnd.randint(1, 30)}),
            ("debt-payoff", {"debts": "Card, 300000, 24, 15000\nCar, 2000000, 14, 60000\nPhone, 150000, 30, 10000",
                             "extra": rnd.choice([0, 5000, 40000]), "method": rnd.choice(["avalanche", "snowball"]),
                             "start": "2027-01"}),
        ]
    return out


@unittest.skipUnless(NODE, "Node.js is needed to run the JavaScript")
class TestOfflineCalculators(unittest.TestCase):
    def test_same_answers_as_the_server(self):
        all_cases = cases()
        js = run_js(all_cases)
        checked = 0
        for (kind, data), got in zip(all_cases, js):
            try:
                want = calculators.calculate(kind, dict(data))
            except calculators.CalcError as e:
                self.assertEqual((got.get("field"), got.get("error")), (e.field, e.message), (kind, data))
                continue
            want.pop("spread", None)
            got.pop("spread", None)
            if kind == "savings-goal":
                continue
            ok = same(want, got)
            self.assertIs(ok, True, (kind, data, ok))
            checked += 1
        self.assertGreater(checked, 300)

    def test_savings_goal_and_dates_of_today(self):
        data = {"target": 10000, "current": 1500, "years": 3, "rate": 4}
        want, got = calculators.calculate("savings-goal", data), run_js([("savings-goal", data)])[0]
        self.assertIs(same(want, got), True)
        self.assertEqual(run_js([("savings-goal", {"target": 100, "current": 500, "years": 1})])[0]["summary"]["already_reached"], True)

    def test_same_errors_as_the_server(self):
        bad = [("loan", {"amount": "", "rate": 10, "months": 12}), ("loan", {"amount": "abc", "rate": 10, "months": 12}),
               ("loan", {"amount": 1000, "rate": 10, "months": 12.5}), ("bond", {"price": 100, "deposit": 100, "rate": 5, "term": 10}),
               ("investment", {"principal": 0, "monthly_deposit": 0, "rate": 5, "years": 3}),
               ("vat", {"amount": 10, "rate": 101}), ("debt-payoff", {"debts": "Card, x, 24, 15"}),
               ("debt-payoff", {"debts": "Card, 1000, 24, 1"}), ("inflation", {"amount": 5, "rate": 5, "years": 0})]
        for (kind, data), got in zip(bad, run_js(bad)):
            with self.assertRaises(calculators.CalcError) as e:
                calculators.calculate(kind, dict(data))
            self.assertEqual((got.get("field"), got.get("error")), (e.exception.field, e.exception.message), kind)

    def test_python_rounding_of_halves(self):
        script = ("const OC = require(process.argv[1]); process.stdout.write(JSON.stringify("
                  "[0.125, 0.375, 2.675, 1.005, -0.125, 1234.5678, 0.625].map(OC.r2)));")
        out = subprocess.run([NODE, "-e", script, os.path.join(ROOT, "static", "offline_calc.js")], capture_output=True,
                             text=True, check=True).stdout
        self.assertEqual(json.loads(out), [round(x, 2) for x in [0.125, 0.375, 2.675, 1.005, -0.125, 1234.5678, 0.625]])


class TestOfflinePages(Base):
    def test_calculator_page_loads_the_offline_maths(self):
        page = self.c.get("/calculator/loan").get_data(as_text=True)
        self.assertIn(f'src="/static/offline_calc.js?v={app_module.ASSET_VERSION}"', page)

    def test_service_worker_keeps_the_calculators(self):
        sw = self.c.get("/sw.js").get_data(as_text=True)
        self.assertIn("calcwise-" + app_module.VERSION, sw)
        self.assertIn("/static/offline_calc.js", sw)
        for kind in ("investment", "bond", "loan", "savings-goal", "retirement", "inflation", "debt-payoff",
                     "rent-vs-buy", "budget", "vat"):
            self.assertIn(f"'/calculator/{kind}'", sw)
            self.assertEqual(self.c.get(f"/calculator/{kind}").status_code, 200)

    def test_offline_page_says_what_works(self):
        page = self.c.get("/offline").get_data(as_text=True)
        self.assertIn("work without internet", page)


# ====================================================================== 4. version names
class TestVersionNames(Base):
    def test_version_1_4(self):
        self.assertRegex(app_module.VERSION, r"^1\.[4-9]$")             # the 1.x series (1.4, 1.5 ...)
        self.assertIn(f"· {app_module.VERSION} ·", self.c.get("/").get_data(as_text=True))
        self.assertEqual(self.c.get("/health").get_json()["version"], app_module.VERSION)

    def test_no_old_names_left_in_the_code(self):
        bad = re.compile(r"\b[Vv]ersion [2-4]\b(?![.\d])|\bCalcWise [2-4]\b(?![.\d])")
        found = []
        for folder, _dirs, files in os.walk(ROOT):
            if any(p in folder for p in (".git", "__pycache__", "console_version", "screenshots", "node_modules")):
                continue
            for name in files:
                if name.endswith((".py", ".html", ".js", ".css", ".md", ".toml", ".yml")) and name != "test_v1_4.py":
                    with open(os.path.join(folder, name), encoding="utf-8") as f:
                        for i, line in enumerate(f, 1):
                            if bad.search(line):
                                found.append(f"{name}:{i}: {line.strip()[:80]}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
