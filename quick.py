"""
quick.py - the everyday calculators of version 1.6 (no web code here, so they are easy to test).

    split_bill()   a restaurant bill with a tip, split equally or by shares, rounded up if you like
    gpa()          grade point average for four grading systems (US 4.0, Nigeria 5.0, India 10, Russia 5)
    bmi()          body mass index with the WHO groups and the healthy weight range for the height
    age()          exact age in years, months and days, and the days to the next birthday
    break_even()   how many units a small shop must sell to cover its costs (and to earn a target profit)
    subnet()       an IPv4 address with its mask: network, broadcast, first and last host, and equal subnets
    home_price()   a price estimate for a home from recent sales nearby that the person types in
                   (least squares on size and rooms; no outside data, so it works in every country)
"""

import ipaddress
import math
import re
from datetime import date

from calculators import CalcError, number


def r2(x):
    return round(x + 0.0, 2)


# ------------------------------------------------------------------ bill split

def split_bill(data):
    total = number(data, "total", "Bill", 0.01, 10 ** 12)
    tip = number(data, "tip", "Tip", 0, 100, default=10)
    people = number(data, "people", "People", 1, 500, default=2, integer=True)
    round_to = number(data, "round_to", "Round up to", 0, 10 ** 6, default=0)
    shares_text = (data.get("shares") or "").strip()
    tip_amount = total * tip / 100
    grand = total + tip_amount
    if shares_text:                                   # "Ana 2, Ben 1, Chris 1" - who pays how many shares
        rows = []
        for part in re.split(r"[,\n;]+", shares_text):
            m = re.match(r"\s*(.*?)\s+(\d+(?:\.\d+)?)\s*$", part)
            if part.strip() and not m:
                raise CalcError("shares", "Write each person as 'name number', e.g. 'Ana 2, Ben 1'.")
            if m:
                rows.append((m.group(1) or "?", float(m.group(2))))
        if not rows or sum(s for _, s in rows) <= 0:
            raise CalcError("shares", "Write each person as 'name number', e.g. 'Ana 2, Ben 1'.")
        whole = sum(s for _, s in rows)
        people_rows = [{"name": n, "share": s, "pays": grand * s / whole} for n, s in rows]
    else:
        people_rows = [{"name": f"Person {i + 1}", "share": 1, "pays": grand / people} for i in range(people)]
    if round_to > 0:
        for p in people_rows:
            p["pays"] = math.ceil(p["pays"] / round_to - 1e-9) * round_to
    else:                                             # whole cents that add up exactly to the bill
        cents = round(grand * 100)
        raw = [p["pays"] * 100 for p in people_rows]
        whole_cents = [math.floor(x + 1e-9) for x in raw]
        left = cents - sum(whole_cents)
        for k in sorted(range(len(raw)), key=lambda k: (-(raw[k] - whole_cents[k]), k))[:max(left, 0)]:
            whole_cents[k] += 1
        for p, c in zip(people_rows, whole_cents):
            p["pays"] = c / 100
    paid = sum(p["pays"] for p in people_rows)
    for p in people_rows:
        p["pays"] = r2(p["pays"])
    return {"summary": {"bill": r2(total), "tip": r2(tip_amount), "total": r2(grand), "per_person": people_rows[0]["pays"],
                        "collected": r2(paid), "extra": r2(paid - grand), "people": len(people_rows)},
            "rows": people_rows}


# ------------------------------------------------------------------ GPA

SCALES = {
    "us4": {"name": "US 4.0 (A to F)", "max": 4.0,
            "points": {"A+": 4.0, "A": 4.0, "A-": 3.7, "B+": 3.3, "B": 3.0, "B-": 2.7, "C+": 2.3, "C": 2.0, "C-": 1.7,
                       "D+": 1.3, "D": 1.0, "D-": 0.7, "F": 0.0}},
    "ng5": {"name": "Nigeria 5.0 (A to F)", "max": 5.0,
            "points": {"A": 5, "B": 4, "C": 3, "D": 2, "E": 1, "F": 0}},
    "in10": {"name": "India 10-point (O to F)", "max": 10.0,
             "points": {"O": 10, "A+": 9, "A": 8, "B+": 7, "B": 6, "C": 5, "P": 4, "F": 0}},
    "ru5": {"name": "Russia 5-point (5 to 2)", "max": 5.0,
            "points": {"5": 5, "4": 4, "3": 3, "2": 2, "ОТЛ": 5, "ХОР": 4, "УДОВЛ": 3, "НЕУД": 2}},
}
US_CLASSES = [(3.9, "Summa cum laude range at many colleges"), (3.7, "Magna cum laude range at many colleges"),
              (3.5, "Cum laude range at many colleges"), (3.0, "Good standing"), (2.0, "Satisfactory"), (0, "Below 2.0: academic probation at many colleges")]


def gpa(data):
    scale_key = data.get("scale") if data.get("scale") in SCALES else "us4"
    scale = SCALES[scale_key]
    rows = []
    for i, line in enumerate((data.get("courses") or "").strip().splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in re.split(r"[,;\t]", line)]
        if len(parts) < 3:
            raise CalcError("courses", f"Line {i}: write 'course, credits, grade'.")
        name, credits, grade = parts[0], parts[1], parts[2].upper()
        try:
            credits = float(credits.replace(",", "."))
        except ValueError:
            raise CalcError("courses", f"Line {i}: the credits must be a number.")
        if not 0 < credits <= 60:
            raise CalcError("courses", f"Line {i}: the credits must be between 0 and 60.")
        if grade in scale["points"]:
            pts = float(scale["points"][grade])
        else:
            try:
                pts = float(grade.replace(",", "."))
            except ValueError:
                raise CalcError("courses", f"Line {i}: '{parts[2]}' is not a grade of this scale.")
            if not 0 <= pts <= scale["max"]:
                raise CalcError("courses", f"Line {i}: the points must be between 0 and {scale['max']:g}.")
        rows.append({"course": name or f"Course {i}", "credits": credits, "grade": parts[2], "points": pts,
                     "quality": r2(pts * credits)})
    if not rows:
        raise CalcError("courses", "Write at least one course: 'course, credits, grade'.")
    if len(rows) > 80:
        raise CalcError("courses", "At most 80 courses.")
    credits = sum(r["credits"] for r in rows)
    value = sum(r["points"] * r["credits"] for r in rows) / credits
    summary = {"gpa": round(value, 2), "max": scale["max"], "credits": r2(credits), "courses": len(rows),
               "scale": scale["name"], "percent": round(value / scale["max"] * 100, 1)}
    if scale_key == "in10":
        summary["percentage_cbse"] = round(value * 9.5, 1)          # the CBSE rule of thumb: CGPA x 9.5
    if scale_key == "us4":
        summary["standing"] = next(t for limit, t in US_CLASSES if round(value, 2) >= limit)
    return {"summary": summary, "rows": rows}


# ------------------------------------------------------------------ BMI

BMI_GROUPS = [(16.0, "Severe thinness"), (17.0, "Moderate thinness"), (18.5, "Mild thinness"), (25.0, "Normal weight"),
              (30.0, "Overweight (pre-obese)"), (35.0, "Obesity class I"), (40.0, "Obesity class II"),
              (float("inf"), "Obesity class III")]


def bmi(data):
    units = data.get("units") if data.get("units") in ("metric", "imperial") else "metric"
    if units == "imperial":
        weight = number(data, "weight", "Weight", 20, 1100) * 0.45359237           # pounds -> kg
        height = number(data, "height", "Height", 20, 110) * 2.54                    # inches -> cm
    else:
        weight = number(data, "weight", "Weight", 10, 500)
        height = number(data, "height", "Height", 50, 260)
    m = height / 100
    value = weight / (m * m)
    group = next(name for limit, name in BMI_GROUPS if value < limit)
    low, high = 18.5 * m * m, 24.9 * m * m
    return {"summary": {"bmi": round(value, 1), "group": group, "healthy_from": round(low, 1), "healthy_to": round(high, 1),
                        "to_lose": round(max(0, weight - high), 1), "to_gain": round(max(0, low - weight), 1),
                        "weight_kg": round(weight, 1), "height_cm": round(height, 1)},
            "note": "For adults 20 years and older. Children and teenagers need age-based charts; "
                    "very muscular people can have a high BMI without extra fat."}


# ------------------------------------------------------------------ age

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _date(data, field, label, default=None):
    raw = (data.get(field) or "").strip() or default
    if not raw:
        raise CalcError(field, f"{label} is required.")
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise CalcError(field, f"{label} must be a date (year-month-day).")


def _birthday_in(year, born):
    try:
        return date(year, born.month, born.day)
    except ValueError:                                # born on 29 February: 28 February in other years
        return date(year, 2, 28)


def age(data):
    born = _date(data, "born", "Date of birth")
    on = _date(data, "on", "Age on", date.today().isoformat())
    if born > on:
        raise CalcError("born", "The date of birth must be before the other date.")
    years = on.year - born.year - (_birthday_in(on.year, born) > on)     # 29 February counts on 28 February
    last = _birthday_in(born.year + years, born)
    months, d = 0, last
    while True:
        nxt = _add_months(last, months + 1, born.day)
        if nxt > on:
            break
        months += 1
        d = nxt
    days = (on - d).days
    nb = _birthday_in(on.year, born)
    if nb <= on:
        nb = _birthday_in(on.year + 1, born)
    total = (on - born).days
    return {"summary": {"years": years, "months": months, "days": days, "total_days": total, "total_weeks": total // 7,
                        "total_months": years * 12 + months, "next_birthday": nb.isoformat(),
                        "days_to_birthday": (nb - on).days, "born_on": WEEKDAYS[born.weekday()],
                        "turns": years + 1}}


def _add_months(d, n, day):
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last_day = [31, 29 if (y % 4 == 0 and y % 100 != 0) or y % 400 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(day, last_day))


# ------------------------------------------------------------------ break-even

def break_even(data):
    fixed = number(data, "fixed", "Fixed costs per month", 0, 10 ** 12)
    price = number(data, "price", "Selling price per unit", 0.01, 10 ** 10)
    variable = number(data, "variable", "Cost per unit", 0, 10 ** 10)
    target = number(data, "target", "Profit you want per month", 0, 10 ** 12, default=0)
    expected = number(data, "expected", "Units you expect to sell per month", 0, 10 ** 10, default=0)
    margin = price - variable
    if margin <= 0:
        raise CalcError("price", "The price must be higher than the cost per unit, or every sale loses money.")
    units = math.ceil(fixed / margin - 1e-9)
    units_target = math.ceil((fixed + target) / margin - 1e-9)
    summary = {"margin": r2(margin), "margin_pct": round(margin / price * 100, 1), "units": units, "revenue": r2(units * price),
               "units_target": units_target, "revenue_target": r2(units_target * price)}
    rows = []
    top = max(units_target, int(expected), 1) * 1.5
    for i in range(11):
        q = round(top * i / 10)
        rows.append({"units": q, "revenue": r2(q * price), "costs": r2(fixed + q * variable), "profit": r2(q * margin - fixed)})
    if expected:
        profit = expected * margin - fixed
        summary.update(expected_profit=r2(profit), safety_margin=round((expected - fixed / margin) / expected * 100, 1))
    return {"summary": summary, "rows": rows}


# ------------------------------------------------------------------ IPv4 subnet

def subnet(data):
    text = (data.get("address") or "").strip()
    if "/" not in text and data.get("mask"):
        text += "/" + str(data.get("mask")).strip()
    try:
        iface = ipaddress.IPv4Interface(text if "/" in text else text + "/24")
    except (ipaddress.AddressValueError, ipaddress.NetmaskValueError, ValueError):
        raise CalcError("address", "Write an IPv4 address with its prefix, e.g. 192.168.1.10/26.")
    net = iface.network
    usable = max(net.num_addresses - 2, 0) if net.prefixlen < 31 else net.num_addresses
    first = net.network_address + (1 if net.prefixlen < 31 else 0)
    last = net.broadcast_address - (1 if net.prefixlen < 31 else 0)
    first_octet = int(str(iface.ip).split(".")[0])
    cls = "A" if first_octet < 128 else "B" if first_octet < 192 else "C" if first_octet < 224 else "D (multicast)" if first_octet < 240 else "E"
    summary = {"address": str(iface.ip), "prefix": net.prefixlen, "mask": str(net.netmask), "wildcard": str(net.hostmask),
               "network": str(net.network_address), "broadcast": str(net.broadcast_address), "first": str(first),
               "last": str(last), "hosts": usable, "addresses": net.num_addresses, "class": cls,
               "private": iface.ip.is_private, "binary_mask": ".".join(f"{int(o):08b}" for o in str(net.netmask).split("."))}
    parts = int(number(data, "subnets", "Split into", 0, 1024, default=0, integer=True))
    rows = []
    if parts > 1:                                       # FLSM: equal subnets
        extra = math.ceil(math.log2(parts))
        if net.prefixlen + extra > 30:
            raise CalcError("subnets", "The network is too small for that many subnets.")
        for s in list(net.subnets(prefixlen_diff=extra))[:parts]:
            rows.append({"subnet": str(s), "first": str(s.network_address + 1), "last": str(s.broadcast_address - 1),
                         "broadcast": str(s.broadcast_address), "hosts": s.num_addresses - 2})
        summary["new_prefix"] = net.prefixlen + extra
    return {"summary": summary, "rows": rows}


# ------------------------------------------------------------------ home price from nearby sales

def _solve3(a, b):
    """Solve a 3x3 linear system (Gaussian elimination with partial pivoting). None if it has no single answer."""
    m = [row[:] + [v] for row, v in zip(a, b)]
    for c in range(3):
        p = max(range(c, 3), key=lambda i: abs(m[i][c]))
        if abs(m[p][c]) < 1e-9:
            return None
        m[c], m[p] = m[p], m[c]
        for i in range(3):
            if i != c:
                k = m[i][c] / m[c][c]
                m[i] = [x - k * y for x, y in zip(m[i], m[c])]
    return [m[i][3] / m[i][i] for i in range(3)]


def home_price(data):
    """Lines 'size m2, rooms, price'. With 5 or more sales: price = a + b·size + c·rooms (least squares).
    With fewer, or when rooms do not help: the median price per m² times the size."""
    size = number(data, "size", "Size of the home", 5, 100000)
    rooms = number(data, "rooms", "Rooms", 0, 100, default=0)
    sales = []
    for i, line in enumerate((data.get("sales") or "").strip().splitlines(), 1):
        if not line.strip():
            continue
        parts = [p for p in re.split(r"[,;\t ]+", line.strip()) if p]
        try:
            vals = [float(p) for p in parts[:3]]
        except ValueError:
            raise CalcError("sales", f"Line {i}: write 'size, rooms, price' with numbers only.")
        if len(vals) != 3 or vals[0] <= 0 or vals[2] <= 0:
            raise CalcError("sales", f"Line {i}: write 'size, rooms, price' (size and price above 0).")
        sales.append(vals)
    if len(sales) < 2:
        raise CalcError("sales", "Type at least 2 recent sales nearby (5 or more give a better estimate).")
    if len(sales) > 200:
        raise CalcError("sales", "At most 200 sales.")
    per_m2 = sorted(p / s for s, _, p in sales)
    median = per_m2[len(per_m2) // 2] if len(per_m2) % 2 else (per_m2[len(per_m2) // 2 - 1] + per_m2[len(per_m2) // 2]) / 2
    method, coefs = "median price per m²", None
    if len(sales) >= 5 and len({r for _, r, _ in sales}) > 1:
        xtx = [[0.0] * 3 for _ in range(3)]
        xty = [0.0] * 3
        for s, r, p in sales:
            x = (1.0, s, r)
            for i in range(3):
                xty[i] += x[i] * p
                for j in range(3):
                    xtx[i][j] += x[i] * x[j]
        coefs = _solve3(xtx, xty)
        if coefs and coefs[1] > 0:
            method = "least squares on size and rooms"
        else:
            coefs = None
    if coefs:
        predict = lambda s, r: coefs[0] + coefs[1] * s + coefs[2] * r      # noqa: E731
    else:
        predict = lambda s, r: median * s                                   # noqa: E731
    errors = [p - predict(s, r) for s, r, p in sales]
    spread = math.sqrt(sum(e * e for e in errors) / max(len(sales) - (3 if coefs else 1), 1))
    estimate = predict(size, rooms)
    if estimate <= 0:
        raise CalcError("size", "The sales you typed cannot give a price for this size. Add sales of similar homes.")
    mean_p = sum(p for _, _, p in sales) / len(sales)
    ss_tot = sum((p - mean_p) ** 2 for _, _, p in sales)
    r2_ = 1 - sum(e * e for e in errors) / ss_tot if ss_tot else 0
    return {"summary": {"estimate": r2(estimate), "low": r2(max(estimate - spread, 0)), "high": r2(estimate + spread),
                        "per_m2": r2(estimate / size), "median_per_m2": r2(median), "sales": len(sales), "method": method,
                        "fit": round(r2_, 2), "per_m2_coef": r2(coefs[1]) if coefs else None,
                        "per_room_coef": r2(coefs[2]) if coefs else None},
            "points": [{"size": s, "price": p} for s, _, p in sales]}


TOOLS = {
    "split-bill": split_bill, "gpa": gpa, "bmi": bmi, "age": age, "break-even": break_even, "subnet": subnet,
    "home-price": home_price,
}
