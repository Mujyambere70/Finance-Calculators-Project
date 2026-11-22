"""
forms.py - what each calculator asks for (labels, defaults, help text) and the explanations
shown under it. The page is built from this, so adding a field means changing only this file.
"""

from currencies import CURRENCY_LIST, REGION_ORDER

# grouped by region for the currency menus: {region: [currency, ...]}
CURRENCY_GROUPS = {r: [c for c in CURRENCY_LIST if c["region"] == r] for r in REGION_ORDER}
CURRENCY_GROUPS = {r: sorted(cs, key=lambda c: c["code"]) for r, cs in CURRENCY_GROUPS.items() if cs}
CURRENCY_GROUPS["North America & Caribbean"].sort(key=lambda c: c["code"] != "USD")     # USD first
CURRENCY_GROUPS["Europe"].sort(key=lambda c: c["code"] not in ("EUR", "GBP"))
CURRENCIES = {c["code"]: f'{c["name"]} ({c["symbol"]})' for c in CURRENCY_LIST}
CURRENCY_LOCALES = {c["code"]: c["locale"] for c in CURRENCY_LIST}
CURRENCY_INFO = {c["code"]: c for c in CURRENCY_LIST}

COMPOUNDING = [("annually", "Once a year"), ("semi-annually", "Twice a year"), ("quarterly", "Every quarter"),
               ("monthly", "Every month"), ("daily", "Every day")]


def money(name, label, default, help="", required=True):
    return {"name": name, "label": label, "type": "money", "default": default, "help": help, "required": required}


def percent(name, label, default, help="", step="0.05"):
    return {"name": name, "label": label, "type": "percent", "default": default, "help": help, "step": step}


CALCS = {
    "investment": {
        "title": "Investment calculator",
        "short": "Investment",
        "icon": "📈",
        "color": "#10b981",
        "tagline": "How much will my money grow with simple or compound interest?",
        "fields": [
            money("principal", "Initial deposit", 100000, "Money you invest today."),
            money("monthly_deposit", "Monthly deposit", 5000, "Added at the end of every month. 0 = none.", False),
            percent("rate", "Interest rate (per year)", 8),
            {"name": "years", "label": "Number of years", "type": "number", "default": 10, "min": 1, "max": 100,
             "step": "1", "suffix": "years"},
            {"name": "interest_type", "label": "Interest type", "type": "segmented", "default": "compound",
             "options": [("compound", "Compound"), ("simple", "Simple")]},
            {"name": "compounding", "label": "Interest is added", "type": "select", "default": "annually",
             "options": COMPOUNDING, "show_if": "interest_type=compound"},
            percent("inflation", "Inflation (optional)", 5, "Shows what the money will be worth in today's prices."),
            percent("tax_rate", "Tax on the interest (optional)", 0, "For example 15 % on bank interest. Paid once at the end.", "1"),
            percent("volatility", "Ups and downs per year (optional)", 0,
                    "0 = a fixed rate (a bank deposit). Shares often move 15-20 % a year; then you see a range.", "1"),
            {"name": "model", "label": "Kind of ups and downs", "type": "select", "default": "normal", "show_if": "interest_type=compound",
             "options": [("normal", "Normal (bell curve)"), ("fat", "Fat tails (more crashes and jumps)")],
             "help": "Real markets have more big falls than a bell curve. 'Fat tails' plays them more often."},
        ],
        "explain": [
            ("Simple interest", "Interest is paid only on the money you put in: <code>A = P × (1 + r × t)</code>."),
            ("Compound interest", "Interest also earns interest: <code>A = P × (1 + r/n)<sup>n×t</sup></code>, "
                                  "where <i>n</i> is how often interest is added in a year."),
            ("Real value", "Prices grow every year (inflation). The real value shows what your money can buy "
                           "in today's prices."),
            ("Range of outcomes", "Real investments go up and down. With ups and downs above 0, CalcWise plays 1,000 "
                                  "possible futures and shows a bad case (10 % of futures are worse), the middle and a good "
                                  "case (10 % are better)."),
        ],
    },
    "bond": {
        "title": "Home loan (bond) calculator",
        "short": "Home loan",
        "icon": "🏠",
        "color": "#3b82f6",
        "tagline": "What is my monthly repayment and how much interest will I pay?",
        "fields": [
            money("price", "House price", 5000000),
            money("deposit", "Deposit (down payment)", 1000000, "Banks usually want 10-20 % of the price.", False),
            percent("rate", "Interest rate (per year)", 8.5),
            {"name": "term", "label": "Repayment period", "type": "number", "default": 20, "min": 1, "max": 600,
             "step": "1", "unit_field": "term_unit"},
            {"name": "term_unit", "label": "Unit", "type": "hidden", "default": "years"},
            money("extra", "Extra payment every month", 0, "Pay a little more to finish early and save interest.", False),
            {"name": "start", "label": "First payment", "type": "month", "default": ""},
            money("property_tax", "Property tax per year", 0, "Optional - adds to your monthly cost.", False),
            money("insurance", "Home insurance per year", 0, "Optional.", False),
            money("income", "Your monthly income (after tax)", 0, "Optional - we check if the loan is affordable.", False),
        ],
        "explain": [
            ("Monthly repayment", "<code>x = (i × P) / (1 − (1 + i)<sup>−n</sup>)</code> where <i>P</i> is the "
                                  "loan, <i>i</i> the monthly rate (yearly rate ÷ 12) and <i>n</i> the number of months."),
            ("Affordability", "A common rule: keep the total monthly home cost below <b>28 %</b> of your income. "
                              "Up to 36 % is a stretch, above that is risky."),
            ("Extra payments", "Every extra payment reduces the loan balance directly, so the next interest "
                               "is smaller and the loan ends earlier."),
        ],
    },
    "loan": {
        "title": "Personal & car loan (EMI) calculator",
        "short": "Loan / EMI",
        "icon": "🚗",
        "color": "#f59e0b",
        "tagline": "What is my EMI and what does the loan really cost with fees?",
        "fields": [
            money("amount", "Loan amount", 500000),
            percent("rate", "Interest rate (per year)", 11.5),
            {"name": "months", "label": "Loan period", "type": "number", "default": 48, "min": 1, "max": 480,
             "step": "1", "suffix": "months", "presets": [12, 24, 36, 48, 60, 84]},
            percent("fee", "Processing fee", 1.5, "Charged once, usually 0.5-3 % of the loan.", "0.1"),
        ],
        "explain": [
            ("EMI", "Equated Monthly Instalment - the same amount every month. Early EMIs are mostly interest, "
                    "later ones mostly repay the loan."),
            ("APR", "The Annual Percentage Rate includes the processing fee, because you receive less money "
                    "but repay the full loan. Compare loans by APR, not by the advertised rate."),
        ],
    },
    "savings-goal": {
        "title": "Savings goal calculator",
        "short": "Savings goal",
        "icon": "🎯",
        "color": "#8b5cf6",
        "tagline": "How much must I save every month to reach my goal?",
        "fields": [
            money("target", "Goal amount", 300000, "e.g. a laptop, a car, a wedding, university fees."),
            money("current", "Money you already have", 20000, "", False),
            {"name": "years", "label": "Time to reach the goal", "type": "number", "default": 2, "min": 0.25,
             "max": 60, "step": "0.25", "suffix": "years"},
            percent("rate", "Interest on savings (per year)", 6),
        ],
        "explain": [
            ("Formula", "<code>Monthly = (Goal − Now × (1+i)<sup>n</sup>) × i / ((1+i)<sup>n</sup> − 1)</code>"),
            ("Tip", "Set up an automatic transfer on salary day - saving first is easier than saving what is left."),
        ],
    },
    "retirement": {
        "title": "Retirement planner",
        "short": "Retirement",
        "icon": "🌴",
        "color": "#ef4444",
        "tagline": "Will my savings be enough when I stop working?",
        "fields": [
            {"name": "age", "label": "Current age", "type": "number", "default": 26, "min": 15, "max": 90, "step": "1", "suffix": "years"},
            {"name": "retire_age", "label": "Retirement age", "type": "number", "default": 60, "min": 30, "max": 100, "step": "1", "suffix": "years"},
            {"name": "life_expectancy", "label": "Plan money until age", "type": "number", "default": 85, "min": 50, "max": 120, "step": "1", "suffix": "years"},
            money("savings", "Savings today", 100000, "", False),
            money("monthly", "Monthly contribution", 10000, "", False),
            percent("return_before", "Return before retirement", 10, "Stocks / mutual funds: often 8-12 %."),
            percent("return_after", "Return after retirement", 6, "Safer investments: often 5-7 %."),
            percent("inflation", "Inflation", 5),
            money("income_wanted", "Monthly income you want (today's money)", 50000, "", False),
        ],
        "explain": [
            ("How it works", "First your savings grow until retirement. Then you take the same amount every "
                             "month until the plan age, while the rest keeps earning the after-retirement return."),
            ("Inflation", "The income you want is in today's money. With inflation it will need to be "
                          "much larger in the future - the planner includes this."),
        ],
    },
    "inflation": {
        "title": "Inflation calculator",
        "short": "Inflation",
        "icon": "🛒",
        "color": "#0ea5e9",
        "tagline": "What will a price be in the future, and what will my money still buy?",
        "fields": [
            money("amount", "Price or amount today", 100000),
            percent("rate", "Inflation per year", 5, "Rwanda, Russia and Kenya: often 4-9 % a year."),
            {"name": "years", "label": "Number of years", "type": "number", "default": 10, "min": 1, "max": 100,
             "step": "1", "suffix": "years"},
        ],
        "explain": [
            ("Future price", "<code>Price = Today × (1 + inflation)<sup>years</sup></code>"),
            ("Purchasing power", "<code>Buys = Amount ÷ (1 + inflation)<sup>years</sup></code> - money kept in a drawer loses value."),
            ("Rule of 70", "Prices double in about 70 ÷ inflation years (7 % → 10 years)."),
        ],
    },
    "tax-rw": {
        "title": "Rwanda salary tax (PAYE) calculator",
        "short": "Tax Rwanda",
        "icon": "🇷🇼",
        "color": "#0284c7",
        "tagline": "How much PAYE and pension do I pay, and what is my net salary?",
        "tax": "RW",
        "fields": [
            money("amount", "Salary", 500000, "Gross pay before tax, or the net pay you want (choose below)."),
            {"name": "amount_type", "label": "This amount is", "type": "segmented", "default": "gross",
             "options": [("gross", "Gross (before tax)"), ("net", "Net (I want to receive)")]},
            {"name": "period", "label": "Per", "type": "segmented", "default": "month",
             "options": [("month", "Month"), ("year", "Year")]},
        ],
        "explain": [
            ("Progressive bands", "Each rate applies only to the part of the salary inside its band, so a raise never "
                                  "lowers your net pay."),
            ("Pension", "RSSB pension is a share of the gross salary paid by you and the same again by the employer."),
            ("Net → gross", "Type the net salary you want; CalcWise finds the gross salary by trying values (bisection)."),
        ],
    },
    "tax-ru": {
        "title": "Russia income tax (NDFL) calculator",
        "short": "Tax Russia",
        "icon": "🇷🇺",
        "color": "#7c3aed",
        "tagline": "How much NDFL do I pay with the progressive scale, and what is my net income?",
        "tax": "RU",
        "fields": [
            money("amount", "Income", 150000, "Salary before tax, or the net amount you want (choose below)."),
            {"name": "amount_type", "label": "This amount is", "type": "segmented", "default": "gross",
             "options": [("gross", "Gross (before tax)"), ("net", "Net (I want to receive)")]},
            {"name": "period", "label": "Per", "type": "segmented", "default": "month",
             "options": [("month", "Month"), ("year", "Year")]},
        ],
        "explain": [
            ("Yearly scale", "NDFL bands are for the income of the whole year. A monthly salary is multiplied by 12, "
                             "and the yearly tax is shown per month."),
            ("Example", "6,000,000 a year: 2.4 M × 13 % + 2.6 M × 15 % + 1 M × 18 % = 882,000."),
        ],
    },
    "tax-ke": {
        "title": "Kenya salary tax (PAYE) calculator",
        "short": "Tax Kenya",
        "icon": "🇰🇪",
        "color": "#b91c1c",
        "tagline": "How much PAYE, NSSF, SHIF and housing levy do I pay, and what is my net salary?",
        "tax": "KE",
        "fields": [
            money("amount", "Salary", 100000, "Gross pay before tax, or the net pay you want (choose below)."),
            {"name": "amount_type", "label": "This amount is", "type": "segmented", "default": "gross",
             "options": [("gross", "Gross (before tax)"), ("net", "Net (I want to receive)")]},
            {"name": "period", "label": "Per", "type": "segmented", "default": "month",
             "options": [("month", "Month"), ("year", "Year")]},
        ],
        "explain": [
            ("Before tax", "NSSF, SHIF and the Affordable Housing Levy are taken off the salary first; PAYE is worked out on what is left."),
            ("Personal relief", "KES 2,400 a month is taken off the tax of every resident employee."),
            ("NSSF limit", "6 % of the salary, but at most KES 6,480 a month for you and the same for the employer (from February 2026)."),
        ],
    },
    "tax-ug": {
        "title": "Uganda salary tax (PAYE) calculator",
        "short": "Tax Uganda",
        "icon": "🇺🇬",
        "color": "#ca8a04",
        "tagline": "How much PAYE and NSSF do I pay under the 2026 rates, and what is my net salary?",
        "tax": "UG",
        "fields": [
            money("amount", "Salary", 1000000, "Gross pay before tax, or the net pay you want (choose below)."),
            {"name": "amount_type", "label": "This amount is", "type": "segmented", "default": "gross",
             "options": [("gross", "Gross (before tax)"), ("net", "Net (I want to receive)")]},
            {"name": "period", "label": "Per", "type": "segmented", "default": "month",
             "options": [("month", "Month"), ("year", "Year")]},
        ],
        "explain": [
            ("New bands from July 2026", "No tax up to UGX 335,000 a month, then 20 %, 25 % and 30 %; above UGX 10 million an extra 10 %."),
            ("NSSF", "5 % of the gross salary from you and 10 % from the employer; it does not lower the PAYE."),
            ("Example", "UGX 1,000,000: 15,000 + 18,750 + 30 % × 515,000 = 188,250 PAYE."),
        ],
    },
    "tax-in": {
        "title": "India income tax calculator (new regime)",
        "short": "Tax India",
        "icon": "🇮🇳",
        "color": "#ea580c",
        "tagline": "How much income tax and cess do I pay in the new regime, and what is my take-home pay?",
        "tax": "IN",
        "fields": [
            money("amount", "Salary", 1500000, "Gross pay before tax, or the net pay you want (choose below)."),
            {"name": "amount_type", "label": "This amount is", "type": "segmented", "default": "gross",
             "options": [("gross", "Gross (before tax)"), ("net", "Net (I want to receive)")]},
            {"name": "period", "label": "Per", "type": "segmented", "default": "year",
             "options": [("month", "Month"), ("year", "Year")]},
        ],
        "explain": [
            ("Standard deduction", "INR 75,000 of a salary is not taxed."),
            ("No tax up to 12 lakh", "If the taxable income is INR 12 lakh or less, the section 87A rebate removes the tax. Just above it, marginal relief keeps the tax below the extra income."),
            ("Cess", "4 % health and education cess is added to the tax."),
        ],
    },
}


EDITABLE_ATTRS = ("label", "help", "default")      # what the site editor may change for every field
CALC_ATTRS = ("title", "short", "tagline", "hidden")


def calcs_with(settings):
    """CALCS with the changes the site editor made in the back office (labels, help texts, defaults,
    titles, taglines, hidden calculators). Never changes the field names, so the maths stays the same."""
    import copy
    out = {}
    for kind, calc in CALCS.items():
        c = copy.deepcopy(calc)
        own = settings.get(kind, {})
        for attr in CALC_ATTRS:
            if own.get("", {}).get(attr):
                c[attr] = own[""][attr]
        c["hidden"] = own.get("", {}).get("hidden") == "1"
        for f in c["fields"]:
            for attr in EDITABLE_ATTRS:
                v = own.get(f["name"], {}).get(attr)
                if v not in (None, ""):
                    f[attr] = v
        out[kind] = c
    return out


# every number a calculator returns: (label, type)   m = money, % = percent, n = number, d = date, x = times
SUMMARY = {
    "final_value": ("Final value", "m"), "total_deposited": ("Total deposited", "m"),
    "total_interest": ("Total interest", "m"), "real_value": ("Worth in today's money", "m"),
    "effective_rate": ("Effective rate", "%"), "growth_multiple": ("Money multiplied by", "x"),
    "tax": ("Tax", "m"), "after_tax": ("After tax", "m"),
    "loan_amount": ("Loan amount", "m"), "deposit_percent": ("Deposit", "%"),
    "monthly_payment": ("Monthly repayment", "m"), "monthly_total": ("Total monthly cost", "m"),
    "total_paid": ("Total repaid", "m"), "months": ("Months", "n"), "payoff_months": ("Months to pay off", "n"),
    "payoff_date": ("Loan paid off", "d"), "interest_saved": ("Interest saved", "m"),
    "months_saved": ("Months saved", "n"), "income_ratio": ("Share of income", "%"),
    "fee": ("Processing fee", "m"), "total_cost": ("Interest and fees", "m"), "apr": ("Real rate (APR)", "%"),
    "interest_share": ("Interest share of repayments", "%"),
    "monthly_saving": ("Save every month", "m"), "weekly_saving": ("Per week", "m"),
    "total_deposits": ("Your total deposits", "m"), "interest_earned": ("Interest earned", "m"),
    "goal_date": ("Goal reached", "d"),
    "at_retirement": ("Savings at retirement", "m"), "monthly_income": ("Monthly income it can pay", "m"),
    "monthly_income_today": ("Monthly income in today's money", "m"), "needed_pot": ("Savings needed", "m"),
    "gap": ("Shortfall", "m"), "extra_monthly": ("Extra saving needed per month", "m"),
    "money_lasts_until": ("Money lasts until age", "n"), "years_saving": ("Years of saving", "n"),
    "years_retired": ("Years retired", "n"),
    "future_price": ("Future price", "m"), "purchasing_power": ("What the money will buy", "m"),
    "loss": ("Value lost", "m"), "loss_percent": ("Value lost", "%"), "total_rise": ("Prices rise by", "%"),
    "doubling_years": ("Prices double in (years)", "n"),
    "gross": ("Gross salary", "m"), "net": ("Net salary", "m"),
    "employee_contributions": ("Your contributions", "m"), "employer_contributions": ("Employer contributions", "m"),
    "employer_cost": ("Cost to the employer", "m"), "marginal_rate": ("Top rate (marginal)", "%"),
    "net_year": ("Net per year", "m"), "tax_year": ("Tax per year", "m"), "gross_year": ("Gross per year", "m"),
    "taxable": ("Taxable income", "m"), "deduction": ("Standard deduction", "m"), "before_tax": ("Taken off before tax", "m"),
    "relief": ("Personal relief", "m"), "rebate": ("Rebate (87A)", "m"), "cess": ("Cess", "m"),
}
