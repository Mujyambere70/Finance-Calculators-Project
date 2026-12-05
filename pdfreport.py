"""
pdfreport.py - a calculation as a PDF report (version 1.2).

Version 1.1 used the browser's "Print / PDF". Now the server makes a real A4 PDF with reportlab:
the inputs, the main numbers, the explanation and the schedule (yearly when it is long), in the chosen
currency and language. DejaVu fonts are included, so Russian and French letters print correctly.
"""

import io
import os
from datetime import datetime

from babel.numbers import format_currency, format_decimal
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from forms import CURRENCY_INFO, SUMMARY
from i18n import translate_text

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "fonts")
_fonts = False

SCHEDULE_COLS = {
    "investment": [("year", "Year", "n"), ("deposited", "Deposited", "m"), ("interest", "Interest", "m"),
                   ("balance", "Balance", "m"), ("real_value", "Today's money", "m")],
    "loan_yearly": [("year", "Year", "n"), ("paid", "Paid", "m"), ("principal", "Capital", "m"),
                    ("interest", "Interest", "m"), ("balance", "Balance left", "m")],
    "savings-goal": [("month", "Month", "n"), ("deposited", "Deposited", "m"), ("balance", "Savings", "m")],
    "retirement": [("age", "Age", "n"), ("phase", "Phase", "t"), ("balance", "Savings at year end", "m")],
    "inflation": [("year", "Year", "n"), ("price", "Price", "m"), ("buys", "What the money buys", "m")],
    "tax": [("from", "Band from", "m"), ("to", "Band to", "m"), ("rate", "Rate %", "n"), ("taxed", "Taxed", "m"), ("tax", "Tax", "m")],
    # version 1.4
    "debt-payoff": [("year", "Year", "n"), ("paid", "Paid", "m"), ("interest", "Interest", "m"), ("balance", "Debt left", "m")],
    "rent-vs-buy": [("year", "Year", "n"), ("home_value", "Home value", "m"), ("loan_left", "Loan left", "m"),
                    ("buy_worth", "If you buy", "m"), ("rent_worth", "If you rent", "m")],
    "budget": [("part", "Part", "t"), ("amount", "You", "m"), ("share", "Share %", "n"), ("target", "Guide %", "n"),
               ("ideal", "Guide amount", "m")],
    "vat": [("rate", "Rate %", "n"), ("net", "Without VAT", "m"), ("vat", "VAT", "m"), ("gross", "With VAT", "m")],
}


def _register():
    global _fonts
    if not _fonts:
        pdfmetrics.registerFont(TTFont("DejaVu", os.path.join(FONT_DIR, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVu-Bold", os.path.join(FONT_DIR, "DejaVuSans-Bold.ttf")))
        _fonts = True


def money(v, currency, lang="en"):
    if v is None:
        return "—"
    locale = {"ru": "ru_RU", "fr": "fr_FR"}.get(lang) or CURRENCY_INFO.get(currency, {}).get("locale", "en_US").replace("-", "_")
    try:
        return format_currency(v, currency, locale=locale)        # the currency's own decimals (RWF has none)
    except Exception:
        return f"{format_decimal(v, locale='en_US')} {currency}"


def show(value, typ, currency, lang):
    if value is None:
        return "—"
    if typ == "m":
        return money(value, currency, lang)
    if typ == "%":
        return f"{value:,.2f} %"
    if typ == "x":
        return f"×{value}"
    if typ == "d":
        return str(value)
    return f"{value:,}" if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)


def calc_pdf(kind, calc, inputs, result, currency, lang="en", site="CalcWise", foot="Results are estimates for planning - not financial advice."):
    _register()
    T = lambda s: translate_text(s, lang)
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    pdf.setTitle(f"{T(calc['title'])} - {site}")
    pdf.setAuthor(site)

    def header():
        pdf.setFillColor(colors.HexColor("#0f172a"))
        pdf.rect(0, H - 26 * mm, W, 26 * mm, fill=1, stroke=0)
        pdf.setFillColor(colors.white)
        pdf.setFont("DejaVu-Bold", 16)
        pdf.drawString(18 * mm, H - 14 * mm, site)
        pdf.setFont("DejaVu", 9)
        pdf.drawString(18 * mm, H - 20 * mm, T(calc["title"]))
        pdf.drawRightString(W - 18 * mm, H - 14 * mm, datetime.now().strftime("%Y-%m-%d %H:%M"))
        pdf.drawRightString(W - 18 * mm, H - 20 * mm, currency)

    def footer(page):
        pdf.setFillColor(colors.HexColor("#64748b"))
        pdf.setFont("DejaVu", 7.5)
        pdf.drawString(18 * mm, 10 * mm, T(foot)[:150])                     # the text of the Settings page (version 1.3)
        pdf.drawRightString(W - 18 * mm, 10 * mm, f"{page}")

    page = 1
    header()
    y = H - 36 * mm
    pdf.setFillColor(colors.HexColor("#0f172a"))
    pdf.setFont("DejaVu-Bold", 12)
    pdf.drawString(18 * mm, y, T("Your numbers"))
    y -= 7 * mm
    pdf.setFont("DejaVu", 9)
    for f in calc["fields"]:
        if f.get("type") == "hidden" or f["name"] not in inputs:
            continue
        v = inputs[f["name"]]
        if f.get("type") == "money":
            try:
                v = money(float(v), currency, lang)
            except ValueError:
                pass
        elif f.get("type") == "percent":
            v = f"{v} %"
        elif f.get("options"):
            v = T(dict(f["options"]).get(v, v))
        elif f.get("type") == "textarea":                     # version 1.4: the debts, one line each
            pdf.setFillColor(colors.HexColor("#475569"))
            pdf.drawString(18 * mm, y, T(f["label"]))
            pdf.setFillColor(colors.HexColor("#0f172a"))
            for line in [l for l in str(v).splitlines() if l.strip()][:15]:
                y -= 5.2 * mm
                pdf.drawString(24 * mm, y, line[:90])
            y -= 5.2 * mm
            continue
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(18 * mm, y, T(f["label"]))
        pdf.setFillColor(colors.HexColor("#0f172a"))
        pdf.drawRightString(110 * mm, y, str(v))
        y -= 5.2 * mm

    y -= 4 * mm
    pdf.setFont("DejaVu-Bold", 12)
    pdf.drawString(18 * mm, y, T("Results"))
    y -= 7 * mm
    pdf.setFont("DejaVu", 9)
    for key, value in result["summary"].items():
        if key not in SUMMARY or value is None or isinstance(value, (dict, bool)):
            continue
        label, typ = SUMMARY[key]
        pdf.setFillColor(colors.HexColor("#475569"))
        pdf.drawString(18 * mm, y, T(label))
        pdf.setFillColor(colors.HexColor("#0f172a"))
        pdf.setFont("DejaVu-Bold", 9)
        pdf.drawRightString(110 * mm, y, show(value, typ, currency, lang))
        pdf.setFont("DejaVu", 9)
        y -= 5.2 * mm
    rng = result["summary"].get("range")
    if rng:
        y -= 2 * mm
        pdf.drawString(18 * mm, y, T("Range of outcomes (1,000 simulated futures)") + ":")
        y -= 5.2 * mm
        pdf.drawString(22 * mm, y, f"{T('Bad case')}: {money(rng['low'], currency, lang)}   ·   {T('Middle')}: "
                                   f"{money(rng['mid'], currency, lang)}   ·   {T('Good case')}: {money(rng['high'], currency, lang)}")
        y -= 5.2 * mm

    # schedule
    if kind in ("bond", "loan"):
        cols, rows = SCHEDULE_COLS["loan_yearly"], result.get("yearly", [])
    elif kind.startswith("tax-"):
        cols, rows = SCHEDULE_COLS["tax"], result.get("schedule", [])
    else:
        cols, rows = SCHEDULE_COLS.get(kind, []), result.get("schedule", [])
        if kind == "debt-payoff":
            rows = rows[1:]                                   # the start row is only for the chart
    if cols and rows:
        y -= 6 * mm
        pdf.setFont("DejaVu-Bold", 12)
        pdf.drawString(18 * mm, y, T("Schedule"))
        y -= 7 * mm
        xs = [18 * mm + i * (W - 36 * mm) / len(cols) for i in range(len(cols))]
        width = (W - 36 * mm) / len(cols)

        def head(y):
            pdf.setFillColor(colors.HexColor("#e2e8f0"))
            pdf.rect(18 * mm, y - 1.8 * mm, W - 36 * mm, 6 * mm, fill=1, stroke=0)
            pdf.setFillColor(colors.HexColor("#0f172a"))
            pdf.setFont("DejaVu-Bold", 8)
            for x, (_, label, _) in zip(xs, cols):
                pdf.drawRightString(x + width - 2 * mm, y, T(label))
            pdf.setFont("DejaVu", 8)
            return y - 6 * mm

        y = head(y)
        for r in rows:
            if y < 20 * mm:
                footer(page)
                pdf.showPage()
                page += 1
                header()
                y = head(H - 36 * mm)
            for x, (key, _, typ) in zip(xs, cols):
                v = r.get(key)
                text = "∞" if v is None and key == "to" else show(v, typ, currency, lang) if typ != "t" else T(str(v).capitalize())
                pdf.drawRightString(x + width - 2 * mm, y, text)
            y -= 4.8 * mm
    footer(page)
    pdf.save()
    return buf.getvalue()
