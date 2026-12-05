"""
tracking.py - goal tracking (CalcWise version 1.5).

A saved plan says how much money should be put aside every month. The person types what he really put aside (and,
if he wants, the real balance of the account). This module compares the two month by month and answers:
ahead, on track or behind, by how much, and how much a month is needed from now on to still reach the planned end.

Plans that can be tracked: savings goal, investment and retirement (all three grow with deposits and interest).
"""

from datetime import date

import calculators

KINDS = ("savings-goal", "investment", "retirement")
TOLERANCE = 0.02            # within 2 % of the plan = on track


def _num(d, field, default=0.0):
    return calculators.number(d, field, field, default=default)


def _monthly_rate(kind, d):
    rate = _num(d, "return_before" if kind == "retirement" else "rate") / 100
    if kind == "investment" and d.get("interest_type", "compound") == "compound":
        n = {"annually": 1, "semi-annually": 2, "quarterly": 4, "monthly": 12, "daily": 365}.get(d.get("compounding", "annually"), 1)
        return (1 + rate / n) ** (n / 12) - 1
    return rate / 12


def plan_of(kind, inputs):
    """{start, monthly, rate, months, goal} of a saved plan, or None when it cannot be tracked."""
    if kind not in KINDS:
        return None
    d = dict(inputs or {})
    try:
        if kind == "savings-goal":
            res = calculators.calculate(kind, dict(d))
            return {"start": _num(d, "current"), "monthly": float(res["summary"]["monthly_saving"]),
                    "rate": _monthly_rate(kind, d), "months": int(res["summary"]["months"]), "goal": _num(d, "target")}
        if kind == "investment":
            return {"start": _num(d, "principal"), "monthly": _num(d, "monthly_deposit"),
                    "rate": _monthly_rate(kind, d), "months": int(_num(d, "years", 1)) * 12, "goal": None}
        age, retire = int(_num(d, "age")), int(_num(d, "retire_age"))
        return {"start": _num(d, "savings"), "monthly": _num(d, "monthly"),
                "rate": _monthly_rate(kind, d), "months": max(1, (retire - age) * 12), "goal": None}
    except (calculators.CalcError, KeyError, TypeError, ValueError):
        return None


def grow(balance, monthly, i, months):
    """The balance after `months` months with interest i a month and a deposit at the end of every month."""
    for _ in range(months):
        balance = balance * (1 + i) + monthly
    return balance


def month_add(ym, k):
    y, m = int(ym[:4]), int(ym[5:7]) - 1 + k
    return f"{y + m // 12:04d}-{m % 12 + 1:02d}"


def months_between(a, b):
    return (int(b[:4]) - int(a[:4])) * 12 + int(b[5:7]) - int(a[5:7])


def progress(plan, start, entries, today=None):
    """Month by month: planned balance, real deposit, real balance; and a summary with the status.

    A month without an entry counts as 0 put aside. When the person gave the real balance of a month, that balance is
    used from then on (it also includes interest the bank really paid)."""
    today = today or date.today()
    this = today.strftime("%Y-%m")
    last = max([this] + [e["month"] for e in entries]) if entries else this
    n = min(months_between(start, last) + 1, plan["months"])
    by_month = {e["month"]: e for e in entries}
    i, rows = plan["rate"], []
    planned = actual = plan["start"]
    put_in = planned_in = 0.0
    for k in range(max(n, 0)):
        ym = month_add(start, k)
        planned = planned * (1 + i) + plan["monthly"]
        e = by_month.get(ym)
        dep = float(e["deposit"]) if e else 0.0
        actual = actual * (1 + i) + dep
        if e and e.get("balance") is not None:
            actual = float(e["balance"])
        put_in += dep
        planned_in += plan["monthly"]
        rows.append({"month": ym, "planned_deposit": round(plan["monthly"], 2), "deposit": round(dep, 2) if e else None,
                     "planned_balance": round(planned, 2), "balance": round(actual, 2), "given": bool(e and e.get("balance") is not None)})
    left = plan["months"] - len(rows)
    final_plan = grow(plan["start"], plan["monthly"], i, plan["months"])
    final_now = grow(actual, plan["monthly"], i, left)            # if he keeps the planned deposit from now on
    if left <= 0:
        need = 0.0
    else:
        grown = actual * (1 + i) ** left
        need = max(0.0, (final_plan - grown) * i / ((1 + i) ** left - 1) if i else (final_plan - grown) / left)
    diff = actual - planned if rows else 0.0
    base = max(abs(planned), 1.0)
    status = "on_track" if abs(diff) <= TOLERANCE * base else ("ahead" if diff > 0 else "behind")
    return {"rows": rows, "summary": {
        "months_done": len(rows), "months_left": max(left, 0), "planned_balance": round(planned, 2) if rows else plan["start"],
        "balance": round(actual, 2), "difference": round(diff, 2), "put_in": round(put_in, 2), "planned_in": round(planned_in, 2),
        "status": status, "final_plan": round(final_plan, 2), "final_now": round(final_now, 2),
        "monthly_plan": round(plan["monthly"], 2), "monthly_needed": round(need, 2), "goal": plan["goal"],
        "end_month": month_add(start, plan["months"] - 1)}}


def reminder_text(name, s, currency, link, tr=lambda t: t):
    """The monthly e-mail. tr() translates a sentence; {0} and {1} are filled in after the translation."""
    money = lambda v: f"{v:,.0f} {currency}"
    fill = lambda text, *a: [text := text.replace("{" + str(k) + "}", str(v)) for k, v in enumerate(a)] and text
    lines = [fill(tr("Your plan \"{0}\":"), name), ""]
    if s["status"] == "ahead":
        lines.append(fill(tr("You are ahead of your plan by {0}. Well done!"), money(s["difference"])))
    elif s["status"] == "behind":
        lines.append(fill(tr("You are behind your plan by {0}."), money(-s["difference"])))
        lines.append(fill(tr("To still reach the planned end, put aside {0} a month from now on."), money(s["monthly_needed"])))
    else:
        lines.append(tr("You are on track. Keep going!"))
    lines += ["", fill(tr("Planned so far: {0}. You have: {1}."), money(s["planned_balance"]), money(s["balance"])),
              fill(tr("Add what you put aside this month: {0}"), link)]
    return "\n".join(lines)


def chart_svg(rows, width=640, height=220):
    """A small line chart (SVG): the planned balance (dashed) and the real balance. Only numbers go into it."""
    if not rows:
        return ""
    top = max(max(r["planned_balance"], r["balance"]) for r in rows) or 1.0
    n = max(len(rows) - 1, 1)
    pad = 8

    def pts(key):
        return " ".join(f"{pad + k * (width - 2 * pad) / n:.1f},{height - pad - r[key] / top * (height - 2 * pad):.1f}"
                        for k, r in enumerate(rows))
    return (f'<svg viewBox="0 0 {width} {height}" class="track-chart" role="img" aria-label="Plan and real balance">'
            f'<polyline points="{pts("planned_balance")}" fill="none" stroke="#94a3b8" stroke-width="2" stroke-dasharray="6 5"/>'
            f'<polyline points="{pts("balance")}" fill="none" stroke="var(--accent)" stroke-width="3"/></svg>')
