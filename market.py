"""
market.py - MarketPulse, the money news and markets dashboard of version 1.6.

Prices (end of day)
    crypto   Coinbase Exchange public candles, e.g. BTC-USD (no key)
    stocks   Alpha Vantage TIME_SERIES_DAILY with ALPHAVANTAGE_KEY (free key: 25 requests a day, so every
             series is kept in the database and asked again at most every 12 hours)
    csv      a price file the administrator uploads (date, close) - for any market without a free source
News
    RSS / Atom feeds of official sources (by default the Federal Reserve and the European Central Bank),
    read with defusedxml. Each headline gets a "mood" from a word list (see SENTIMENT below).

Learning models
    Four very simple ways to guess tomorrow's price, tested on the last 60 days: the price stays the same
    (naive), the 5-day average, a straight line through the last 20 days, and the average daily change.
    The page shows how wrong each one was. Usually the naive guess wins - which is the lesson: prices are
    very hard to predict, so these numbers are for learning, never advice.
"""

import json
import math
import os
import re
import time
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

from defusedxml import ElementTree as ET

from store import now

USER_AGENT = "CalcWise/1.6 (+https://calcwise.fly.dev)"
TTL = {"crypto": 3600, "stock": 12 * 3600, "csv": 10 ** 9}
CRYPTO_RE = re.compile(r"^[A-Z0-9]{2,10}-(USD|EUR|GBP|USDT|USDC|BTC)$")
STOCK_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,11}$")
DEFAULT_FEEDS = [
    "Federal Reserve | https://www.federalreserve.gov/feeds/press_all.xml",
    "European Central Bank | https://www.ecb.europa.eu/rss/press.xml",
]


class MarketError(ValueError):
    pass


def http_get(url, timeout=12):
    if os.environ.get("CALCWISE_OFFLINE") == "1":        # the tests never reach the internet
        raise OSError("offline")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # nosec B310 - fixed https addresses of the providers
        return r.read(3_000_000)


def kind_of(symbol):
    symbol = (symbol or "").strip().upper()
    if symbol.startswith("CSV:"):
        return "csv", symbol
    if CRYPTO_RE.match(symbol):
        return "crypto", symbol
    if STOCK_RE.match(symbol):
        return "stock", symbol
    raise MarketError("Write a symbol like AAPL (a share) or BTC-USD (a crypto pair).")


# ------------------------------------------------------------------ providers

def fetch_crypto(symbol, get=http_get, days=400):
    """Daily closes from Coinbase. One answer holds at most 300 candles, so a longer period is asked in parts
    (400 days, so that "1 year" and the 52-week range can be shown)."""
    end = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    found = {}
    part_end = end
    while (end - part_end).days < days:
        part_start = max(part_end - timedelta(days=300), end - timedelta(days=days))
        q = urllib.parse.urlencode({"granularity": 86400, "start": part_start.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                    "end": part_end.strftime("%Y-%m-%dT%H:%M:%SZ")})
        data = json.loads(get(f"https://api.exchange.coinbase.com/products/{symbol}/candles?{q}"))
        if not isinstance(data, list):
            raise MarketError((data or {}).get("message") or "Coinbase did not answer with prices.")
        for c in data:                            # [time, low, high, open, close, volume]
            day = datetime.fromtimestamp(int(c[0]), timezone.utc).date().isoformat()
            found[day] = (day, float(c[4]), float(c[5]))
        if not data or part_start <= end - timedelta(days=days):
            break
        part_end = part_start
    return sorted(found.values()), {"name": symbol.replace("-", " / "), "currency": symbol.split("-")[1],
                                    "source": "Coinbase Exchange"}


def fetch_stock(symbol, key, get=http_get):
    if not key:
        raise MarketError("Share prices need a free Alpha Vantage key (ALPHAVANTAGE_KEY).")
    q = urllib.parse.urlencode({"function": "TIME_SERIES_DAILY", "symbol": symbol, "outputsize": "compact", "apikey": key})
    data = json.loads(get(f"https://www.alphavantage.co/query?{q}"))
    series = data.get("Time Series (Daily)")
    if not series:
        msg = data.get("Note") or data.get("Information") or data.get("Error Message") or "No prices for this symbol."
        raise MarketError(msg[:200])
    rows = sorted((d, float(v["4. close"]), float(v.get("5. volume", 0))) for d, v in series.items())
    return rows, {"name": symbol, "currency": "", "source": "Alpha Vantage"}


def parse_price_csv(text):
    """'date,close' lines (a header and more columns are fine: the column called close/Close/price is used)."""
    lines = [ln for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]
    if not lines:
        raise MarketError("The file is empty.")
    head = [h.strip().lower() for h in re.split(r"[,;\t]", lines[0])]
    has_head = not re.match(r"\d{4}-\d\d-\d\d", head[0])
    col = next((i for i, h in enumerate(head) if h in ("close", "adj close", "price", "закрытие")), 1) if has_head else 1
    rows = []
    for i, ln in enumerate(lines[1:] if has_head else lines, 2 if has_head else 1):
        parts = [p.strip() for p in re.split(r"[,;\t]", ln)]
        try:
            d = date.fromisoformat(parts[0]).isoformat()
            v = float(parts[col])
        except (ValueError, IndexError):
            raise MarketError(f"Line {i}: write 'year-month-day, price'.")
        if v <= 0:
            raise MarketError(f"Line {i}: the price must be above 0.")
        rows.append((d, v, 0.0))
    if len(rows) < 2:
        raise MarketError("At least 2 days of prices are needed.")
    if len(rows) > 5000:
        raise MarketError("At most 5,000 days.")
    return sorted(set(rows))


# ------------------------------------------------------------------ statistics

def sma(values, n):
    out, total = [], 0.0
    for i, v in enumerate(values):
        total += v
        if i >= n:
            total -= values[i - n]
        out.append(total / n if i >= n - 1 else None)
    return out


def stats(rows):
    """Changes, range, volatility and fall from the top. Periods are calendar days, because crypto trades every day
    and shares only on weekdays: "1 week" is the last close 7 days before, not 5 rows before."""
    closes = [r[1] for r in rows]
    days = [date.fromisoformat(r[0][:10]) for r in rows]
    last = closes[-1]

    def back(n):                                   # the last close on or before n days ago
        limit = days[-1] - timedelta(days=n)
        k = next((i for i in range(len(days) - 1, -1, -1) if days[i] <= limit), None)
        return k

    def change(n):
        k = back(n)
        if k is None or closes[k] <= 0:
            return None
        return round((last / closes[k] - 1) * 100, 2)

    rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    vol = None
    span = (days[-1] - days[0]).days
    if len(rets) > 5 and span > 0:
        per_year = (len(closes) - 1) / span * 365          # about 365 for crypto, about 252 for shares
        m = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1)) * math.sqrt(per_year) * 100
    peak, dd = closes[0], 0.0
    for v in closes:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    start = back(365)
    year = closes[start:] if start is not None else closes
    s20, s50 = sma(closes, 20)[-1], sma(closes, 50)[-1]
    trend = None
    if s20 and s50:
        trend = "up" if s20 > s50 else "down"
    return {"last": last, "day": rows[-1][0], "change_1d": change(1), "change_1w": change(7), "change_1m": change(30),
            "change_1y": change(365), "high": max(year), "low": min(year), "volatility": round(vol, 1) if vol else None,
            "drawdown": round(dd * 100, 1), "sma20": s20, "sma50": s50, "trend": trend, "days": len(closes)}


def models(rows, test_days=60):
    """Walk forward: for each of the last `test_days` days, guess it from the days before only."""
    closes = [r[1] for r in rows]
    if len(closes) < 30:                         # too few days to test anything fairly
        return {"tested_days": 0, "models": []}
    if len(closes) < test_days + 25:
        test_days = max(len(closes) - 25, 0)
    guessers = {
        "naive": ("Tomorrow = today", lambda h: h[-1]),
        "sma5": ("5-day average", lambda h: sum(h[-5:]) / 5),
        "line20": ("Straight line through 20 days", _line_next),
        "drift": ("Today + average daily change", lambda h: h[-1] + (h[-1] - h[-21]) / 20),
    }
    out = []
    for code, (name, f) in guessers.items():
        errs, right = [], 0
        for i in range(len(closes) - test_days, len(closes)):
            hist = closes[:i]
            guess = f(hist)
            errs.append(abs(guess - closes[i]))
            if (guess - hist[-1]) * (closes[i] - hist[-1]) > 0:
                right += 1
        mae = sum(errs) / len(errs) if errs else None
        out.append({"code": code, "name": name, "mae": mae, "mae_pct": mae / closes[-1] * 100 if mae else None,
                    "direction": round(right / test_days * 100) if test_days and code != "naive" else None,
                    "next": f(closes)})
    if out and all(m["mae"] is not None for m in out):
        best = min(out, key=lambda m: m["mae"])
        for m in out:
            m["best"] = m is best
    return {"tested_days": test_days, "models": out}


def _line_next(h):
    y = h[-20:]
    n = len(y)
    xm, ym = (n - 1) / 2, sum(y) / n
    num = sum((i - xm) * (v - ym) for i, v in enumerate(y))
    den = sum((i - xm) ** 2 for i in range(n))
    slope = num / den if den else 0
    return ym + slope * (n - xm)


# ------------------------------------------------------------------ chart (SVG made on the server)

def chart_svg(rows, width=760, height=280, show=180):
    rows = rows[-show:]
    closes = [r[1] for r in rows]
    s20, s50 = sma(closes, 20), sma(closes, 50)
    lo, hi = min(closes), max(closes)
    pad = (hi - lo) * 0.08 or hi * 0.02 or 1
    lo, hi = lo - pad, hi + pad
    left, right, top, bottom = 56, 10, 12, 26
    w, h = width - left - right, height - top - bottom

    def xy(i, v):
        return left + w * i / max(len(rows) - 1, 1), top + h * (1 - (v - lo) / (hi - lo))

    def path(vals):
        pts = [xy(i, v) for i, v in enumerate(vals) if v is not None]
        return " ".join(("M" if k == 0 else "L") + f"{x:.1f},{y:.1f}" for k, (x, y) in enumerate(pts))

    grid = []
    for k in range(5):
        v = lo + (hi - lo) * k / 4
        _, y = xy(0, v)
        grid.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}" class="g"/>'
                    f'<text x="{left - 6}" y="{y + 4:.1f}" text-anchor="end">{fmt_price(v)}</text>')
    for k in range(0, len(rows), max(len(rows) // 5, 1)):
        x, _ = xy(k, lo)
        grid.append(f'<text x="{x:.1f}" y="{height - 6}" text-anchor="middle">{rows[k][0][5:]}</text>')
    up = closes[-1] >= closes[0]
    return (f'<svg viewBox="0 0 {width} {height}" class="mp-chart" role="img" aria-label="Price chart, '
            f'{len(rows)} days, from {fmt_price(closes[0])} to {fmt_price(closes[-1])}">'
            + "".join(grid)
            + f'<path d="{path(closes)}" class="p {"up" if up else "down"}"/>'
            + (f'<path d="{path(s20)}" class="s20"/>' if any(s20) else "")
            + (f'<path d="{path(s50)}" class="s50"/>' if any(s50) else "") + "</svg>")


def sparkline(rows, width=120, height=32):
    closes = [r[1] for r in rows[-60:]]
    if len(closes) < 2:
        return ""
    lo, hi = min(closes), max(closes)
    span = hi - lo or 1
    pts = " ".join(f"{width * i / (len(closes) - 1):.1f},{height - 2 - (height - 4) * (v - lo) / span:.1f}"
                   for i, v in enumerate(closes))
    cls = "up" if closes[-1] >= closes[0] else "down"
    return f'<svg viewBox="0 0 {width} {height}" class="spark {cls}" aria-hidden="true"><polyline points="{pts}"/></svg>'


def fmt_price(v):
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:,.2f}"
    return f"{v:.4g}"


# ------------------------------------------------------------------ news mood

POSITIVE = set("""gain gains rise rises rising rose growth grow grows growing strong stronger strength improve improves
improved improvement recovery recover recovers recovered expand expands expansion boost boosts boosted surge surges
record high higher profit profits profitable beat beats exceeded upgrade upgraded optimism optimistic confident
confidence stable stability resilient resilience support supports supported easing ease eases
progress positive opportunity opportunities success successful agreement approve approves approved launch launches
innovation innovative benefit benefits robust healthy solid steady rally rallies upbeat favourable favorable""".split())
NEGATIVE = set("""fall falls falling fell drop drops dropped decline declines declining loss losses lose losing weak
weaker weakness slow slows slowing slowdown recession crisis risk risks risky concern concerns worried worry fear fears
uncertainty uncertain volatile volatility default defaults bankruptcy fraud penalty penalties fine fined fines enforcement
violation violations sanction sanctions warning warns warned downgrade downgraded deficit debt shortfall stress
pressure pressures inflationary tighten tightening hike hikes layoffs unemployment shock shocks turmoil plunge plunges
slump slumps negative failure fails failed collapse vulnerable vulnerabilities cyberattack breach""".split())
NEGATORS = {"not", "no", "never", "without", "fails", "failed", "unlikely", "neither", "nor"}


def mood(text):
    """Score from -1 (worried) to +1 (hopeful) and the words that made it. A negation before a word flips it."""
    words = re.findall(r"[a-z']+", (text or "").lower())
    pos, neg, hits = 0, 0, []
    for i, w in enumerate(words):
        sign = 1 if w in POSITIVE else -1 if w in NEGATIVE else 0
        if not sign:
            continue
        if any(x in NEGATORS for x in words[max(0, i - 3):i]):
            sign = -sign
        if sign > 0:
            pos += 1
        else:
            neg += 1
        hits.append(("+" if sign > 0 else "−") + w)
    total = pos + neg
    score = (pos - neg) / (total + 1) if total else 0.0
    label = "hopeful" if score >= 0.25 else "worried" if score <= -0.25 else "neutral"
    return {"score": round(score, 2), "label": label, "words": list(dict.fromkeys(hits))[:8]}


def parse_feed(xml_bytes, source):
    """RSS 2.0 or Atom -> [{'title', 'link', 'published', 'summary'}] (at most 40)."""
    try:
        root = ET.fromstring(xml_bytes)
    except Exception as e:                       # defusedxml refuses entity bombs; anything broken is just skipped
        raise MarketError(f"{source}: the feed could not be read ({type(e).__name__}).")
    items = []
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for it in root.iter("item"):
        items.append({"title": (it.findtext("title") or "").strip(), "link": (it.findtext("link") or "").strip(),
                      "published": _date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date")),
                      "summary": _strip(it.findtext("description") or "")})
    for it in root.iter("{http://www.w3.org/2005/Atom}entry"):
        link = it.find("a:link", ns)
        items.append({"title": (it.findtext("a:title", "", ns) or "").strip(),
                      "link": (link.get("href") if link is not None else "").strip(),
                      "published": _date(it.findtext("a:updated", "", ns) or it.findtext("a:published", "", ns)),
                      "summary": _strip(it.findtext("a:summary", "", ns) or "")})
    good = [i for i in items if i["title"] and i["link"].startswith(("https://", "http://"))]
    return good[:40]


def _strip(text):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()[:400]


def _date(text):
    text = (text or "").strip()
    for f in ("%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%SZ",
              "%Y-%m-%d"):
        try:
            d = datetime.strptime(text.replace("GMT", "+0000") if "%z" in f else text, f)
            return d.strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return text[:16]


def feed_list(text):
    out = []
    for ln in (text or "").splitlines():
        if "|" in ln:
            name, url = (p.strip() for p in ln.split("|", 1))
            if url.startswith("https://") and name:
                out.append((name[:60], url[:300]))
    return out[:12]


# ------------------------------------------------------------------ the store side

class Markets:
    def __init__(self, store, get=http_get, env=None):
        self.s, self.get, self.env = store, get, env if env is not None else {}

    def series(self, symbol, refresh=True):
        """(rows, meta). Uses the copy in the database while it is fresh; on an error the old copy is shown."""
        kind, symbol = kind_of(symbol)
        with self.s.connect() as c:
            meta = c.execute("SELECT * FROM market_series WHERE symbol = ?", (symbol,)).fetchone()
        meta = dict(meta) if meta else None
        fresh = meta and (time.time() - meta["fetched_ts"] < TTL[kind])
        if refresh and kind != "csv" and not fresh:
            try:
                if kind == "crypto":
                    rows, info = fetch_crypto(symbol, self.get)
                else:
                    rows, info = fetch_stock(symbol, self.env.get("ALPHAVANTAGE_KEY", ""), self.get)
                self.save(symbol, kind, rows, info)
            except (MarketError, OSError, ValueError, KeyError, TypeError) as e:
                with self.s.connect() as c:
                    if meta:
                        c.execute("UPDATE market_series SET error = ? WHERE symbol = ?", (str(e)[:200], symbol))
                    else:
                        c.execute("INSERT INTO market_series (symbol, kind, name, currency, source, fetched_ts, error) "
                                  "VALUES (?, ?, ?, '', '', 0, ?)", (symbol, kind, symbol, str(e)[:200]))
        with self.s.connect() as c:
            meta = c.execute("SELECT * FROM market_series WHERE symbol = ?", (symbol,)).fetchone()
            rows = c.execute("SELECT day, close, volume FROM market_prices WHERE symbol = ? ORDER BY day",
                             (symbol,)).fetchall()
        return [(r["day"], r["close"], r["volume"]) for r in rows], (dict(meta) if meta else None)

    def save(self, symbol, kind, rows, info):
        with self.s.connect() as c:
            c.execute("DELETE FROM market_prices WHERE symbol = ?", (symbol,))
            for d, v, vol in rows[-1000:]:
                c.execute("INSERT INTO market_prices (symbol, day, close, volume) VALUES (?, ?, ?, ?)", (symbol, d, v, vol))
            c.execute("DELETE FROM market_series WHERE symbol = ?", (symbol,))
            c.execute("INSERT INTO market_series (symbol, kind, name, currency, source, fetched_ts, error) "
                      "VALUES (?, ?, ?, ?, ?, ?, '')", (symbol, kind, info.get("name") or symbol, info.get("currency", ""),
                                                        info.get("source", ""), time.time()))

    def upload_csv(self, name, text):
        name = re.sub(r"[^A-Z0-9.\-]", "", (name or "").upper())[:16]
        if not name:
            raise MarketError("Give the series a short name, e.g. RSE-BK.")
        rows = parse_price_csv(text)
        self.save("CSV:" + name, "csv", rows, {"name": name, "source": "File uploaded by the administrator"})
        return "CSV:" + name

    # watch lists (same owner as saved calculations)
    def watch(self, owner):
        with self.s.connect() as c:
            return [r["symbol"] for r in c.execute("SELECT symbol FROM market_watch WHERE owner = ? ORDER BY id", (owner,))]

    def add_watch(self, owner, symbol):
        _, symbol = kind_of(symbol)
        with self.s.connect() as c:
            if c.execute("SELECT COUNT(*) FROM market_watch WHERE owner = ?", (owner,)).fetchone()[0] >= 20:
                raise MarketError("A watch list holds 20 symbols.")
            if not c.execute("SELECT 1 FROM market_watch WHERE owner = ? AND symbol = ?", (owner, symbol)).fetchone():
                c.execute("INSERT INTO market_watch (owner, symbol, added_at) VALUES (?, ?, ?)", (owner, symbol, now()))
        return symbol

    def remove_watch(self, owner, symbol):
        with self.s.connect() as c:
            c.execute("DELETE FROM market_watch WHERE owner = ? AND symbol = ?", (owner, (symbol or "").upper()))

    # news
    def refresh_news(self, feeds, max_age=1800):
        with self.s.connect() as c:
            last = c.execute("SELECT MAX(fetched_ts) FROM market_news").fetchone()[0] or 0
        if time.time() - last < max_age:
            return 0
        added, errors = 0, []
        for name, url in feeds:
            try:
                items = parse_feed(self.get(url), name)
            except (MarketError, OSError, ValueError) as e:
                errors.append(str(e)[:120])
                continue
            with self.s.connect() as c:
                for it in items:
                    if c.execute("SELECT 1 FROM market_news WHERE link = ?", (it["link"],)).fetchone():
                        continue
                    m = mood(it["title"] + " " + it["summary"])
                    c.execute("INSERT INTO market_news (source, title, link, published, summary, score, label, words, fetched_ts) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (name, it["title"][:300], it["link"][:500], it["published"], it["summary"], m["score"],
                               m["label"], " ".join(m["words"]), time.time()))
                    added += 1
        with self.s.connect() as c:                      # remember the try even when nothing new came
            c.execute("INSERT INTO market_news (source, title, link, published, summary, score, label, words, fetched_ts) "
                      "VALUES ('', '', ?, '', ?, 0, 'marker', '', ?)", (f"marker:{time.time()}", "; ".join(errors), time.time()))
            c.execute("DELETE FROM market_news WHERE label = 'marker' AND fetched_ts < ?", (time.time() - 1,))
        return added

    def news(self, limit=30, label=None):
        with self.s.connect() as c:
            rows = c.execute("SELECT * FROM market_news WHERE label <> 'marker' AND (? = '' OR label = ?) "
                             "ORDER BY published DESC, id DESC LIMIT ?", (label or "", label or "", limit)).fetchall()
        return [dict(r) for r in rows]

    def news_mood(self):
        with self.s.connect() as c:
            rows = c.execute("SELECT label, COUNT(*) AS n, AVG(score) AS avg FROM market_news WHERE label <> 'marker' "
                             "GROUP BY label").fetchall()
        counts = {r["label"]: r["n"] for r in rows}
        total = sum(counts.values())
        avg = (sum(r["avg"] * r["n"] for r in rows) / total) if total else 0
        return {"total": total, "counts": counts, "avg": round(avg, 2)}

    def news_errors(self):
        with self.s.connect() as c:
            r = c.execute("SELECT summary FROM market_news WHERE label = 'marker' ORDER BY id DESC LIMIT 1").fetchone()
        return r["summary"] if r else ""
