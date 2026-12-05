"""
calculators.py - the finance maths of CalcWise (no web code here, so it is easy to test).

Calculators
    investment()    lump sum + optional monthly deposits, simple or compound interest,
                    compounding frequency, inflation-adjusted value, year-by-year table
    bond()          home loan (bond / mortgage): monthly repayment, extra payments,
                    property tax + insurance, affordability check, amortization schedule
    loan()          personal / car loan: EMI, processing fee and the real APR
    savings_goal()  how much to save every month to reach a target
    retirement()    savings at retirement, the monthly income they can pay, and the gap
    inflation()     what a price will be in the future and what money loses (version 1.2)
    compare()       two plans of the same calculator side by side (version 1.2)
    debt_payoff()   several debts: snowball or avalanche order, payoff month of each debt (version 1.4)
    rent_vs_buy()   net worth of buying a home or renting and investing the difference (version 1.4)
    budget()        the 50/30/20 rule for a monthly take-home pay (version 1.4)
    vat()           add VAT / GST to a price or take it out (version 1.4)

Version 1.2 also adds to investment(): a tax on the interest and a "range of outcomes" made by
simulating 1,000 possible futures (Monte Carlo) when the yearly ups and downs (volatility) are above 0.
Tax calculators for Rwanda and Russia are in taxes.py (their tables live in the database).

The two original formulas from the HyperionDev capstone are kept exactly:
    simple interest   A = P (1 + r t)
    compound interest A = P (1 + r) ^ t
    bond repayment    x = (i P) / (1 - (1 + i) ^ (-n))
"""

import math
import random
from datetime import date


class CalcError(ValueError):
    """Wrong input - the message is shown next to the field."""

    def __init__(self, field, message):
        super().__init__(message)
        self.field = field
        self.message = message


# ------------------------------------------------------------------ input helpers

def number(data, field, label, minimum=None, maximum=None, default=None, integer=False):
    raw = data.get(field, default)
    if raw in (None, ""):
        if default is not None:
            return default
        raise CalcError(field, f"{label} is required.")
    try:
        value = float(str(raw).replace(",", "").replace(" ", ""))
    except ValueError:
        raise CalcError(field, f"{label} must be a number.")
    if not math.isfinite(value):
        raise CalcError(field, f"{label} must be a number.")
    if integer:
        if value != int(value):
            raise CalcError(field, f"{label} must be a whole number.")
        value = int(value)
    if minimum is not None and value < minimum:
        raise CalcError(field, f"{label} must be at least {minimum:,g}.")
    if maximum is not None and value > maximum:
        raise CalcError(field, f"{label} must be at most {maximum:,g}.")
    return value


def choice(data, field, label, options, default=None):
    value = str(data.get(field, default) or "").lower()
    if value not in options:
        raise CalcError(field, f"Please choose a valid {label.lower()}.")
    return value


def r2(x):
    return round(x + 0.0, 2)


def add_months(start, months):
    y, m = divmod(start.month - 1 + months, 12)
    return date(start.year + y, m + 1, min(start.day, 28))


COMPOUNDING = {"annually": 1, "semi-annually": 2, "quarterly": 4, "monthly": 12, "daily": 365}
MAX_MONEY = 1e12


# ------------------------------------------------------------------ 1. investment

def investment(data):
    principal = number(data, "principal", "Initial deposit", 0, MAX_MONEY)
    rate = number(data, "rate", "Interest rate", 0, 100) / 100
    years = number(data, "years", "Number of years", 1, 100, integer=True)
    kind = choice(data, "interest_type", "Interest type", ("simple", "compound"), "compound")
    freq = choice(data, "compounding", "Compounding", COMPOUNDING, "annually")
    monthly = number(data, "monthly_deposit", "Monthly deposit", 0, MAX_MONEY, default=0)
    inflation = number(data, "inflation", "Inflation", 0, 50, default=0) / 100
    tax_rate = number(data, "tax_rate", "Tax on interest", 0, 60, default=0) / 100
    volatility = number(data, "volatility", "Ups and downs (volatility)", 0, 60, default=0) / 100
    if principal == 0 and monthly == 0:
        raise CalcError("principal", "Enter an initial deposit or a monthly deposit.")

    n = COMPOUNDING[freq]
    month_rate = (1 + rate / n) ** (n / 12) - 1          # same yearly growth as the chosen compounding
    balance, deposited, simple_interest = principal, principal, 0.0
    rows = []
    for month in range(1, years * 12 + 1):
        if kind == "simple":
            simple_interest += deposited * rate / 12     # interest only on the money deposited
        else:
            balance *= 1 + month_rate
        balance += monthly                                # deposit at the end of the month
        deposited += monthly
        if month % 12 == 0:
            value = deposited + simple_interest if kind == "simple" else balance
            rows.append({"year": month // 12, "deposited": r2(deposited), "interest": r2(value - deposited),
                         "balance": r2(value), "real_value": r2(value / (1 + inflation) ** (month // 12))})
    final = rows[-1]["balance"]
    tax = max(rows[-1]["interest"], 0) * tax_rate             # paid once on the interest at the end
    effective = (1 + rate / n) ** n - 1 if kind == "compound" else rate
    model = choice(data, "model", "Kind of ups and downs", ("normal", "fat", "history"), "normal")
    tail_df = number(data, "tail_df", "Fat-tail degrees of freedom", 3, 30, default=4, integer=True)
    history = None
    if model == "history" and kind == "compound" and not data.get("_compare"):
        hist = data.get("_history")
        if not hist or len(hist.get("returns", {})) < 10:
            raise CalcError("model", "No historical returns are available. Choose another kind of ups and downs.")
        spread = simulate_history(principal, monthly, hist["returns"], years, inflation)
        history = history_windows(principal, monthly, hist, years)
    else:
        spread = simulate(principal, monthly, month_rate, volatility, years, inflation, model=model, nu=tail_df) \
            if volatility and kind == "compound" and model != "history" and not data.get("_compare") else None
    # the same money with the other interest type - shown as a comparison
    other = investment({**data, "interest_type": "simple" if kind == "compound" else "compound",
                        "_compare": "1"}) if not data.get("_compare") else None
    return {
        "summary": {
            "final_value": final,
            "total_deposited": rows[-1]["deposited"],
            "total_interest": rows[-1]["interest"],
            "real_value": rows[-1]["real_value"],
            "effective_rate": r2(effective * 100),
            "growth_multiple": r2(final / rows[-1]["deposited"]) if rows[-1]["deposited"] else 0,
            "other_type": None if other is None else {"type": "simple" if kind == "compound" else "compound",
                                                      "final_value": other["summary"]["final_value"]},
            "tax": r2(tax), "after_tax": r2(final - tax),
            "range": None if spread is None else spread["final"],
            "history": history,
        },
        "spread": None if spread is None else spread["years"],
        "sentence": ("After {years} years with {interest_type} interest at {rate}% a year "
                     "you will have {final_value}: you put in {total_deposited} and earn {total_interest} interest."),
        "schedule": rows,
    }


def simulate(principal, monthly, month_rate, volatility, years, inflation, paths=1000, seed=2026, model="normal", nu=4):
    """Monte Carlo: 1,000 possible futures. Each month the return is random around the expected return
    (yearly standard deviation = volatility). The seed is fixed, so the same inputs always give the same answer.
    Returns the 10th, 50th and 90th percentile for every year.

    model "normal": normal distribution (version 1.2).
    model "fat" (version 1.3): Student t with nu degrees of freedom (4 by default, version 1.4: 3-30), scaled to the
    same standard deviation. It has "fat tails": big crashes and big jumps happen more often, like in real markets.
    A small nu means fatter tails; at 30 it is almost a bell curve."""
    rnd = random.Random(seed)
    sd = volatility / math.sqrt(12)
    if model == "fat":
        scale = sd / math.sqrt(nu / (nu - 2))

        def draw(mu, _sd):
            z = rnd.gauss(0, 1)
            chi2 = sum(rnd.gauss(0, 1) ** 2 for _ in range(nu))
            return mu + scale * z / math.sqrt(chi2 / nu)
        rnd_gauss = draw
    else:
        rnd_gauss = rnd.gauss
    ends = [[] for _ in range(years)]
    for _ in range(paths):
        balance = principal
        for month in range(1, years * 12 + 1):
            balance = max(0.0, balance * (1 + max(-1.0, rnd_gauss(month_rate, sd)))) + monthly
            if month % 12 == 0:
                ends[month // 12 - 1].append(balance)
    return _percentiles(ends, principal, monthly, years, inflation)


def _percentiles(ends, principal, monthly, years, inflation):
    pick = lambda xs, q: sorted(xs)[min(len(xs) - 1, int(q * len(xs)))]
    rows = [{"year": y + 1, "low": r2(pick(e, 0.10)), "mid": r2(pick(e, 0.50)), "high": r2(pick(e, 0.90))}
            for y, e in enumerate(ends)]
    last = ends[-1]
    target = principal + monthly * 12 * years
    return {"years": rows, "final": {"low": rows[-1]["low"], "mid": rows[-1]["mid"], "high": rows[-1]["high"],
                                     "loss_chance": r2(sum(1 for v in last if v < target) / len(last) * 100),
                                     "real_mid": r2(rows[-1]["mid"] / (1 + inflation) ** years)}}


def simulate_history(principal, monthly, returns, years, inflation, paths=1000, seed=2026):
    """Version 1.4 - bootstrap: every simulated year is a real past year picked at random (with its real return),
    so crashes like 1931 or 2008 appear as often as they did in history. The year's return is spread evenly
    over its 12 months. returns: {year: return %}."""
    rnd = random.Random(seed)
    pool = [float(v) / 100 for v in returns.values()]
    ends = [[] for _ in range(years)]
    for _ in range(paths):
        balance = principal
        for y in range(years):
            m = (1 + max(-0.99, rnd.choice(pool))) ** (1 / 12) - 1
            for _ in range(12):
                balance = balance * (1 + m) + monthly
            ends[y].append(balance)
    return _percentiles(ends, principal, monthly, years, inflation)


def history_windows(principal, monthly, hist, years):
    """Every real period of `years` years in the data (1928-1937, 1929-1938, ...): the worst and the best start,
    and how many periods ended below the money put in."""
    data = sorted((int(y), float(v) / 100) for y, v in hist["returns"].items())
    yrs = [y for y, _ in data]
    if years > len(data):
        return {"name": hist.get("name", ""), "source": hist.get("source", ""), "first": yrs[0], "last": yrs[-1],
                "periods": 0, "geo_mean": r2((math.prod(1 + v for _, v in data) ** (1 / len(data)) - 1) * 100)}
    results = []
    for i in range(len(data) - years + 1):
        balance = principal
        for _, r in data[i:i + years]:
            m = (1 + max(-0.99, r)) ** (1 / 12) - 1
            for _ in range(12):
                balance = balance * (1 + m) + monthly
        results.append((balance, data[i][0]))
    put_in = principal + monthly * 12 * years
    worst, best = min(results), max(results)
    mid = sorted(results)[len(results) // 2]
    return {"name": hist.get("name", ""), "source": hist.get("source", ""), "first": yrs[0], "last": yrs[-1],
            "periods": len(results), "worst": r2(worst[0]), "worst_start": worst[1], "best": r2(best[0]),
            "best_start": best[1], "median": r2(mid[0]),
            "below_deposits": r2(sum(1 for v, _ in results if v < put_in) / len(results) * 100),
            "geo_mean": r2((math.prod(1 + v for _, v in data) ** (1 / len(data)) - 1) * 100)}


# ------------------------------------------------------------------ 2. bond / home loan

def payment(principal, annual_rate, months):
    """Monthly repayment of an amortizing loan (the original capstone formula)."""
    i = annual_rate / 12
    if principal <= 0:
        return 0.0
    if i == 0:
        return principal / months
    return (i * principal) / (1 - (1 + i) ** -months)


def amortize(principal, annual_rate, months, extra=0.0, start=None):
    i = annual_rate / 12
    pay = payment(principal, annual_rate, months)
    balance, rows, total_interest, m = principal, [], 0.0, 0
    start = start or date.today().replace(day=1)
    while balance > 0.005 and m < months:
        m += 1
        interest = balance * i
        principal_part = min(pay + extra - interest, balance)
        if principal_part <= 0:
            raise CalcError("rate", "The repayment does not even cover the interest.")
        balance -= principal_part
        total_interest += interest
        rows.append({"month": m, "date": add_months(start, m - 1).isoformat(), "payment": r2(interest + principal_part),
                     "interest": r2(interest), "principal": r2(principal_part), "balance": r2(max(balance, 0))})
    return pay, rows, total_interest


def yearly(rows):
    out = {}
    for r in rows:
        y = (r["month"] - 1) // 12 + 1
        o = out.setdefault(y, {"year": y, "paid": 0, "interest": 0, "principal": 0, "balance": 0})
        o["paid"] += r["payment"]
        o["interest"] += r["interest"]
        o["principal"] += r["principal"]
        o["balance"] = r["balance"]
    return [{k: r2(v) if k != "year" else v for k, v in o.items()} for o in out.values()]


def bond(data):
    price = number(data, "price", "House price", 1, MAX_MONEY)
    deposit = number(data, "deposit", "Deposit", 0, MAX_MONEY, default=0)
    if deposit >= price:
        raise CalcError("deposit", "The deposit must be smaller than the house price.")
    rate = number(data, "rate", "Interest rate", 0, 50) / 100
    unit = choice(data, "term_unit", "Term unit", ("years", "months"), "years")
    term = number(data, "term", "Repayment period", 1, 600 if unit == "months" else 50, integer=True)
    months = term * 12 if unit == "years" else term
    extra = number(data, "extra", "Extra monthly payment", 0, MAX_MONEY, default=0)
    tax = number(data, "property_tax", "Property tax per year", 0, MAX_MONEY, default=0)
    insurance = number(data, "insurance", "Home insurance per year", 0, MAX_MONEY, default=0)
    income = number(data, "income", "Monthly income", 0, MAX_MONEY, default=0)
    raw_start = str(data.get("start") or "")
    if len(raw_start) == 7:                       # "2026-11" from a month picker
        raw_start += "-01"
    try:
        start = date.fromisoformat(raw_start or date.today().replace(day=1).isoformat())
    except ValueError:
        raise CalcError("start", "Please enter a valid start date.")

    loan_amount = price - deposit
    pay, rows, interest = amortize(loan_amount, rate, months, extra, start)
    base_interest = amortize(loan_amount, rate, months)[2] if extra else interest
    monthly_cost = pay + extra + (tax + insurance) / 12
    ratio = monthly_cost / income * 100 if income else None
    s = {
        "loan_amount": r2(loan_amount),
        "deposit_percent": r2(deposit / price * 100),
        "monthly_payment": r2(pay),
        "monthly_total": r2(monthly_cost),
        "total_interest": r2(interest),
        "total_paid": r2(loan_amount + interest),
        "months": months,
        "payoff_months": len(rows),
        "payoff_date": rows[-1]["date"],
        "interest_saved": r2(base_interest - interest),
        "months_saved": months - len(rows),
        "income_ratio": r2(ratio) if ratio is not None else None,
        "affordability": None if ratio is None else ("good" if ratio <= 28 else "stretch" if ratio <= 36 else "risky"),
    }
    sentence = "Your monthly bond repayment is {monthly_payment}. Over the loan you pay {total_interest} in interest."
    if extra:
        sentence += " Paying {extra} extra a month finishes the loan {months_saved} months early."
    return {"summary": s, "sentence": sentence, "schedule": rows, "yearly": yearly(rows), "extra": r2(extra)}


# ------------------------------------------------------------------ 3. personal / car loan

def apr(amount_received, pay, months):
    """Annual rate at which the money really received is paid back (finds the rate by bisection)."""
    if amount_received <= 0:
        return 0.0
    lo, hi = 0.0, 5.0
    for _ in range(200):
        mid = (lo + hi) / 2
        i = mid / 12
        pv = pay * months if i == 0 else pay * (1 - (1 + i) ** -months) / i
        lo, hi = (mid, hi) if pv > amount_received else (lo, mid)
    return (lo + hi) / 2


def loan(data):
    amount = number(data, "amount", "Loan amount", 1, MAX_MONEY)
    rate = number(data, "rate", "Interest rate", 0, 60) / 100
    months = number(data, "months", "Loan period", 1, 480, integer=True)
    fee_pct = number(data, "fee", "Processing fee", 0, 10, default=0) / 100
    pay, rows, interest = amortize(amount, rate, months)
    fee = amount * fee_pct
    real = apr(amount - fee, pay, months) * 100
    return {
        "summary": {"monthly_payment": r2(pay), "total_interest": r2(interest), "fee": r2(fee),
                    "total_cost": r2(interest + fee), "total_paid": r2(amount + interest + fee),
                    "apr": r2(real), "interest_share": r2(interest / (amount + interest) * 100) if amount else 0},
        "sentence": "Your EMI is {monthly_payment} for {months} months. The loan costs {total_cost} in interest and "
                    "fees - a real yearly rate (APR) of {apr}.",
        "schedule": rows,
        "yearly": yearly(rows),
    }


# ------------------------------------------------------------------ 4. savings goal

def savings_goal(data):
    target = number(data, "target", "Goal amount", 1, MAX_MONEY)
    current = number(data, "current", "Money you already have", 0, MAX_MONEY, default=0)
    years = number(data, "years", "Years", 0.25, 60)
    rate = number(data, "rate", "Interest rate", 0, 50, default=0) / 100
    months = max(1, round(years * 12))
    i = rate / 12
    grown = current * (1 + i) ** months
    if grown >= target:
        need = 0.0
    elif i == 0:
        need = (target - grown) / months
    else:
        need = (target - grown) * i / ((1 + i) ** months - 1)
    balance, rows = current, []
    for m in range(1, months + 1):
        balance = balance * (1 + i) + need
        if months <= 36 or m % 12 == 0 or m == months:     # short goals: every month, long goals: every year
            rows.append({"month": m, "year": r2(m / 12), "deposited": r2(current + need * m), "balance": r2(balance)})
    deposits = need * months
    return {
        "summary": {"monthly_saving": r2(need), "weekly_saving": r2(need * 12 / 52), "total_deposits": r2(deposits),
                    "interest_earned": r2(max(balance - current - deposits, 0)), "months": months,
                    "goal_date": add_months(date.today(), months).isoformat(), "already_reached": need == 0},
        "sentence": ("Your current savings already reach the goal - no extra saving needed." if need == 0 else
                     "Save {monthly_saving} every month (about {weekly_saving} a week) to reach your goal."),
        "schedule": rows,
    }


# ------------------------------------------------------------------ 5. retirement

def retirement(data):
    age = number(data, "age", "Current age", 15, 90, integer=True)
    retire = number(data, "retire_age", "Retirement age", age + 1, 100, integer=True)
    life = number(data, "life_expectancy", "Plan until age", retire + 1, 120, integer=True)
    savings = number(data, "savings", "Current savings", 0, MAX_MONEY, default=0)
    monthly = number(data, "monthly", "Monthly contribution", 0, MAX_MONEY, default=0)
    grow_rate = number(data, "return_before", "Return before retirement", 0, 30) / 100
    after_rate = number(data, "return_after", "Return after retirement", 0, 30) / 100
    inflation = number(data, "inflation", "Inflation", 0, 30, default=0) / 100
    want = number(data, "income_wanted", "Monthly income wanted (today's money)", 0, MAX_MONEY, default=0)

    m_save, m_draw = (retire - age) * 12, (life - retire) * 12
    i, j = grow_rate / 12, after_rate / 12
    balance, rows = savings, []
    for m in range(1, m_save + 1):
        balance = balance * (1 + i) + monthly
        if m % 12 == 0:
            rows.append({"age": age + m // 12, "balance": r2(balance), "phase": "saving"})
    at_retirement = balance
    infl_factor = (1 + inflation) ** (retire - age)
    # level monthly income the pot can pay until the plan age
    income = at_retirement / m_draw if j == 0 else at_retirement * j / (1 - (1 + j) ** -m_draw)
    want_future = want * infl_factor
    needed_pot = want_future * m_draw if j == 0 else want_future * (1 - (1 + j) ** -m_draw) / j
    gap = needed_pot - at_retirement
    extra = 0.0
    if gap > 0:
        extra = gap / m_save if i == 0 else gap * i / ((1 + i) ** m_save - 1)
    pay_out = want_future if want else income
    for m in range(1, m_draw + 1):
        balance = balance * (1 + j) - pay_out
        if m % 12 == 0:
            rows.append({"age": retire + m // 12, "balance": r2(max(balance, 0)), "phase": "retired"})
    runs_out = next((r["age"] for r in rows if r["phase"] == "retired" and r["balance"] <= 0), None)
    return {
        "summary": {"at_retirement": r2(at_retirement), "monthly_income": r2(income),
                    "monthly_income_today": r2(income / infl_factor), "needed_pot": r2(needed_pot) if want else None,
                    "gap": r2(gap) if want else None, "extra_monthly": r2(extra) if want else None,
                    "on_track": (gap <= 0) if want else None, "money_lasts_until": runs_out,
                    "years_saving": retire - age, "years_retired": life - retire},
        "sentence": ("At {retire_age} you will have {at_retirement}. It can pay {monthly_income} a month "
                     "(worth {monthly_income_today} in today's money) until age {life_expectancy}."),
        "schedule": rows,
    }


# ------------------------------------------------------------------ 6. inflation (version 1.2)

def inflation(data):
    amount = number(data, "amount", "Amount", 0.01, MAX_MONEY)
    rate = number(data, "rate", "Inflation per year", -20, 100) / 100
    years = number(data, "years", "Number of years", 1, 100, integer=True)
    if rate <= -1:
        raise CalcError("rate", "Inflation must be above -100 %.")
    rows = []
    for y in range(1, years + 1):
        f = (1 + rate) ** y
        rows.append({"year": y, "price": r2(amount * f), "buys": r2(amount / f)})
    future, buys = rows[-1]["price"], rows[-1]["buys"]
    double = math.log(2) / math.log(1 + rate) if rate > 0 else None
    return {
        "summary": {"future_price": future, "purchasing_power": buys, "loss": r2(amount - buys),
                    "loss_percent": r2((1 - buys / amount) * 100), "total_rise": r2((future / amount - 1) * 100),
                    "doubling_years": r2(double) if double else None},
        "sentence": "With {rate}% inflation a year, what costs {amount} today will cost {future_price} after "
                    "{years} years, and {amount} will buy only what {purchasing_power} buys today.",
        "schedule": rows,
    }


# ------------------------------------------------------------------ 7. debt payoff (version 1.4)

def parse_debts(text):
    """Lines 'name, balance, rate %, minimum payment' -> list of dicts (at most 15 debts)."""
    debts = []
    for i, line in enumerate(l.strip() for l in str(text or "").replace("\r", "").split("\n")):
        if not line:
            continue
        parts = [p.strip() for p in line.replace(";", ",").replace("|", ",").split(",")]
        if len(parts) != 4:
            raise CalcError("debts", f"Line {i + 1}: write 'name, balance, rate %, minimum payment'.")
        try:
            bal, rate, minimum = (float(p.replace("%", "").replace(" ", "")) for p in parts[1:])
        except ValueError:
            raise CalcError("debts", f"Line {i + 1}: balance, rate and minimum payment must be numbers.")
        if not (0 < bal <= MAX_MONEY and 0 <= rate <= 200 and 0 < minimum <= MAX_MONEY):
            raise CalcError("debts", f"Line {i + 1}: the numbers are not possible.")
        name = (parts[0] or f"Debt {i + 1}")[:40]
        while name in {d["name"] for d in debts}:          # every debt needs its own name for the chart
            name = name[:36] + f" {len(debts) + 1}"
        debts.append({"name": name, "balance": bal, "rate": rate, "minimum": minimum})
    if not debts:
        raise CalcError("debts", "Write at least one debt.")
    if len(debts) > 15:
        raise CalcError("debts", "At most 15 debts.")
    return debts


def _payoff(debts, extra, method, max_months=600):
    """Month by month: interest on every debt, the minimum on every debt, then the extra money (and the minimums of
    debts already paid off - the "snowball") goes to the first debt in the chosen order."""
    ds = [dict(d, paid_month=None) for d in debts]
    budget = sum(d["minimum"] for d in ds) + extra
    month, total_interest, total_paid = 0, 0.0, 0.0
    rows = [{"year": 0, "month": 0, "paid": 0, "interest": 0, "balance": r2(sum(d["balance"] for d in ds)),   # the start
             "debts": {d["name"]: r2(d["balance"]) for d in ds}}]
    year = {"interest": 0.0, "paid": 0.0}
    while any(d["balance"] > 0.005 for d in ds):
        month += 1
        if month > max_months:
            raise CalcError("extra", "With these payments the debts are not paid off in 50 years. Pay more each month.")
        for d in ds:
            if d["balance"] > 0.005:
                it = d["balance"] * d["rate"] / 1200
                d["balance"] += it
                total_interest += it
                year["interest"] += it
        money = budget
        for d in ds:                                      # minimums first
            if d["balance"] > 0.005:
                pay = min(d["minimum"], d["balance"], money)
                d["balance"] -= pay
                money -= pay
        key = (lambda d: (-d["rate"], d["balance"])) if method == "avalanche" else (lambda d: (d["balance"], -d["rate"]))
        for d in sorted((d for d in ds if d["balance"] > 0.005), key=key):
            if money <= 0:
                break
            pay = min(money, d["balance"])
            d["balance"] -= pay
            money -= pay
        spent = budget - money
        total_paid += spent
        year["paid"] += spent
        for d in ds:
            if d["balance"] <= 0.005 and d["paid_month"] is None:
                d["balance"], d["paid_month"] = 0.0, month
        if month % 12 == 0 or all(d["balance"] <= 0.005 for d in ds):
            rows.append({"year": (month - 1) // 12 + 1, "month": month, "paid": r2(year["paid"]), "interest": r2(year["interest"]),
                         "balance": r2(sum(d["balance"] for d in ds)),
                         "debts": {d["name"]: r2(d["balance"]) for d in ds}})
            year = {"interest": 0.0, "paid": 0.0}
    return month, total_interest, total_paid, ds, rows


def debt_payoff(data):
    debts = parse_debts(data.get("debts"))
    extra = number(data, "extra", "Extra payment per month", 0, MAX_MONEY, default=0)
    method = choice(data, "method", "Method", ("avalanche", "snowball"), "avalanche")
    start = month_value(data, "start")
    for d in debts:
        if d["minimum"] <= d["balance"] * d["rate"] / 1200 and extra == 0:
            raise CalcError("debts", f"{d['name']}: the minimum payment does not even cover the interest.")
    months, interest, paid, ds, rows = _payoff(debts, extra, method)
    other = "snowball" if method == "avalanche" else "avalanche"
    o_months, o_interest, _, _, _ = _payoff(debts, extra, other)
    try:
        b_months, b_interest, _, _, _ = _payoff(debts, 0, method) if extra else (months, interest, 0, 0, 0)
    except CalcError:
        b_months, b_interest = None, None
    order = sorted(({"name": d["name"], "month": d["paid_month"], "date": add_months(start, d["paid_month"] - 1).isoformat(),
                     "balance": r2(first["balance"]), "rate": d["rate"]}
                    for d, first in zip(ds, debts)), key=lambda r: r["month"])
    return {
        "summary": {
            "payoff_months": months, "payoff_date": add_months(start, months - 1).isoformat(),
            "total_interest": r2(interest), "total_paid": r2(paid),
            "total_debt": r2(sum(d["balance"] for d in debts)),
            "monthly_budget": r2(sum(d["minimum"] for d in debts) + extra),
            "debt_count": len(debts), "method": method,
            "other_method": {"method": other, "months": o_months, "total_interest": r2(o_interest)},
            "interest_saved": None if b_interest is None else r2(b_interest - interest),
            "months_saved": None if b_months is None else b_months - months,
        },
        "sentence": "With {monthly_budget} a month and the {method} order you are debt-free in {payoff_months} months and pay {total_interest} interest.",
        "order": order,
        "schedule": rows,
    }


def month_value(data, field):
    raw = str(data.get(field) or "")
    try:
        y, m = (int(x) for x in raw.split("-")[:2])
        return date(y, m, 1)
    except ValueError:
        return date.today().replace(day=1)


# ------------------------------------------------------------------ 8. rent or buy (version 1.4)

def rent_vs_buy(data):
    price = number(data, "price", "Home price", 1, MAX_MONEY)
    deposit_pct = number(data, "deposit_pct", "Deposit", 0, 100, default=20)
    rate = number(data, "rate", "Loan interest rate", 0, 50) / 100
    term = number(data, "term", "Loan period", 1, 40, integer=True)
    rent = number(data, "rent", "Monthly rent", 0, MAX_MONEY)
    rent_growth = number(data, "rent_growth", "Rent increase", 0, 50, default=0) / 100
    price_growth = number(data, "price_growth", "Home value growth", -20, 50, default=0) / 100
    invest = number(data, "invest_return", "Return on investments", 0, 50, default=0) / 100
    owner_costs = number(data, "owner_costs", "Owner costs", 0, 20, default=0) / 100
    buy_costs = number(data, "buy_costs", "Buying costs", 0, 30, default=0) / 100
    sell_costs = number(data, "sell_costs", "Selling costs", 0, 30, default=0) / 100
    horizon = number(data, "horizon", "Years you stay", 1, 50, integer=True)
    loan = price * (1 - deposit_pct / 100)
    pay = payment(loan, rate, term * 12)
    mi, ri = rate / 12, (1 + invest) ** (1 / 12) - 1
    balance, value, cur_rent = loan, price, rent
    renter = price * deposit_pct / 100 + price * buy_costs      # the renter invests the money the buyer puts in
    buyer_side = 0.0                                             # the buyer invests when owning costs less than renting
    rows, breakeven, first_year_cost = [], None, 0.0
    for m in range(1, horizon * 12 + 1):
        interest = balance * mi
        p = min(pay, balance + interest) if balance > 0.005 else 0.0
        balance = max(0.0, balance + interest - p)
        own_cost = p + value * owner_costs / 12
        if m <= 12:
            first_year_cost += own_cost
        renter *= 1 + ri
        buyer_side *= 1 + ri
        diff = own_cost - cur_rent
        if diff > 0:
            renter += diff
        else:
            buyer_side += -diff
        value *= (1 + price_growth) ** (1 / 12)
        if m % 12 == 0:
            y = m // 12
            buy_worth = value * (1 - sell_costs) - balance + buyer_side
            rows.append({"year": y, "home_value": r2(value), "loan_left": r2(balance), "buy_worth": r2(buy_worth),
                         "rent_worth": r2(renter), "rent": r2(cur_rent), "difference": r2(buy_worth - renter)})
            if breakeven is None and buy_worth >= renter:
                breakeven = y
            cur_rent *= 1 + rent_growth
    last = rows[-1]
    return {
        "summary": {
            "buy_worth": last["buy_worth"], "rent_worth": last["rent_worth"], "difference": r2(abs(last["difference"])),
            "better": "buy" if last["difference"] >= 0 else "rent", "breakeven_year": breakeven,
            "monthly_payment": r2(pay), "loan_amount": r2(loan), "first_year_cost": r2(first_year_cost),
            "first_year_rent": r2(rent * 12), "home_value": last["home_value"], "horizon": horizon,
        },
        "sentence": "After {horizon} years buying leaves you {buy_worth} and renting {rent_worth}.",
        "schedule": rows,
    }


# ------------------------------------------------------------------ 9. budget 50/30/20 (version 1.4)

def budget(data):
    income = number(data, "income", "Monthly take-home pay", 1, MAX_MONEY)
    needs = number(data, "needs", "Needs", 0, MAX_MONEY, default=0)
    wants = number(data, "wants", "Wants", 0, MAX_MONEY, default=0)
    savings = number(data, "savings", "Savings and extra debt payments", 0, MAX_MONEY, default=0)
    spent = needs + wants + savings
    left = income - spent
    rows = []
    for key, label, amount, target in (("needs", "Needs", needs, 50), ("wants", "Wants", wants, 30),
                                       ("savings", "Savings and debt", savings, 20)):
        rows.append({"part": label, "amount": r2(amount), "share": r2(amount / income * 100), "target": target,
                     "ideal": r2(income * target / 100), "difference": r2(amount - income * target / 100)})
    if left < 0:
        verdict = "over"
    elif needs / income > 0.5:
        verdict = "needs_high"
    elif savings / income < 0.2:
        verdict = "save_more"
    else:
        verdict = "good"
    return {
        "summary": {"income": r2(income), "needs_pct": rows[0]["share"], "wants_pct": rows[1]["share"],
                    "savings_pct": rows[2]["share"], "left_over": r2(left), "spent": r2(spent),
                    "ideal_needs": rows[0]["ideal"], "ideal_wants": rows[1]["ideal"], "ideal_savings": rows[2]["ideal"],
                    "verdict": verdict, "savings_year": r2(savings * 12)},
        "sentence": "Of {income} you spend {needs_pct} % on needs, {wants_pct} % on wants and save {savings_pct} %.",
        "schedule": rows,
    }


# ------------------------------------------------------------------ 10. VAT / GST (version 1.4)

def vat(data):
    amount = number(data, "amount", "Amount", 0, MAX_MONEY)
    rate = number(data, "rate", "VAT rate", 0, 100)
    mode = choice(data, "mode", "Mode", ("add", "remove"), "add")
    qty = number(data, "quantity", "Quantity", 1, 1e6, default=1, integer=True)
    if mode == "add":
        net = amount
        tax = amount * rate / 100
    else:
        net = amount / (1 + rate / 100)
        tax = amount - net
    rows = [{"rate": r, "net": r2(net), "vat": r2(net * r / 100), "gross": r2(net * (1 + r / 100))}
            for r in sorted({0, 5, 7.5, 16, 18, 20, 22, rate})]
    return {
        "summary": {"net_price": r2(net), "vat": r2(tax), "gross_price": r2(net + tax), "rate": rate, "mode": mode,
                    "quantity": qty, "net_total": r2(net * qty), "vat_total": r2(tax * qty), "gross_total": r2((net + tax) * qty)},
        "sentence": "Without VAT {net_price} + VAT {vat} = {gross_price}.",
        "schedule": rows,
    }


CALCULATORS = {
    "investment": investment,
    "bond": bond,
    "loan": loan,
    "savings-goal": savings_goal,
    "retirement": retirement,
    "inflation": inflation,
    "debt-payoff": debt_payoff,
    "rent-vs-buy": rent_vs_buy,
    "budget": budget,
    "vat": vat,
}

# the numbers that are better when they are smaller (used by compare())
LOWER_IS_BETTER = {"monthly_payment", "monthly_total", "total_interest", "total_paid", "fee", "total_cost", "apr",
                   "interest_share", "payoff_months", "monthly_saving", "weekly_saving", "total_deposits", "months",
                   "tax", "gap", "extra_monthly", "loss", "loss_percent", "income_ratio"}
COMPARABLE = ("investment", "bond", "loan", "savings-goal", "retirement", "rent-vs-buy")


def compare(kind, a, b):
    """Two plans of the same calculator side by side: both results and, for every number, which plan wins."""
    if kind not in COMPARABLE:
        raise KeyError(kind)
    results = {}
    for side, data in (("a", a), ("b", b)):
        try:
            results[side] = CALCULATORS[kind]({**(data or {}), "_compare": "1"})
        except CalcError as e:
            raise CalcError(f"{side}:{e.field}", e.message)
    rows = []
    for key, va in results["a"]["summary"].items():
        vb = results["b"]["summary"].get(key)
        if not isinstance(va, (int, float)) or isinstance(va, bool) or not isinstance(vb, (int, float)) or isinstance(vb, bool):
            continue
        better = None
        if va != vb:
            lower = key in LOWER_IS_BETTER
            better = "a" if (va < vb) == lower else "b"
        rows.append({"key": key, "a": va, "b": vb, "diff": r2(vb - va), "better": better})
    return {"a": results["a"]["summary"], "b": results["b"]["summary"], "rows": rows}


def calculate(kind, data):
    if kind not in CALCULATORS:
        raise KeyError(kind)
    return CALCULATORS[kind](data)
