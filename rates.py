"""
rates.py - live exchange rates for every currency.

Sources (free, no API key):
  1. ExchangeRate-API "open access"   https://open.er-api.com/v6/latest/USD
     ~160 official currencies, updated once a day.          https://www.exchangerate-api.com
  2. currency-api by Fawaz Ahmed       https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json
     (mirror: https://latest.currency-api.pages.dev/...)   200+ currencies incl. crypto, daily, with history.

Both are used together: source 2 fills the currencies that source 1 does not have (e.g. Bitcoin),
source 1 wins where both have a rate. If one source is down, the other is enough.

Version 1.2 - an optional paid source: when the environment variable OXR_APP_ID holds a key of
  3. Open Exchange Rates  https://openexchangerates.org/api/latest.json   (updated every hour)
its rates win over the free ones, so the converter can show hourly rates. Without the key nothing changes.

Version 1.4 - two more free sources, no key needed:
  4. Coinbase exchange rates  https://api.coinbase.com/v2/exchange-rates?currency=USD   (near-live, every few minutes)
     Used on top of the daily sources when the administrator switches "live rates" on. A Coinbase rate that is more
     than 15 % away from the daily rate is ignored (protection against a wrong number).
  5. Frankfurter (European Central Bank)  https://api.frankfurter.dev/v1/latest?base=USD  (about 30 currencies, daily)
     Used only when sources 1 and 2 are both down, so the converter still works.

All rates are stored with USD as the base. Every result is cached in the database (SQLite or PostgreSQL):
  - the latest rates are downloaded again when they are older than TTL (1 hour by default),
  - if the internet is down, the last saved rates are used and marked "stale",
  - history (for the charts) is cached per day forever - old rates never change.
"""

import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from currencies import CURRENCY_LIST
from db import Database

KNOWN = {c["code"] for c in CURRENCY_LIST} | {"USD"}
TTL = int(os.environ.get("FX_TTL", 3600))          # seconds between downloads of the latest rates
TIMEOUT = 8

ER_API = "https://open.er-api.com/v6/latest/USD"
OXR = "https://openexchangerates.org/api/latest.json?app_id={key}"
COINBASE = "https://api.coinbase.com/v2/exchange-rates?currency=USD"
FRANKFURTER = "https://api.frankfurter.dev/v1/latest?base=USD"
MAX_GAP = 0.15                                      # a live rate more than 15 % from the daily rate is not trusted
FAWAZ = ["https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@{tag}/v1/currencies/usd.json",
         "https://{tag}.currency-api.pages.dev/v1/currencies/usd.json"]
SOURCES_INFO = [
    {"name": "ExchangeRate-API", "url": "https://www.exchangerate-api.com", "text": "Rates By Exchange Rate API"},
    {"name": "currency-api (Fawaz Ahmed)", "url": "https://github.com/fawazahmed0/exchange-api", "text": "currency-api"},
    {"name": "Open Exchange Rates", "url": "https://openexchangerates.org", "text": "Open Exchange Rates (hourly)"},
    {"name": "Coinbase (near-live)", "url": "https://docs.cdp.coinbase.com/coinbase-app/track-apis/exchange-rates", "text": "Coinbase exchange rates"},
    {"name": "Frankfurter (ECB)", "url": "https://frankfurter.dev", "text": "Frankfurter - European Central Bank rates"},
]


def source_names(data):
    """'ExchangeRate-API + currency-api (Fawaz Ahmed)' - the sources of saved rates, for people to read."""
    return " + ".join(s["name"] for s in (data or {}).get("sources", [])) or (data or {}).get("source", "")


class RatesUnavailable(Exception):
    """No rates could be downloaded and nothing is saved yet."""


def http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "CalcWise/4.0 (finance calculator)",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # nosec B310 - fixed https:// addresses only
        return json.loads(r.read().decode("utf-8"))


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


class RateService:
    def __init__(self, db, fetch=http_json, ttl=TTL, paid_key=None):
        self.db = db if isinstance(db, Database) else Database(db)
        self.fetch, self.ttl = fetch, ttl
        self.paid_key = paid_key if paid_key is not None else os.environ.get("OXR_APP_ID", "")
        self.on_new_rates = None                     # called with the new rates (rate alerts, version 1.2)
        self.live = False                            # version 1.4: near-live Coinbase rates on top of the daily ones
        self.lock = threading.Lock()
        with self.db.connect() as con:
            real = "DOUBLE PRECISION" if self.db.is_postgres else "REAL"     # version 1.5: REAL is only 4 bytes in PostgreSQL
            con.execute(f"CREATE TABLE IF NOT EXISTS fx_cache (key TEXT PRIMARY KEY, data TEXT NOT NULL, fetched_at {real} NOT NULL)")
            if self.db.is_postgres:
                con.execute("ALTER TABLE fx_cache ALTER COLUMN fetched_at TYPE DOUBLE PRECISION")

    def _load(self, key):
        with self.db.connect() as con:
            row = con.execute("SELECT data, fetched_at FROM fx_cache WHERE key = ?", (key,)).fetchone()
        return (json.loads(row["data"]), row["fetched_at"]) if row else (None, 0)

    def _store(self, key, data):
        with self.db.connect() as con:
            con.execute("INSERT INTO fx_cache (key, data, fetched_at) VALUES (?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET data = excluded.data, fetched_at = excluded.fetched_at",
                        (key, json.dumps(data), time.time()))

    # ---------------------------------------------------------------- downloading
    def _from_er_api(self):
        d = self.fetch(ER_API)
        if d.get("result") != "success" or not d.get("rates"):
            raise ValueError("ExchangeRate-API answered without rates")
        return ({k: float(v) for k, v in d["rates"].items()},
                d.get("time_last_update_unix"), d.get("time_next_update_unix"))

    def _from_fawaz(self, tag="latest"):
        last_error = None
        for pattern in FAWAZ:                       # jsDelivr first, then the Cloudflare mirror
            try:
                d = self.fetch(pattern.format(tag=tag))
                rates = {k.upper(): float(v) for k, v in d["usd"].items() if isinstance(v, (int, float)) and v > 0}
                when = datetime.strptime(d["date"], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
                return rates, when
            except Exception as e:                  # try the mirror
                last_error = e
        raise last_error or ValueError("no data")

    def _from_oxr(self):
        d = self.fetch(OXR.format(key=self.paid_key))
        if not d.get("rates"):
            raise ValueError(d.get("description") or "Open Exchange Rates answered without rates")
        return {k: float(v) for k, v in d["rates"].items()}, d.get("timestamp")

    def _from_coinbase(self):
        d = self.fetch(COINBASE)
        rates = {}
        for k, v in ((d.get("data") or {}).get("rates") or {}).items():
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if f > 0:
                rates[k.upper()] = f
        if not rates:
            raise ValueError("Coinbase answered without rates")
        return rates

    def _from_frankfurter(self):
        d = self.fetch(FRANKFURTER)
        if not d.get("rates"):
            raise ValueError("Frankfurter answered without rates")
        return {k: float(v) for k, v in d["rates"].items()}, d.get("date")

    def _download(self):
        rates, sources, updated, next_update, errors = {}, [], None, None, []
        try:
            fz, fz_time = self._from_fawaz()
            rates.update(fz)
            sources.append(SOURCES_INFO[1])
            updated = fz_time
        except Exception as e:
            errors.append(f"currency-api: {e}")
        try:
            er, er_time, er_next = self._from_er_api()
            rates.update(er)                        # official rates win
            sources.insert(0, SOURCES_INFO[0])
            updated, next_update = er_time, er_next
        except Exception as e:
            errors.append(f"ExchangeRate-API: {e}")
        if not rates:                               # version 1.4: both daily sources are down - try the ECB rates
            try:
                ff, ff_date = self._from_frankfurter()
                rates.update(ff)
                sources.append(SOURCES_INFO[4])
                updated = datetime.strptime(ff_date, "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp() if ff_date else time.time()
            except Exception as e:
                errors.append(f"Frankfurter: {e}")
        if self.live and rates:                     # version 1.4: near-live rates, checked against the daily ones
            try:
                cb = self._from_coinbase()
                used = 0
                for k, v in cb.items():
                    base = rates.get(k)
                    if k in KNOWN and base and abs(v / base - 1) <= MAX_GAP:
                        rates[k] = v
                        used += 1
                if used:
                    sources.insert(0, SOURCES_INFO[3])
                    updated, next_update = time.time(), time.time() + self.ttl
            except Exception as e:
                errors.append(f"Coinbase: {e}")
        if self.paid_key:
            try:
                ox, ox_time = self._from_oxr()
                rates.update(ox)                    # the paid hourly source wins over both
                sources.insert(0, SOURCES_INFO[2])
                updated, next_update = ox_time, (ox_time + 3600) if ox_time else None
            except Exception as e:
                errors.append(f"Open Exchange Rates: {e}")
        rates = {k: v for k, v in rates.items() if k in KNOWN and v > 0}
        if not rates:
            raise RatesUnavailable("; ".join(errors) or "no rates")
        rates["USD"] = 1.0
        return {"base": "USD", "rates": rates, "updated_at": iso(updated), "next_update": iso(next_update),
                "sources": sources, "warnings": errors}

    # ---------------------------------------------------------------- public
    def latest(self, force=False):
        cached, fetched_at = self._load("latest")
        fresh = cached and time.time() - fetched_at < self.ttl
        if fresh and not force:
            return {**cached, "fetched_at": iso(fetched_at), "stale": False}
        with self.lock:
            cached, fetched_at = self._load("latest")          # another request may have just refreshed
            if cached and not force and time.time() - fetched_at < self.ttl:
                return {**cached, "fetched_at": iso(fetched_at), "stale": False}
            try:
                data = self._download()
                self._store("latest", data)
                if self.on_new_rates:
                    try:
                        self.on_new_rates(data["rates"])
                    except Exception:               # an alert must never break the converter
                        pass
                return {**data, "fetched_at": iso(time.time()), "stale": False}
            except RatesUnavailable as e:
                if cached:                                     # offline: keep using the last good rates
                    return {**cached, "fetched_at": iso(fetched_at), "stale": True, "error": str(e)}
                raise

    def convert(self, amount, src, dst, rates=None):
        r = (rates or self.latest())["rates"]
        if src not in r or dst not in r:
            raise KeyError(src if src not in r else dst)
        return amount * r[dst] / r[src]

    def history(self, src, dst, days=30, today=None):
        """[(date, rate)] for 1 src in dst. Uses daily files of currency-api (cached forever)."""
        today = today or date.today()
        step = 1 if days <= 31 else 3 if days <= 93 else 7
        wanted = [today - timedelta(days=d) for d in range(days, -1, -step)]
        if wanted[-1] != today:
            wanted.append(today)
        cache = {}
        missing = []
        for d in wanted:
            data, _ = self._load(f"hist:{d.isoformat()}")
            if data:
                cache[d] = data
            else:
                missing.append(d)

        def get(d):
            try:
                rates, _ = self._from_fawaz(d.isoformat())
                return d, rates
            except Exception:
                return d, None

        if missing:
            with ThreadPoolExecutor(max_workers=8) as pool:
                for d, rates in pool.map(get, missing):
                    if rates:
                        cache[d] = rates
                        if d < today:                            # today's file may still change
                            self._store(f"hist:{d.isoformat()}", rates)
        points = []
        for d in sorted(cache):
            r = cache[d]
            if src in r and dst in r:
                points.append((d.isoformat(), r[dst] / r[src]))
        return points
