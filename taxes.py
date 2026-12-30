"""
taxes.py - income tax calculators for Rwanda, Russia, Kenya, Uganda, India, Tanzania and Nigeria (versions 1.2-4).

The tax tables are NOT written in the code: they live in the database (table tax_tables) and the site
editor changes them in the back office when the law changes. This file only does the maths:

    progressive tax - every rate applies only to the part of the income inside its band
    contributions   - a percentage of the gross salary paid by the employee and by the employer
    net -> gross    - "I want to receive X, what gross salary is that?" is found by bisection

Example (Rwanda, monthly bands 0 % to 60,000, 10 % to 100,000, 20 % to 200,000, 30 % above):
    gross 300,000 -> 0 + 40,000 x 10 % + 100,000 x 20 % + 100,000 x 30 % = 54,000 PAYE

Version 1.4 adds:
    allowances      cash allowances (taxed, but no pension is paid on them)
    benefits        benefits in kind such as a car or housing; the part above "benefits_free" is taxed
    rent relief     Nigeria: 20 % of the rent paid, at most NGN 500,000 a year
    own deductions  India old regime: 80C, 80D, HRA ... typed by the person (optional upper limit)
    surcharge       India: an extra % of the tax above 50 lakh, 1 crore ... with marginal relief
"""

from datetime import datetime, timedelta, timezone
from calculators import CalcError, choice, number, r2

# Presidential Order 086/01 of 12 December 2024, articles 1 and 2.
# Future steps are subject to review, not a forecast of other payroll rules.
RW_PENSION_SOURCE = "https://www.minijust.gov.rw/index.php?eID=dumpFile&f=112028&t=f&token=724ff6ab97acd76df79957470a21cd370d1f1632#page=4"
RW_PENSION_RATES = {"2025": 6, "2026": 6, "2027": 7, "2028": 8, "2029": 9, "2030": 10}

def rw_current_year():
    return str(datetime.now(timezone(timedelta(hours=2))).year)

def rw_payroll_year(data):
    year = str(data.get("payroll_year") or "current")
    if year == "current":
        year = rw_current_year()
    if year not in RW_PENSION_RATES:
        raise CalcError("payroll_year", "Choose a payroll year from 2025 to 2030.")
    return year

def rw_pension_schedule(table):
    # Apply the published schedule only to the original 6/6 pension row.
    # Preserve any editor-managed rate or other contribution and its history.
    if table.get("currency") != "RWF" or table.get("country", "RW") != "RW":
        return None
    if table.get("valid_from", "") >= "2027-01-01":
        return None
    if sum(row[:3] == ["RSSB pension", 6, 6] for row in table["contributions"]) != 1:
        return None
    return {"rates": RW_PENSION_RATES.copy(), "source": RW_PENSION_SOURCE}

def rw_table_for_year(data, table):
    year = rw_payroll_year(data)
    # An updated admin table cannot safely stand in for older years.
    if table.get("valid_from", "")[:4] > year:
        raise CalcError("payroll_year", "No verified tax table is available for this payroll year.")
    schedule = rw_pension_schedule(table)
    if not schedule:
        return table, {"payroll_year": year, "pension_editor_managed": True}
    rate = schedule["rates"][year]
    rows = [list(row) for row in table["contributions"]]
    for row in rows:
        if row[:3] == ["RSSB pension", 6, 6]:
            row[1:3] = [rate, rate]
    return dict(table, contributions=rows), {
        "payroll_year": year, "pension_rate": rate,
        "pension_valid_from": ("2025" if year == "2026" else year) + "-01-01",
        "pension_source": schedule["source"]}

MAX = 1e12


def progressive(income, bands):
    """(tax, [{from, to, rate, taxed, tax}]) for one period."""
    tax, rows, lower = 0.0, [], 0.0
    for upper, rate in bands:
        top = income if upper is None else min(income, upper)
        part = max(0.0, top - lower)
        rows.append({"from": lower, "to": upper, "rate": rate, "taxed": r2(part), "tax": r2(part * rate / 100)})
        tax += part * rate / 100
        if upper is None or income <= upper:
            break
        lower = upper
    return tax, rows


def marginal_rate(income, bands):
    for upper, rate in bands:
        if upper is None or income <= upper:
            return rate
    return bands[-1][1]


def _surcharge_rate(taxable, steps):
    rate = 0.0
    for limit, r in steps or []:
        if taxable > limit:
            rate = r
    return rate


def _tax_on(taxable, table):
    """Tax of one taxable income in the period of the table: bands, rebate, surcharge (before relief and cess)."""
    rules = table.get("rules") or {}
    tax, rows = progressive(taxable, table["bands"])
    rebate = 0.0
    limit = rules.get("rebate_limit")
    if limit:
        if taxable <= limit:
            rebate = tax
        elif rules.get("marginal_relief") and tax > taxable - limit:
            rebate = tax - (taxable - limit)                       # the tax never takes more than the income above the limit
    tax -= rebate
    surcharge = 0.0
    steps = rules.get("surcharge") or []
    rate = _surcharge_rate(taxable, steps)
    if rate:
        surcharge = tax * rate / 100
        threshold = max(l for l, r in steps if taxable > l)
        at_t, _, _, s_t = _tax_on(threshold, table)                # marginal relief: the extra tax and surcharge over
        over = (tax + surcharge) - (at_t + s_t)                    # the threshold is never more than the extra income
        if over > taxable - threshold:
            surcharge -= over - (taxable - threshold)
            surcharge = max(0.0, surcharge)
    return tax, rows, rebate, surcharge


def _one(gross, table, per_year, extra_in=None):
    """Everything for one gross amount. per_year = how many tax periods the amount covers in a year (12 or 1).

    Version 1.3 adds the rules of more countries:
      contributions [name, employee %, employer %, highest amount a table period, taken off before tax]
      rules: relief (off the tax), deduction (off the income), rebate_limit + marginal_relief, cess % (on the tax)
    Version 1.4: allowances, benefits in kind, rent relief, own deductions and the surcharge (see the top of the file).
    """
    rules = table.get("rules") or {}
    x = extra_in or {}
    if table["period"] == "year" and per_year == 12:          # monthly salary, yearly tax table (Russia, India)
        k = 12
    elif table["period"] == "month" and per_year == 1:        # yearly salary, monthly tax table (Rwanda, Kenya)
        k = 1 / 12
    else:
        k = 1
    employee, employer, before_tax = [], [], 0.0
    for row in table["contributions"]:
        name, a, b = row[0], row[1], row[2]
        cap = row[3] if len(row) > 3 else None
        before = row[4] if len(row) > 4 else False
        cap_here = None if cap is None else cap / k                 # the highest amount in the period of the salary
        e, r = gross * a / 100, gross * b / 100
        if cap_here is not None:
            e, r = min(e, cap_here), min(r, cap_here)
        employee.append((name, e))
        employer.append((name, r))
        if before:
            before_tax += e
    allowances = float(x.get("allowances", 0) or 0)
    benefits = float(x.get("benefits", 0) or 0)
    free = float(rules.get("benefits_free", 0) or 0) / k          # the tax-free part of benefits in the salary period
    benefits_taxed = max(0.0, benefits - free)
    income = (gross + allowances + benefits_taxed) * k            # in the period of the tax table
    deduction = min(income, float(rules.get("deduction", 0) or 0))
    rent_relief = 0.0
    if rules.get("rent_relief_pct"):
        rent_relief = float(x.get("rent", 0) or 0) * k * float(rules["rent_relief_pct"]) / 100
        if rules.get("rent_relief_cap"):
            rent_relief = min(rent_relief, float(rules["rent_relief_cap"]))
    own = float(x.get("own_deductions", 0) or 0) * k if rules.get("own_allowed") else 0.0
    if rules.get("deduction_cap") not in (None, ""):
        own = min(own, float(rules["deduction_cap"]))
    taxable = max(0.0, income - before_tax * k - deduction - rent_relief - own)
    tax_t, rows, rebate, surcharge = _tax_on(taxable, table)
    tax_t += surcharge
    relief = min(tax_t, float(rules.get("relief", 0) or 0))
    tax_t -= relief
    cess = tax_t * float(rules.get("cess", 0) or 0) / 100
    tax_t += cess
    tax = tax_t / k
    net = gross + allowances - tax - sum(v for _, v in employee)
    extra = {"taxable": taxable / k, "deduction": deduction / k, "before_tax": before_tax, "relief": relief / k,
             "rebate": rebate / k, "cess": cess / k, "surcharge": surcharge / k, "rent_relief": rent_relief / k,
             "own_deductions": own / k, "allowances": allowances, "benefits_taxed": benefits_taxed, "benefits": benefits}
    return tax, rows, employee, employer, net, extra


def income_tax(data, table):
    """data: amount, amount_type (gross / net), period (month / year);
    version 1.4 (all optional): allowances, benefits, rent, own_deductions - in the same period as the salary."""
    pension_meta = {}
    if table.get("country") == "RW" or (not table.get("country") and table.get("currency") == "RWF"):
        table, pension_meta = rw_table_for_year(data, table)
    amount = number(data, "amount", "Salary", 0, MAX)
    kind = choice(data, "amount_type", "Amount type", ("gross", "net"), "gross")
    period = choice(data, "period", "Period", ("month", "year"), table["period"])
    per_year = 12 if period == "month" else 1
    x = {"allowances": number(data, "allowances", "Allowances", 0, MAX, default=0),
         "benefits": number(data, "benefits", "Benefits in kind", 0, MAX, default=0),
         "rent": number(data, "rent", "Rent you pay", 0, MAX, default=0),
         "own_deductions": number(data, "own_deductions", "Your deductions", 0, MAX, default=0)}
    if kind == "net":                                           # find the gross salary that gives this net
        lo, hi = 0.0, amount * 3 + 1
        for _ in range(200):
            mid = (lo + hi) / 2
            if _one(mid, table, per_year, x)[4] < amount:
                lo = mid
            else:
                hi = mid
        gross = round(hi, 2)
    else:
        gross = amount
    tax, rows, employee, employer, net, extra = _one(gross, table, per_year, x)
    yearly = 12 if period == "month" else 1
    k = 12 if table["period"] == "year" and period == "month" else 1 / 12 if table["period"] == "month" and period == "year" else 1
    band_income = extra["taxable"] * k
    contributions = [{"name": n, "employee": r2(e), "employer": r2(er), "before_tax": bool(row[4]) if len(row) > 4 else False}
                     for (n, e), (_, er), row in zip(employee, employer, table["contributions"])]
    return {
        "summary": {
            "gross": r2(gross), "tax": r2(tax), "net": r2(net),
            "employee_contributions": r2(sum(v for _, v in employee)),
            "employer_contributions": r2(sum(v for _, v in employer)),
            "employer_cost": r2(gross + sum(v for _, v in employer)),
            "effective_rate": r2(tax / (gross + extra["allowances"] + extra["benefits"]) * 100) if gross else 0,
            "marginal_rate": marginal_rate(band_income, table["bands"]),
            "net_year": r2(net * yearly), "tax_year": r2(tax * yearly), "gross_year": r2(gross * yearly),
            "period": period,
            **({"payroll_year": int(pension_meta["payroll_year"])} if pension_meta else {}),
            **used_rules(table, extra),
        },
        "sentence": "From a gross salary of {gross} you pay {tax} income tax and receive {net}.",
        "schedule": rows,
        "contributions": contributions,
        "table": {"name": table["name"], "valid_from": table["valid_from"], "source": table["source"],
                  "period": table["period"], "currency": table["currency"], "rules": table.get("rules") or {}, **pension_meta},
    }


def used_rules(table, extra):
    """Only the lines this country's table uses: Kenya shows its relief, India its deduction, rebate and cess,
    Rwanda none of them (a row of zeros would only confuse)."""
    rules = table.get("rules") or {}
    before = any(len(c) > 4 and c[4] for c in table.get("contributions", []))
    out = {}
    if before or rules.get("deduction"):
        out["taxable"] = r2(extra["taxable"])
    if rules.get("deduction"):
        out["deduction"] = r2(extra["deduction"])
    if before:
        out["before_tax"] = r2(extra["before_tax"])
    if rules.get("relief"):
        out["relief"] = r2(extra["relief"])
    if rules.get("rebate_limit"):
        out["rebate"] = r2(extra["rebate"])
    if rules.get("cess"):
        out["cess"] = r2(extra["cess"])
    if rules.get("surcharge"):
        out["surcharge"] = r2(extra["surcharge"])
    if extra.get("allowances"):
        out["allowances"] = r2(extra["allowances"])
    if extra.get("benefits"):
        out["benefits_taxed"] = r2(extra["benefits_taxed"])
        out["taxable"] = r2(extra["taxable"])
    if rules.get("rent_relief_pct"):
        out["rent_relief"] = r2(extra["rent_relief"])
        out["taxable"] = r2(extra["taxable"])
    if extra.get("own_deductions"):
        out["own_deductions"] = r2(extra["own_deductions"])
        out["taxable"] = r2(extra["taxable"])
    return out
