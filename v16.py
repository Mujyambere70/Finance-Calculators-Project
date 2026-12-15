"""
v16.py - the pages of CalcWise version 1.6, "the super app".

    /apps                       all the parts of the super app on one page
    /tools, /tools/<slug>       everyday tools: bill split, GPA, BMI, age, break-even, IPv4 subnet, home price from
                                nearby sales, amount in words (cheques), linear equations, matrices, quadratic equations
    /money                      expense tracker against the 50/30/20 rule, with receipts from ScanIt
    /markets, /markets/<sym>    MarketPulse: watch list, price chart, learning models, money news with a mood score
    /scan                       ScanIt: scan pages and receipts with the phone camera (OpenCV.js + Tesseract.js)
    /events, /e/<code>, /t/<t>  EventPass: events, QR tickets, answers, chat, invitations
    /checkin/<code>/<key>       the door: scan tickets with the camera
    /vision                     VisionLab: computer vision in the browser (OpenCV.js)
    /vendor/<file>              the big browser libraries, sent already compressed (gzip)
    /admin/superapp             numbers of the super app, price files and the news feeds for the staff

The camera, OCR and image work all run in the browser: photos never leave the phone, except the finished pages
when the person asks for one PDF (made in memory and sent back at once).
"""

import gzip
import io
import os
import re
from datetime import date, datetime

import segno
from flask import Response, abort, flash, g, has_request_context, jsonify, redirect, render_template, request, send_file, url_for

import events as ev
import market as mk
import mathtools
import money
import qrcodes
import quick
import scanpdf
import sections
import words
from calculators import CalcError
from i18n import T

VENDOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "vendor")
VENDOR_TYPES = {".js": "application/javascript", ".xml": "application/xml", ".gz": "application/octet-stream",
                ".wasm": "application/wasm"}
SCAN_MAX = 12 * 1024 * 1024

APPS = [
    # (code, setting, endpoint, icon, title, text, colour)
    ("tools", "tools_on", "tools", "🧰", "Everyday tools",
     "Split a bill, GPA, BMI, exact age, break-even, IPv4 subnets, a home price from nearby sales, amounts in words "
     "and math with every step.", "#0ea5e9"),
    ("money", "money_on", "money_page", "👛", "Money tracker",
     "Write down what you spend, or scan the receipt. See each month against the 50/30/20 rule.", "#16a34a"),
    ("markets", "markets_on", "markets_page", "📊", "Markets & news",
     "Watch list, price charts, simple learning models and money news with a mood score.", "#2563eb"),
    ("scan", "scan_on", "scan", "📄", "Scanner",
     "Scan pages and receipts with your phone: straighten, black and white, read the text, QR codes, one PDF.", "#f59e0b"),
    ("events", "events_on", "events_page", "🎟️", "Events & tickets",
     "Events with QR tickets: invitations, table cards, answers, check-in at the door and a live count.", "#db2777"),
    ("vision", "vision_on", "vision", "👁️", "Computer vision lab",
     "Computer vision in your browser with OpenCV.js: colours, shapes, faces, measuring, cartoon effects.", "#7c3aed"),
]

CURRENCY_CHOICES = list(words.CURRENCIES)

TOOL_PAGES = {
    "split-bill": {"icon": "🍽️", "title": "Split a bill", "color": "#f97316",
                   "intro": "A restaurant or shared bill with a tip, split equally or by shares (Ana 2, Ben 1 ...).",
                   "fields": [("total", "Bill", "number", "87.40", ""), ("tip", "Tip %", "number", "10", ""),
                              ("people", "People", "number", "3", "Used when no shares are written."),
                              ("round_to", "Round each part up to", "number", "0", "0 = no rounding; 1, 5, 100 ..."),
                              ("shares", "Shares (optional)", "text", "", "e.g. Ana 2, Ben 1, Chris 1")]},
    "gpa": {"icon": "🎓", "title": "GPA calculator", "color": "#6366f1",
            "intro": "Grade point average weighted by credits, for the US, Nigerian, Indian and Russian grading systems.",
            "fields": [("scale", "Grading system", "select", "us4", [(k, v["name"]) for k, v in quick.SCALES.items()]),
                       ("courses", "Courses (course, credits, grade)", "textarea", "Mathematics, 4, A\nPhysics, 3, B+\nEnglish, 2, A-", "")]},
    "bmi": {"icon": "⚖️", "title": "BMI calculator", "color": "#14b8a6",
            "intro": "Body mass index with the WHO groups and the healthy weight range for your height (adults).",
            "fields": [("units", "Units", "select", "metric", [("metric", "kg and cm"), ("imperial", "pounds and inches")]),
                       ("weight", "Weight", "number", "70", ""), ("height", "Height", "number", "175", "")]},
    "age": {"icon": "🎂", "title": "Age calculator", "color": "#ec4899",
            "intro": "Exact age in years, months and days, the day of the week you were born and the days to your next birthday.",
            "fields": [("born", "Date of birth", "date", "2000-07-23", ""), ("on", "Age on (empty = today)", "date", "", "")]},
    "break-even": {"icon": "🏪", "title": "Break-even for a small shop", "color": "#84cc16",
                   "intro": "How many units you must sell each month to cover your costs, and to earn the profit you want.",
                   "fields": [("fixed", "Fixed costs per month (rent, salaries)", "number", "200000", ""),
                              ("price", "Selling price per unit", "number", "1500", ""),
                              ("variable", "Cost per unit (goods, packing)", "number", "900", ""),
                              ("target", "Profit you want per month", "number", "60000", ""),
                              ("expected", "Units you expect to sell (optional)", "number", "500", "")]},
    "subnet": {"icon": "🌐", "title": "IPv4 subnet calculator", "color": "#64748b",
               "intro": "Network, broadcast, mask, first and last host for an IPv4 address, and equal smaller subnets.",
               "fields": [("address", "Address with prefix", "text", "192.168.1.10/26", ""),
                          ("subnets", "Split into (optional)", "number", "4", "")]},
    "home-price": {"icon": "🏡", "title": "Home price from nearby sales", "color": "#0d9488",
                   "intro": "Type recent sales near the home (size, rooms, price). The estimate uses only these sales, so it works "
                            "in every country. Use it before the rent-or-buy calculator.",
                   "fields": [("size", "Size of the home (m²)", "number", "90", ""), ("rooms", "Rooms", "number", "3", ""),
                              ("sales", "Recent sales nearby (size, rooms, price)", "textarea",
                               "80, 2, 96000\n100, 3, 121000\n60, 2, 73000\n120, 4, 142000\n95, 3, 113000\n70, 2, 85000", "")]},
    "words": {"icon": "✍️", "title": "Amount in words (cheques)", "color": "#a16207",
              "intro": "Write an amount the way it goes on a cheque: international English, Indian English with lakh and crore, "
                       "Russian with the right endings, or French (used in Rwanda).",
              "fields": [("amount", "Amount", "text", "125450.75", ""),
                         ("currency", "Currency", "select", "USD", [(c, c) for c in CURRENCY_CHOICES]),
                         ("style", "Language and style", "select", "en", list(words.STYLES.items()))]},
    "equations": {"icon": "🧮", "title": "System of linear equations", "color": "#0284c7",
                  "intro": "Solve up to 6 equations with 6 unknowns by Gauss-Jordan elimination. Every row operation is shown, "
                           "with exact fractions.",
                  "fields": [("m", "One equation per line: the numbers before x, y, z ... then | and the right side", "textarea",
                              "2 1 -1 | 8\n-3 -1 2 | -11\n-2 1 2 | -3", "")]},
    "matrix": {"icon": "🔢", "title": "Matrix inverse and determinant", "color": "#7c3aed",
               "intro": "The inverse of a square matrix by [A | I] → [I | A⁻¹], and the determinant, with every step.",
               "fields": [("op", "What to find", "select", "inverse", [("inverse", "Inverse"), ("det", "Determinant")]),
                          ("m", "The matrix, one row per line", "textarea", "4 7\n2 6", "")]},
    "quadratic": {"icon": "📐", "title": "Quadratic equation", "color": "#be123c",
                  "intro": "a·x² + b·x + c = 0 with the discriminant, real or complex roots and the vertex of the parabola.",
                  "fields": [("a", "a", "text", "1", ""), ("b", "b", "text", "-3", ""), ("c", "c", "text", "2", "")]},
}


def register(app, store, acc, limited, current_user, login_required):
    book = money.MoneyBook(store)
    markets = mk.Markets(store, env=os.environ)
    eventbook = ev.Events(store)
    app.v16 = {"book": book, "markets": markets, "events": eventbook}

    def on(code):
        return bool(store.site(dict((a[0], a[1]) for a in APPS)[code]))

    def need(code):
        if not on(code):
            abort(404)

    def base():
        if has_request_context():
            return app.base_url()
        return (os.environ.get("SITE_URL") or "https://calcwise.fly.dev").rstrip("/")     # scheduled jobs

    def available(needs):
        if needs[0] == "calc":
            return needs[1] in app.visible_calcs()
        if needs[0] == "part":
            return on(needs[1])
        if needs[0] == "qr":
            off = {c.strip() for c in store.site("qr_categories_off").split(",") if c.strip()}
            return len(off & set(qrcodes.CATEGORIES)) < len(qrcodes.CATEGORIES)
        return True

    def site_sections():
        if "sections" not in g:
            g.sections = sections.build(available, url_for)
        return g.sections

    @app.context_processor
    def sections_context():
        if not has_request_context() or request.endpoint in (None, "static") or request.path.startswith(("/api/", "/admin")):
            return {}
        secs = site_sections()
        cur_sec, cur_item = sections.current(request.endpoint, request.view_args, request.args)
        sec = next((x for x in secs if x["slug"] == cur_sec), None)
        menus = [(code, label, [x for x in secs if x["menu"] == code]) for code, label in sections.MENU]
        items = {it["key"]: it for x in secs for it in x["items"]}
        related = [(items[k], text) for k, text in sections.RELATED.get(cur_item, []) if k in items]
        return {"SECTIONS": secs, "MENUS": [m for m in menus if m[2]], "CUR_SECTION": sec, "CUR_ITEM": cur_item,
                "PART_ON": on, "RELATED": related, "SERVICE": items,
                "SVC_DATA": lambda: [{"t": T(it["title"]), "x": T(it["text"]), "u": it["url"], "i": it["icon"], "w": it["words"],
                                      "s": T(x["title"]), "c": x["color"]} for x in secs for it in x["items"]]}

    # ---------------------------------------------------------------- vendor files (compressed once, in the repository)
    @app.route("/vendor/<path:name>")
    def vendor(name):
        if ".." in name or name.startswith("/") or not re.fullmatch(r"[A-Za-z0-9_./\-]+", name):
            abort(404)
        path = os.path.join(VENDOR_DIR, name)
        ext = os.path.splitext(name)[1]
        if os.path.isfile(path + ".gz") and ext in (".js", ".xml"):
            with open(path + ".gz", "rb") as f:
                data = f.read()
            if "gzip" in request.headers.get("Accept-Encoding", ""):
                resp = Response(data, mimetype=VENDOR_TYPES[ext])
                resp.headers["Content-Encoding"] = "gzip"
                resp.vary.add("Accept-Encoding")
            else:
                resp = Response(gzip.decompress(data), mimetype=VENDOR_TYPES[ext])
        elif os.path.isfile(path) and ext in VENDOR_TYPES:
            resp = send_file(path, mimetype=VENDOR_TYPES[ext])
        else:
            abort(404)
        resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
        return resp

    # ---------------------------------------------------------------- sections: one site, every service in one place
    @app.route("/services")
    def services():
        return render_template("v16/services.html")

    @app.route("/services/<slug>")
    def section_page(slug):
        sec = next((x for x in site_sections() if x["slug"] == slug), None)
        if not sec:
            abort(404)
        return render_template("v16/section.html", sec=sec)

    @app.route("/apps")                                  # old addresses of 1.6 keep working
    def apps_page():
        return redirect(url_for("services"), 301)

    @app.route("/tools")
    def tools():
        return redirect(url_for("section_page", slug="tools"), 301)

    @app.route("/tools/<slug>")
    def tool(slug):
        need("tools")
        page = TOOL_PAGES.get(slug)
        if not page:
            abort(404)
        values = {f[0]: f[3] for f in page["fields"]}
        asked = any(k in request.args for k in values)
        values.update({k: v[:4000] for k, v in request.args.items() if k in values})
        result, error = None, None
        try:                                  # the example is worked out on the first visit too
            result = run_tool(slug, values)
            if asked:
                store.count_use("tool-" + slug)
        except (CalcError, words.WordsError, mathtools.MathError) as e:
            error = T(getattr(e, "message", str(e)))
        return render_template("v16/tool.html", slug=slug, page=page, values=values, result=result, error=error)

    def run_tool(slug, v):
        if slug in quick.TOOLS:
            return quick.TOOLS[slug](v)
        if slug == "words":
            return words.amount_in_words(v.get("amount"), v.get("currency") or "USD", v.get("style") or "en")
        if slug == "equations":
            return mathtools.solve_system(v.get("m"))
        if slug == "matrix":
            return mathtools.inverse(v.get("m")) if v.get("op") != "det" else mathtools.determinant(v.get("m"))
        if slug == "quadratic":
            return mathtools.quadratic(v.get("a") or "0", v.get("b") or "0", v.get("c") or "0")
        abort(404)

    # ---------------------------------------------------------------- money tracker
    @app.route("/money", methods=["GET", "POST"])
    def money_page():
        need("money")
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "add":
                    book.add(g.owner, request.form)
                    flash(T("Saved."), "success")
                elif action == "delete":
                    book.delete(g.owner, int(request.form.get("id") or 0))
                    flash(T("Deleted."), "success")
                elif action == "profile":
                    book.set_profile(g.owner, request.form)
                    flash(T("Saved."), "success")
            except (money.MoneyError, ValueError) as e:
                flash(T(str(e)), "error")
            return redirect(url_for("money_page", m=request.form.get("m") or None))
        month = request.args.get("m") or money.this_month()
        if not re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", month):
            month = money.this_month()
        prefill = {k: request.args.get(k, "") for k in ("amount", "day", "category", "currency", "note", "source")}
        return render_template("v16/money.html", month=month, summary=book.month_summary(g.owner, month),
                               entries=book.entries(g.owner, month), months=book.months(g.owner), profile=book.profile(g.owner),
                               CATS=money.CATEGORIES, CATEGORY=money.CATEGORY, prefill=prefill, today=date.today().isoformat(),
                               CUR=CURRENCY_CHOICES)

    @app.route("/money.csv")
    def money_csv():
        need("money")
        month = request.args.get("m") or money.this_month()
        if not re.fullmatch(r"20\d\d-\d\d", month):
            abort(400)
        resp = Response(book.csv(g.owner, month), mimetype="text/csv")
        resp.headers["Content-Disposition"] = f'attachment; filename="expenses-{month}.csv"'
        return resp

    @app.route("/money/receipt", methods=["POST"])
    def money_receipt():
        """The text that ScanIt read from a receipt -> shop, date, total, currency and a category guess."""
        need("money")
        body = request.get_json(silent=True) or {}
        return jsonify(money.parse_receipt(str(body.get("text") or "")))

    # ---------------------------------------------------------------- MarketPulse
    def default_symbols():
        return [s.strip().upper() for s in (store.site("market_symbols") or "").split(",") if s.strip()][:12]

    def card(symbol, refresh=True):
        try:
            rows, meta = markets.series(symbol, refresh=refresh)
        except mk.MarketError as e:
            return {"symbol": symbol, "error": str(e)}
        if not rows:
            return {"symbol": symbol, "error": (meta or {}).get("error") or "No prices yet.", "meta": meta}
        return {"symbol": symbol, "meta": meta, "stats": mk.stats(rows), "spark": mk.sparkline(rows),
                "error": (meta or {}).get("error", "")}

    @app.route("/markets", methods=["GET", "POST"])
    def markets_page():
        need("markets")
        if request.method == "POST":
            try:
                if request.form.get("action") == "add":
                    sym = markets.add_watch(g.owner, request.form.get("symbol"))
                    flash(T("{0} is in your watch list.", sym), "success")
                elif request.form.get("action") == "remove":
                    markets.remove_watch(g.owner, request.form.get("symbol"))
            except mk.MarketError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("markets_page"))
        mine = markets.watch(g.owner)
        symbols = mine or default_symbols()
        refresh = not limited("market")
        cards = [card(s, refresh) for s in symbols]
        feeds = mk.feed_list(store.site("market_feeds"))
        if refresh and feeds:
            markets.refresh_news(feeds)
        return render_template("v16/markets.html", cards=cards, mine=bool(mine), news=markets.news(12),
                               mood=markets.news_mood(), news_error=markets.news_errors(), feeds=feeds,
                               stock_key=bool(os.environ.get("ALPHAVANTAGE_KEY")), conv=quick_convert())

    def quick_convert():
        """The small converter of the markets page: the same rates as the currency converter, made on the server."""
        src = (request.args.get("from") or "USD").upper()[:3]
        dst = (request.args.get("to") or "RWF").upper()[:3]
        raw = (request.args.get("amount") or "100").replace(",", "").replace(" ", "")[:20]
        out = {"from": src, "to": dst, "amount": raw, "result": None, "rate": None, "error": None}
        try:
            amount = float(raw)
            if not 0 <= amount < 1e15:
                raise ValueError
        except ValueError:
            out["error"] = T("The amount must be a number.")
            return out
        try:
            rates = app.fx.latest()
            out["rate"] = app.fx.convert(1, src, dst, rates)
            out["result"] = amount * out["rate"]
            out["day"] = (rates.get("fetched_at") or "")[:10]
        except KeyError:
            out["error"] = T("Unknown currency.")
        except Exception:                           # no rates without internet: the page still works
            out["error"] = T("Live rates are not available right now. Please check your internet connection.")
        return out

    @app.route("/markets/news")
    def markets_news():
        need("markets")
        label = request.args.get("mood") if request.args.get("mood") in ("hopeful", "neutral", "worried") else None
        return render_template("v16/news.html", news=markets.news(60, label), label=label, mood=markets.news_mood())

    @app.route("/markets/s/<symbol>")
    def market_symbol(symbol):
        need("markets")
        try:
            rows, meta = markets.series(symbol, refresh=not limited("market"))
        except mk.MarketError:
            abort(404)
        if not rows:
            return render_template("v16/market_symbol.html", symbol=symbol.upper(), meta=meta, rows=[], stats=None)
        return render_template("v16/market_symbol.html", symbol=symbol.upper(), meta=meta, rows=rows[-30:][::-1],
                               stats=mk.stats(rows), chart=mk.chart_svg(rows), models=mk.models(rows),
                               watching=symbol.upper() in markets.watch(g.owner))

    # ---------------------------------------------------------------- ScanIt
    @app.route("/scan")
    def scan():
        need("scan")
        if request.args.get("mode") == "qr":            # QR codes have their own place in the QR section
            return redirect(url_for("qr_read"), 301)
        return render_template("v16/scan.html", mode=request.args.get("mode", "document"),
                               money_on=on("money"), CATS=money.CATEGORIES)

    @app.route("/scan/pdf", methods=["POST"])
    def scan_pdf():
        need("scan")
        if (request.content_length or 0) > SCAN_MAX:
            return jsonify({"error": T("The pages are too big together (the limit is 12 MB).")}), 413
        if limited("scan"):
            return jsonify({"error": T("Too many files in a short time. Please wait a few minutes.")}), 429
        pages = [f.read() for f in request.files.getlist("pages")]
        try:
            pdf = scanpdf.build_pdf(pages, request.form.get("title") or "Scan", request.form.get("size") or "a4",
                                    request.form.get("watermark") or "", request.form.get("password") or "")
        except scanpdf.ScanError as e:
            return jsonify({"error": T(str(e))}), 400
        name = re.sub(r"[^A-Za-z0-9_-]+", "-", request.form.get("title") or "scan").strip("-")[:40] or "scan"
        return send_file(io.BytesIO(pdf), mimetype="application/pdf", as_attachment=True, download_name=f"{name}.pdf")

    @app.route("/qr/read")
    def qr_read():
        need("scan")
        return render_template("v16/qr_read.html")

    # ---------------------------------------------------------------- computer vision lab
    @app.route("/vision")
    def vision():
        need("vision")
        return render_template("v16/vision.html")

    # ---------------------------------------------------------------- EventPass: organizer pages
    def my_event(eid):
        u = current_user()
        e = eventbook.get(eid)
        if not e or not u or e["owner_id"] != u["id"]:
            abort(404)
        return e

    @app.route("/events", methods=["GET", "POST"])
    def events_page():
        need("events")
        u = current_user()
        if request.method == "POST":
            if not u:
                return redirect(url_for("login", next=url_for("events_page")))
            try:
                eid = eventbook.create(u["id"], request.form)
                flash(T("The event is ready. Add your guests."), "success")
                return redirect(url_for("event_admin", eid=eid))
            except ev.EventError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("events_page"))
        return render_template("v16/events.html", mine=eventbook.mine(u["id"]) if u else [],
                               soon=datetime.now().replace(hour=18, minute=0).strftime(ev.DT_FORMAT))

    @app.route("/events/<int:eid>", methods=["GET", "POST"])
    def event_admin(eid):
        need("events")
        if not current_user():
            return redirect(url_for("login", next=request.path))
        e = my_event(eid)
        u = current_user()
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "update":
                    eventbook.update(u["id"], eid, request.form)
                    flash(T("Saved."), "success")
                elif action == "delete":
                    eventbook.delete(u["id"], eid)
                    flash(T("The event was deleted."), "success")
                    return redirect(url_for("events_page"))
                elif action == "guest":
                    eventbook.add_guests(e, [ev.check_guest(request.form)])
                    flash(T("Guest added."), "success")
                elif action == "guests":
                    n = len(eventbook.add_guests(e, ev.parse_guest_lines(request.form.get("lines"))))
                    flash(T("{0} guests added.", n), "success")
                elif action == "remove":
                    eventbook.remove_guest(eid, int(request.form.get("gid") or 0))
                elif action == "move":
                    eventbook.move_guest(e, int(request.form.get("gid") or 0), int(request.form.get("table") or 0),
                                         int(request.form.get("seat") or 0))
                elif action == "undo":
                    eventbook.undo_check_in(eid, int(request.form.get("gid") or 0))
                elif action == "new_key":
                    eventbook.new_checkin_key(u["id"], eid)
                    flash(T("The old check-in link no longer works."), "success")
                elif action == "hide":
                    eventbook.hide_message(eid, int(request.form.get("mid") or 0))
                elif action == "say":
                    eventbook.post(e, u["name"] + " · " + T("organizer"), request.form.get("body"))
                elif action == "invite":
                    n = send_invitations(e)
                    flash(T("{0} invitations are in the outbox.", n), "success")
            except (ev.EventError, ValueError) as err:
                flash(T(str(err)), "error")
            return redirect(url_for("event_admin", eid=eid) + (request.form.get("anchor") or ""))
        guests = eventbook.guests(eid)
        return render_template("v16/event_admin.html", e=e, guests=guests, stats=eventbook.stats(e),
                               messages=eventbook.messages(eid, with_hidden=True)[-50:],
                               public=f"{base()}/e/{e['code']}",
                               checkin=f"{base()}{url_for('checkin', code=e['code'], key=e['checkin_key'])}",
                               qr_public=segno.make(f"{base()}/e/{e['code']}", error="m").svg_inline(scale=4, border=1))

    def send_invitations(e):
        import mailer
        n = 0
        for gst in eventbook.guests(e["id"]):
            if gst["email"] and gst["rsvp"] != "no":
                body = T("You are invited to {0} on {1}.", e["title"], e["starts"].replace("T", " ")) + "\n" + \
                    (e["place"] + "\n" if e["place"] else "") + "\n" + \
                    T("Your ticket (show the QR code at the door):") + f"\n{base()}/t/{gst['token']}"
                mailer.send(store, gst["email"], T("Invitation") + f": {e['title']}", body, "event")
                n += 1
        return n

    @app.route("/events/<int:eid>/live.json")
    def event_live(eid):
        need("events")
        e = my_event(eid)
        s = eventbook.stats(e)
        return jsonify(s)

    @app.route("/events/<int:eid>/guests.csv")
    def event_guests_csv(eid):
        e = my_event(eid)
        out = io.StringIO()
        import csv
        w = csv.writer(out)
        w.writerow(["name", "email", "phone", "group", "table", "seat", "answer", "arrived", "ticket"])
        for gst in eventbook.guests(e["id"]):
            w.writerow([money._safe_cell(gst["name"]), gst["email"], gst["phone"], money._safe_cell(gst["group_name"]),
                        gst["table_no"] or "", gst["seat_no"] or "", gst["rsvp"], gst["checked_in_at"],
                        f"{base()}/t/{gst['token']}"])
        resp = Response(out.getvalue(), mimetype="text/csv")
        resp.headers["Content-Disposition"] = f'attachment; filename="guests-{e["code"]}.csv"'
        return resp

    @app.route("/events/<int:eid>/cards.pdf")
    def event_cards(eid):
        e = my_event(eid)
        kind = "tables" if request.args.get("kind") == "tables" else "invitations"
        guests = [x for x in eventbook.guests(eid) if x["rsvp"] != "no"]
        pdf = ev.cards_pdf(e, guests, base(), kind)
        return send_file(io.BytesIO(pdf), mimetype="application/pdf", download_name=f"{kind}-{e['code']}.pdf")

    # ---------------------------------------------------------------- EventPass: public pages
    def public_event(code):
        e = eventbook.get(code=code)
        if not e or not on("events"):
            abort(404)
        return e

    @app.route("/e/<code>", methods=["GET", "POST"])
    def event_public(code):
        e = public_event(code)
        if request.method == "POST":
            if not e["open_signup"]:
                abort(403)
            if limited("event_signup"):
                flash(T("Too many registrations in a short time. Please wait."), "error")
                return redirect(url_for("event_public", code=code))
            try:
                gid = eventbook.add_guests(e, [ev.check_guest(request.form)], source="self")[0]
                with store.connect() as c:
                    token = c.execute("SELECT token FROM event_guests WHERE id = ?", (gid,)).fetchone()["token"]
                return redirect(url_for("ticket", token=token))
            except ev.EventError as err:
                flash(T(str(err)), "error")
                return redirect(url_for("event_public", code=code))
        s = eventbook.stats(e)
        return render_template("v16/event_public.html", e=e, left=max(e["capacity"] - s["yes"] - s["waiting"], 0))

    @app.route("/e/<code>.ics")
    def event_ics(code):
        e = public_event(code)
        resp = Response(ev.ics(e, f"{base()}/e/{e['code']}"), mimetype="text/calendar")
        resp.headers["Content-Disposition"] = f'attachment; filename="{e["code"]}.ics"'
        return resp

    def guest_or_404(token):
        gst = eventbook.guest(token)
        if not gst or not on("events"):
            abort(404)
        return gst, eventbook.get(gst["event_id"])

    @app.route("/t/<token>", methods=["GET", "POST"])
    def ticket(token):
        gst, e = guest_or_404(token)
        if request.method == "POST":
            try:
                if request.form.get("action") == "rsvp":
                    eventbook.answer(token, request.form.get("rsvp"))
                    flash(T("Thank you, your answer was saved."), "success")
                elif request.form.get("action") == "say":
                    if limited("chat"):
                        raise ev.EventError("Wait a few seconds before the next message.")
                    eventbook.post(e, gst["name"], request.form.get("body"), guest_id=gst["id"])
            except ev.EventError as err:
                flash(T(str(err)), "error")
            return redirect(url_for("ticket", token=token) + (request.form.get("anchor") or ""))
        qr = segno.make(f"{base()}/t/{token}", error="q").svg_inline(scale=7, border=2, dark="#0f172a")
        return render_template("v16/ticket.html", g_=gst, e=e, qr=qr,
                               messages=eventbook.messages(e["id"])[-60:] if e["chat_on"] and gst["rsvp"] != "no" else [])

    @app.route("/t/<token>/chat.json")
    def ticket_chat(token):
        gst, e = guest_or_404(token)
        if not e["chat_on"] or gst["rsvp"] == "no":
            return jsonify([])
        after = int(request.args.get("after") or 0) if (request.args.get("after") or "0").isdigit() else 0
        return jsonify(eventbook.messages(e["id"], after))

    # ---------------------------------------------------------------- the door
    @app.route("/checkin/<code>/<key>", methods=["GET", "POST"])
    def checkin(code, key):
        e = public_event(code)
        import secrets as _s
        if not _s.compare_digest(key, e["checkin_key"]):
            abort(404)
        if request.method == "POST":
            if limited("checkin"):
                return jsonify({"status": "slow"}), 429
            body = request.get_json(silent=True) or {}
            res = eventbook.check_in(e, str(body.get("token") or ""), by=str(body.get("by") or "door"))
            res["arrived"] = eventbook.stats(e)["arrived"]
            return jsonify(res)
        return render_template("v16/checkin.html", e=e, stats=eventbook.stats(e))

    # ---------------------------------------------------------------- scheduled: reminders the day before
    def event_reminders(today=None):
        if not on("events"):
            return 0
        import mailer
        n = 0
        for r in eventbook.due_reminders():
            body = T("Reminder: {0} starts on {1}.", r["title"], r["starts"].replace("T", " ")) + "\n" + \
                (r["place"] + "\n" if r["place"] else "") + T("Your ticket:") + f" {base()}/t/{r['token']}"
            mailer.send(store, r["email"], T("Reminder") + f": {r['title']}", body, "event")
            eventbook.mark_reminded(r["id"])
            n += 1
        return n

    app.event_reminders = event_reminders

    # ---------------------------------------------------------------- back office
    staff_only, view = app.admin_staff_only, app.admin_view

    @app.route("/admin/superapp", methods=["GET", "POST"])
    @staff_only()
    def admin_superapp():
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "prices":
                    f = request.files.get("file")
                    text = f.read(2_000_000).decode("utf-8", "replace") if f else request.form.get("text", "")
                    sym = markets.upload_csv(request.form.get("name"), text)
                    flash(T("Prices saved as {0}.", sym), "success")
                elif action == "news":
                    n = markets.refresh_news(mk.feed_list(store.site("market_feeds")), max_age=0)
                    flash(T("{0} new headlines.", n), "success")
                elif action == "forget":
                    with store.connect() as c:
                        c.execute("UPDATE market_series SET fetched_ts = 0 WHERE kind <> 'csv'")
                    flash(T("Prices will be fetched again on the next visit."), "success")
            except mk.MarketError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("admin_superapp"))
        with store.connect() as c:
            counts = {k: c.execute(sql).fetchone()[0] for k, sql in {
                "expenses": "SELECT COUNT(*) FROM expenses", "owners": "SELECT COUNT(DISTINCT owner) FROM expenses",
                "events": "SELECT COUNT(*) FROM events", "guests": "SELECT COUNT(*) FROM event_guests",
                "arrived": "SELECT COUNT(*) FROM event_guests WHERE checked_in_at <> ''",
                "watch": "SELECT COUNT(*) FROM market_watch", "news": "SELECT COUNT(*) FROM market_news WHERE label <> 'marker'",
            }.items()}
            series = [dict(r) for r in c.execute("SELECT * FROM market_series ORDER BY symbol")]
        return view("superapp.html", counts=counts, series=series, apps=APPS, stock_key=bool(os.environ.get("ALPHAVANTAGE_KEY")),
                    news_error=markets.news_errors())

    return {"event_reminders": event_reminders}
