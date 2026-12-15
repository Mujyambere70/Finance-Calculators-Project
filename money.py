"""
money.py - the expense tracker and the receipt reader of version 1.6.

Expense tracker
    Every spending is one row (day, amount, category, note). A month is compared with the 50/30/20 rule of the
    budget calculator: needs at most 50 % of the take-home pay, wants at most 30 %, savings at least 20 %.
    Rows belong to the same "owner" as saved calculations: the browser cookie, or the account after sign-in.

Receipt reader
    ScanIt reads a photo of a receipt in the browser (OCR with Tesseract.js), and sends only the text here.
    parse_receipt() finds the shop, the date, the total and the currency in that text. People always check the
    numbers before they are saved, because OCR makes mistakes (5 and S, 0 and O, a missing comma).
"""

import csv
import io
import re
from datetime import date, datetime

from store import now

CATEGORIES = [
    # (code, name, kind, icon)
    ("housing", "Rent and housing", "needs", "🏠"),
    ("groceries", "Groceries", "needs", "🛒"),
    ("transport", "Transport and fuel", "needs", "🚌"),
    ("utilities", "Bills, phone and internet", "needs", "💡"),
    ("health", "Health and pharmacy", "needs", "💊"),
    ("education", "Education", "needs", "🎓"),
    ("debt", "Loan and card payments", "needs", "💳"),
    ("eating_out", "Cafés and restaurants", "wants", "🍽️"),
    ("shopping", "Shopping and clothes", "wants", "🛍️"),
    ("fun", "Fun, sport and travel", "wants", "🎟️"),
    ("gifts", "Gifts and donations", "wants", "🎁"),
    ("other", "Other", "wants", "📦"),
    ("savings", "Saved or invested", "savings", "🏦"),
]
CATEGORY = {c[0]: {"code": c[0], "name": c[1], "kind": c[2], "icon": c[3]} for c in CATEGORIES}
KIND_LIMITS = {"needs": 50, "wants": 30, "savings": 20}
MAX_AMOUNT = 10 ** 12

# words that point to a category (receipt text and notes), English, Russian, French and some shop names
CATEGORY_WORDS = {
    "groceries": ["supermarket", "grocery", "market", "simba", "carrefour", "magnit", "магнит", "пятерочка", "пятёрочка",
                  "перекресток", "перекрёсток", "ашан", "auchan", "spar", "lidl", "naivas", "quickmart", "shoprite",
                  "продукты", "hypermarché", "supermarché", "épicerie", "big bazaar", "dmart", "reliance fresh"],
    "eating_out": ["cafe", "café", "restaurant", "pizza", "burger", "coffee", "kfc", "mcdonald", "кафе", "ресторан",
                   "кофейня", "столовая", "bistro", "brasserie", "boulangerie", "bar ", "grill"],
    "transport": ["taxi", "uber", "bolt", "yandex go", "fuel", "petrol", "diesel", "azs", "азс", "бензин", "лукойл",
                  "роснефть", "shell", "total energies", "station", "bus", "метро", "transport", "gare", "sncf"],
    "health": ["pharmacy", "pharmacie", "chemist", "аптека", "clinic", "hospital", "клиника", "medical", "doctor"],
    "utilities": ["electricity", "water bill", "internet", "mobile", "airtime", "mtn", "airtel", "safaricom", "мтс",
                  "билайн", "мегафон", "ростелеком", "edf", "orange"],
    "shopping": ["clothes", "fashion", "shoes", "zara", "h&m", "одежда", "обувь", "electronics", "м.видео", "dns",
                 "wildberries", "ozon", "amazon", "jumia"],
    "education": ["book", "книги", "школа", "university", "университет", "tuition", "course", "librairie"],
    "fun": ["cinema", "кино", "theatre", "театр", "museum", "gym", "фитнес", "ticket", "hotel", "отель"],
}

TOTAL_WORDS = [
    r"grand\s*total", r"total\s*(?:due|amount|to\s*pay|payable)?", r"amount\s*(?:due|paid|payable)", r"balance\s*due",
    r"net\s*(?:a|à)\s*payer", r"total\s*ttc", r"montant\s*(?:total|ttc)?", r"à\s*payer",
    r"итог[оa]?\s*(?:к\s*оплате)?", r"к\s*оплате", r"всего", r"сумма\s*(?:к\s*оплате|покупки)?",
]
NOT_TOTAL = re.compile(r"sub\s*-?\s*total|подытог|vat|tax|tva|ндс|change|сдача|cash|наличн|tender|discount|скидк|"
                       r"rendu|monnaie|points|bonus|бонус|saved|économ", re.I)
TOTAL_RE = re.compile(r"(?:" + "|".join(TOTAL_WORDS) + r")", re.I)
AMOUNT_RE = re.compile(r"(?<![\d.,])(\d{1,3}(?:[,.]\d{2,3}|[  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?)(?![\d])")
CURRENCY_HINTS = [
    ("RUB", r"₽|руб|rub\b|р\.(?=\s|$)"), ("INR", r"₹|\brs\.?\s|inr\b|rupee"), ("EUR", r"€|eur\b"), ("GBP", r"£|gbp\b"),
    ("RWF", r"rwf|frw|\brf\b"), ("KES", r"kes|ksh"), ("UGX", r"ugx|ush"), ("NGN", r"₦|ngn|naira"), ("TZS", r"tzs|tsh"),
    ("USD", r"\$|usd\b"),
]
DATE_PATTERNS = [
    (re.compile(r"\b(20\d\d)[-./](\d{1,2})[-./](\d{1,2})\b"), "ymd"),
    (re.compile(r"\b(\d{1,2})[-./](\d{1,2})[-./](20\d\d)\b"), "dmy"),
    (re.compile(r"\b(\d{1,2})[-./](\d{1,2})[-./](\d\d)\b"), "dmy2"),
]


class MoneyError(ValueError):
    pass


# ------------------------------------------------------------------ reading a receipt

def to_number(text):
    """'1,234.56' / '1 234,56' / '1.234,56' / '5,000' -> float. The last separator with 1-2 digits after it is the
    decimal point; the others are thousand separators."""
    t = text.replace(" ", " ").strip()
    m = re.search(r"[.,](\d{1,2})$", t)
    if m and not re.search(r"[.,]\d{3}$", t):
        whole, dec = t[:m.start()], m.group(1)
    else:
        whole, dec = t, ""
    whole = re.sub(r"[ ,.]", "", whole)
    if not whole.isdigit():
        return None
    return float(whole + ("." + dec if dec else ""))


def amounts_in(line):
    out = []
    for m in AMOUNT_RE.finditer(line):
        v = to_number(m.group(1))
        if v is not None:
            out.append(v)
    return out


def find_date(text, today=None):
    today = today or date.today()
    for rx, kind in DATE_PATTERNS:
        for m in rx.finditer(text):
            a, b, c = (int(x) for x in m.groups())
            try:
                if kind == "ymd":
                    d = date(a, b, c)
                elif kind == "dmy":
                    d = date(c, b, a)
                else:
                    d = date(2000 + c, b, a)
            except ValueError:
                continue
            if date(2000, 1, 1) <= d <= today:
                return d.isoformat()
    return ""


def guess_category(text):
    low = " " + (text or "").lower() + " "
    best, hits = "other", 0
    for code, words in CATEGORY_WORDS.items():
        n = sum(1 for w in words if w in low)
        if n > hits:
            best, hits = code, n
    return best


def parse_receipt(text, today=None):
    """{'merchant', 'date', 'total', 'currency', 'category', 'candidates', 'lines'} from OCR text."""
    text = (text or "")[:20000]
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    merchant = ""
    for ln in lines[:6]:                      # the shop name is near the top and has letters, few digits
        letters = sum(ch.isalpha() for ch in ln)
        digits = sum(ch.isdigit() for ch in ln)
        if letters >= 3 and digits <= letters / 3 and not TOTAL_RE.search(ln):
            merchant = re.sub(r"\s{2,}", " ", ln)[:80]
            break
    total, candidates = None, []
    for i, ln in enumerate(lines):
        if TOTAL_RE.search(ln) and not NOT_TOTAL.search(ln):
            nums = amounts_in(ln) or (amounts_in(lines[i + 1]) if i + 1 < len(lines) else [])
            if nums:
                candidates.append(nums[-1])
    if candidates:
        total = max(candidates)                 # "TOTAL" can appear twice; the grand total is the bigger one
    else:                                       # no keyword read: the biggest amount with decimals on the receipt
        money = [v for ln in lines for v in amounts_in(ln) if not find_date(ln) and v < MAX_AMOUNT]
        with_cents = [v for v in money if v != int(v)]
        pool = with_cents or money
        total = max(pool) if pool else None
    currency = ""
    low = text.lower()
    for code, pattern in CURRENCY_HINTS:
        if re.search(pattern, low):
            currency = code
            break
    return {"merchant": merchant, "date": find_date(text, today), "total": total, "currency": currency,
            "category": guess_category(text), "candidates": candidates[:5], "lines": len(lines)}


# ------------------------------------------------------------------ the expense book

def check_entry(form):
    try:
        amount = float(str(form.get("amount", "")).replace(",", ".").replace(" ", ""))
    except ValueError:
        raise MoneyError("The amount must be a number.")
    if not 0 < amount < MAX_AMOUNT:
        raise MoneyError("The amount must be above 0.")
    try:
        day = date.fromisoformat((form.get("day") or "").strip() or date.today().isoformat())
    except ValueError:
        raise MoneyError("The date must be year-month-day.")
    if day > date.today() or day.year < 2000:
        raise MoneyError("The date cannot be in the future.")
    cat = form.get("category") if form.get("category") in CATEGORY else "other"
    currency = (form.get("currency") or "USD").strip().upper()[:3]
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise MoneyError("Choose a currency.")
    return {"day": day.isoformat(), "amount": round(amount, 2), "category": cat, "currency": currency,
            "note": (form.get("note") or "").strip()[:200], "source": "receipt" if form.get("source") == "receipt" else "manual"}


class MoneyBook:
    def __init__(self, store):
        self.s = store

    def add(self, owner, form):
        e = check_entry(form)
        with self.s.connect() as c:
            n = c.execute("SELECT COUNT(*) FROM expenses WHERE owner = ?", (owner,)).fetchone()[0]
            if n >= 5000:
                raise MoneyError("You have 5,000 entries; delete old ones first.")
            eid = c.execute("INSERT INTO expenses (owner, day, amount, currency, category, note, source, created_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                            (owner, e["day"], e["amount"], e["currency"], e["category"], e["note"], e["source"], now())).lastrowid
        return eid

    def delete(self, owner, eid):
        with self.s.connect() as c:
            return c.execute("DELETE FROM expenses WHERE id = ? AND owner = ?", (eid, owner)).rowcount > 0

    def profile(self, owner):
        with self.s.connect() as c:
            r = c.execute("SELECT * FROM money_profile WHERE owner = ?", (owner,)).fetchone()
        return dict(r) if r else {"owner": owner, "income": 0, "currency": "", "needs_pct": 50, "wants_pct": 30, "savings_pct": 20}

    def set_profile(self, owner, form):
        try:
            income = float(str(form.get("income") or 0).replace(",", "").replace(" ", ""))
            pcts = [int(form.get(k) or d) for k, d in (("needs_pct", 50), ("wants_pct", 30), ("savings_pct", 20))]
        except ValueError:
            raise MoneyError("The income and the percentages must be numbers.")
        if not 0 <= income < MAX_AMOUNT or any(not 0 <= p <= 100 for p in pcts) or sum(pcts) != 100:
            raise MoneyError("The three percentages must add up to 100.")
        currency = (form.get("currency") or "USD").upper()[:3]
        with self.s.connect() as c:
            c.execute("DELETE FROM money_profile WHERE owner = ?", (owner,))
            c.execute("INSERT INTO money_profile (owner, income, currency, needs_pct, wants_pct, savings_pct, updated_at) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?)", (owner, income, currency, *pcts, now()))

    def entries(self, owner, month):
        with self.s.connect() as c:
            rows = c.execute("SELECT * FROM expenses WHERE owner = ? AND day LIKE ? ORDER BY day DESC, id DESC",
                             (owner, month + "-%")).fetchall()
        return [dict(r) for r in rows]

    def months(self, owner):
        with self.s.connect() as c:
            rows = c.execute("SELECT DISTINCT substr(day, 1, 7) AS m FROM expenses WHERE owner = ? ORDER BY m DESC",
                             (owner,)).fetchall()
        return [r["m"] for r in rows]

    def month_summary(self, owner, month):
        """Totals by category and by kind, compared with the take-home pay of the profile."""
        rows = self.entries(owner, month)
        prof = self.profile(owner)
        currency = prof["currency"] or (rows[0]["currency"] if rows else "USD")
        rows_cur = [r for r in rows if r["currency"] == currency]
        other_cur = sorted({r["currency"] for r in rows if r["currency"] != currency})
        by_cat = {}
        for r in rows_cur:
            by_cat[r["category"]] = by_cat.get(r["category"], 0) + r["amount"]
        kinds = {k: 0.0 for k in KIND_LIMITS}
        for code, v in by_cat.items():
            kinds[CATEGORY[code]["kind"]] += v
        spent = kinds["needs"] + kinds["wants"]
        income = prof["income"] or 0
        limits = {"needs": prof["needs_pct"], "wants": prof["wants_pct"], "savings": prof["savings_pct"]}
        bars = []
        for k in ("needs", "wants", "savings"):
            target = income * limits[k] / 100 if income else 0
            used = kinds[k]
            bars.append({"kind": k, "amount": round(used, 2), "target": round(target, 2),
                         "pct": round(used / income * 100, 1) if income else None, "limit": limits[k],
                         "ok": (used <= target if k != "savings" else used >= target) if income else None})
        left = income - spent - kinds["savings"] if income else None
        cats = sorted(({"code": c, "name": CATEGORY[c]["name"], "icon": CATEGORY[c]["icon"], "kind": CATEGORY[c]["kind"],
                        "amount": round(v, 2)} for c, v in by_cat.items()), key=lambda x: -x["amount"])
        return {"month": month, "currency": currency, "income": income, "spent": round(spent, 2),
                "saved": round(kinds["savings"], 2), "left": round(left, 2) if left is not None else None,
                "bars": bars, "categories": cats, "count": len(rows), "other_currencies": other_cur,
                "advice": advice(bars, income, left)}

    def csv(self, owner, month):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["date", "amount", "currency", "category", "kind", "note", "source"])
        for r in sorted(self.entries(owner, month), key=lambda r: (r["day"], r["id"])):
            cat = CATEGORY.get(r["category"], CATEGORY["other"])
            w.writerow([r["day"], f"{r['amount']:.2f}", r["currency"], cat["name"], cat["kind"], _safe_cell(r["note"]), r["source"]])
        return out.getvalue()


def _safe_cell(text):
    """A note that starts with = + - @ would run as a formula in Excel - put a ' in front."""
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def advice(bars, income, left):
    if not income:
        return "Add your monthly take-home pay to compare this month with the 50/30/20 rule."
    b = {x["kind"]: x for x in bars}
    if b["needs"]["ok"] is False:
        return "Needs are above their share. Look at rent, transport and phone plans first: they repeat every month."
    if b["wants"]["ok"] is False:
        return "Wants are above their share. Pick one category to cut this month instead of cutting everything a little."
    if left is not None and left < 0:
        return "You spent more than you earned this month."
    if b["savings"]["ok"] is False:
        return "You are inside the limits. Move what is left to savings to reach the savings share."
    return "This month follows the rule. Well done."


def this_month():
    return datetime.now().strftime("%Y-%m")
