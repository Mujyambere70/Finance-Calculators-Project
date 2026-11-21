"""
taxes.py - income tax calculators for Rwanda and Russia (version 2).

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
    """Everything for one gross amount. per_year = how many tax periods the amount covers in a year."""
    period_income = gross
    if table["period"] == "year" and per_year == 12:            # monthly salary, yearly tax table (Russia)
        tax_year, rows = progressive(gross * 12, table["bands"])
        tax = tax_year / 12
    elif table["period"] == "month" and per_year == 1:          # yearly salary, monthly tax table (Rwanda)
        tax_month, rows = progressive(gross / 12, table["bands"])
        tax = tax_month * 12
    else:
        tax, rows = progressive(period_income, table["bands"])
    employee = [(n, gross * a / 100) for n, a, _ in table["contributions"]]
    employer = [(n, gross * b / 100) for n, _, b in table["contributions"]]
    net = gross - tax - sum(v for _, v in employee)
    return tax, rows, employee, employer, net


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
    tax, rows, employee, employer, net = _one(gross, table, per_year)
    yearly = 12 if period == "month" else 1
    band_income = gross * 12 if table["period"] == "year" and period == "month" else \
        gross / 12 if table["period"] == "month" and period == "year" else gross
    contributions = [{"name": n, "employee": r2(e), "employer": r2(er)}
                     for (n, e), (_, er) in zip(employee, employer)]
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
        },
        "sentence": "From a gross salary of {gross} you pay {tax} income tax and receive {net}.",
        "schedule": rows,
        "contributions": contributions,
        "table": {"name": table["name"], "valid_from": table["valid_from"], "source": table["source"],
                  "period": table["period"], "currency": table["currency"]},
    }
