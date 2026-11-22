"""
taxes.py - income tax calculators for Rwanda, Russia, Kenya, Uganda and India (versions 2 and 3).

The tax tables are NOT written in the code: they live in the database (table tax_tables) and the site
editor changes them in the back office when the law changes. This file only does the maths:

    progressive tax - every rate applies only to the part of the income inside its band
    contributions   - a percentage of the gross salary paid by the employee and by the employer
    net -> gross    - "I want to receive X, what gross salary is that?" is found by bisection

Example (Rwanda, monthly bands 0 % to 60,000, 10 % to 100,000, 20 % to 200,000, 30 % above):
    gross 300,000 -> 0 + 40,000 x 10 % + 100,000 x 20 % + 100,000 x 30 % = 54,000 PAYE
"""

from calculators import choice, number, r2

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


def _one(gross, table, per_year):
    """Everything for one gross amount. per_year = how many tax periods the amount covers in a year (12 or 1).

    Version 3 adds the rules of more countries:
      contributions [name, employee %, employer %, highest amount a table period, taken off before tax]
      rules: relief (off the tax), deduction (off the income), rebate_limit + marginal_relief, cess % (on the tax)
    """
    rules = table.get("rules") or {}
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
    income = gross * k                                            # in the period of the tax table
    deduction = min(income, float(rules.get("deduction", 0) or 0))
    taxable = max(0.0, income - before_tax * k - deduction)
    tax_t, rows = progressive(taxable, table["bands"])
    rebate = 0.0
    limit = rules.get("rebate_limit")
    if limit:
        if taxable <= limit:
            rebate = tax_t
        elif rules.get("marginal_relief") and tax_t > taxable - limit:
            rebate = tax_t - (taxable - limit)                    # the tax never takes more than the income above the limit
    tax_t -= rebate
    relief = min(tax_t, float(rules.get("relief", 0) or 0))
    tax_t -= relief
    cess = tax_t * float(rules.get("cess", 0) or 0) / 100
    tax_t += cess
    tax = tax_t / k
    net = gross - tax - sum(v for _, v in employee)
    extra = {"taxable": taxable / k, "deduction": deduction / k, "before_tax": before_tax, "relief": relief / k,
             "rebate": rebate / k, "cess": cess / k}
    return tax, rows, employee, employer, net, extra


def income_tax(data, table):
    """data: amount, amount_type (gross / net), period (month / year)."""
    amount = number(data, "amount", "Salary", 0, MAX)
    kind = choice(data, "amount_type", "Amount type", ("gross", "net"), "gross")
    period = choice(data, "period", "Period", ("month", "year"), table["period"])
    per_year = 12 if period == "month" else 1
    if kind == "net":                                           # find the gross salary that gives this net
        lo, hi = amount, amount * 3 + 1
        for _ in range(200):
            mid = (lo + hi) / 2
            if _one(mid, table, per_year)[4] < amount:
                lo = mid
            else:
                hi = mid
        gross = round(hi, 2)
    else:
        gross = amount
    tax, rows, employee, employer, net, extra = _one(gross, table, per_year)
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
            "effective_rate": r2(tax / gross * 100) if gross else 0,
            "marginal_rate": marginal_rate(band_income, table["bands"]),
            "net_year": r2(net * yearly), "tax_year": r2(tax * yearly), "gross_year": r2(gross * yearly),
            "period": period,
            **used_rules(table, extra),
        },
        "sentence": "From a gross salary of {gross} you pay {tax} income tax and receive {net}.",
        "schedule": rows,
        "contributions": contributions,
        "table": {"name": table["name"], "valid_from": table["valid_from"], "source": table["source"],
                  "period": table["period"], "currency": table["currency"], "rules": table.get("rules") or {}},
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
    return out
