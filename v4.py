"""
v4.py - the public pages and actions added in CalcWise version 1.4.

  /q/<code>                    dynamic QR codes: a short CalcWise address that sends the visitor to a target the
                               owner can change at any time; every scan is counted per day
  /qr/saved/<id>/dynamic       make a saved QR code dynamic, change its target, download it
  /saved/<id>/note             notes and tags on a saved calculation
  /saved/<id>/share, /s/<t>    a read-only link to one saved calculation (can be switched off again)
  /embed/<kind>                a calculator without the menus, for other websites (<iframe>)
  /telegram/<secret>           Telegram sends the "/start CODE" messages here (connects an account)
  /offline                     the page the app shows without internet

None of these pages keeps personal data that version 1.3 did not keep already.
"""

import io
import json
import re

import segno
from flask import Response, abort, flash, g, jsonify, redirect, render_template, request, url_for

import i18n
import qrcodes
import telegram
from forms import SUMMARY
from i18n import T
from store import StoreError


HEX = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
FONTS = {"system": 'system-ui, -apple-system, "Segoe UI", Roboto, sans-serif', "serif": 'Georgia, "Times New Roman", serif',
         "inter": 'Inter, system-ui, sans-serif'}


def embed_look(args, accent):
    """Version 1.5: the host website chooses the colours (?accent=0d9488&bg=ffffff&card=f8fafc&text=1e293b&radius=8&font=serif
    &theme=dark). Only colours, a number and a font name from a fixed list are accepted - nothing else reaches the page."""
    def col(name):
        m = HEX.match(args.get(name, "") or "")
        return "#" + m.group(1) if m else None
    style = [f"--accent:{col('accent') or accent}"]
    if col("bg"):
        style.append(f"--bg:{col('bg')}")
    if col("card"):
        style.append(f"--card:{col('card')}")
    if col("text"):
        style += [f"--text:{col('text')}", f"--ink:{col('text')}"]
    if (args.get("radius") or "").isdigit():
        style.append(f"--r:{min(int(args['radius']), 30)}px")
    if args.get("font") in FONTS:
        style.append(f"--font:{FONTS[args['font']]}")
    return {"style": ";".join(style), "dark": args.get("theme") == "dark", "font": args.get("font") in FONTS}


def register(app, store, acc, calcs, run, visible_calcs):

    def back(default):
        ref = request.referrer or ""
        return redirect(ref if ref.startswith(request.host_url) else default)

    # ---------------------------------------------------------------- dynamic QR codes
    @app.route("/q/<short>")
    def qr_go(short):
        hit = store.qr_by_short(short)
        if not hit or not store.site("qr_dynamic"):
            abort(404)
        store.qr_scan(hit["id"])
        resp = redirect(hit["target"], code=302)
        resp.headers["Cache-Control"] = "no-store"                # every scan must reach the server to be counted
        return resp

    @app.route("/qr/saved/<int:qid>/dynamic", methods=["GET", "POST"])
    def qr_dynamic(qid):
        if not store.site("qr_dynamic"):
            abort(404)
        item = store.qr_get(g.owner, qid)
        if not item:
            abort(404)
        if request.method == "POST":
            try:
                target = request.form.get("target") or item["target"] or item["data"].get("url", "")
                store.qr_make_dynamic(g.owner, qid, target)
                flash(T("Dynamic QR code saved. Print it once - you can change where it goes at any time."), "success")
            except StoreError as e:
                flash(T(str(e)), "error")
            return redirect(url_for("qr_dynamic", qid=qid))
        short_url = url_for("qr_go", short=item["short"], _external=True) if item["short"] else ""
        svg = segno.make(short_url, error="m").svg_inline(scale=6, border=2, dark=str(item["style"].get("dark") or "#0f172a")[:7]) \
            if short_url else ""
        days = store.qr_scan_days(qid, 30) if item["short"] else {}
        return render_template("qr_dynamic.html", item=item, short_url=short_url, svg=svg, days=days,
                               suggested=item["data"].get("url", ""))

    @app.route("/qr/saved/<int:qid>/dynamic.<fmt>")
    def qr_dynamic_file(qid, fmt):
        item = store.qr_get(g.owner, qid)
        if not item or not item["short"] or fmt not in ("png", "svg"):
            abort(404)
        text = url_for("qr_go", short=item["short"], _external=True)
        data, mime, ext = qrcodes.render(text, qrcodes.style_of(item["style"]), fmt, None)
        resp = Response(data, mimetype=mime)
        resp.headers["Content-Disposition"] = f"attachment; filename=qr_dynamic_{item['short']}.{ext}"
        return resp

    # ---------------------------------------------------------------- notes, tags and share links
    @app.route("/saved/<int:sid>/note", methods=["POST"])
    def saved_note(sid):
        try:
            if not store.saved_note(g.owner, sid, request.form.get("notes", ""), request.form.get("tags", "")):
                abort(404)
            flash(T("Notes saved."), "success")
        except StoreError as e:
            flash(T(str(e)), "error")
        return redirect(url_for("saved_list") + f"#s{sid}")

    @app.route("/saved/<int:sid>/share", methods=["POST"])
    def saved_share(sid):
        if not store.site("share_links"):
            abort(404)
        on = request.form.get("on") == "1"
        token = store.saved_share(g.owner, sid, on)
        if token is None:
            abort(404)
        flash(T("Share link made. Anyone with the link can see this calculation (not change it).") if on
              else T("The share link was switched off."), "success")
        return redirect(url_for("saved_list") + f"#s{sid}")

    @app.route("/s/<token>")
    def shared(token):
        row = store.saved_by_token(token) if store.site("share_links") else None
        if not row or row["kind"] not in calcs():
            abort(404)
        calc = calcs()[row["kind"]]
        inputs = json.loads(row["inputs"])
        result, errors = run(row["kind"], dict(inputs))
        labels = {f["name"]: f for f in calc["fields"]}
        shown = []
        for k, v in inputs.items():
            f = labels.get(k)
            if not f or v in ("", None):
                continue
            if f.get("options"):
                v = dict(f["options"]).get(v, v)
            shown.append((f["label"], v, f["type"]))
        resp = Response(render_template("shared.html", row=row, calc=calc, kind=row["kind"], inputs=shown, SUMMARY_LABELS=SUMMARY,
                                        summary=(result or {}).get("summary", json.loads(row["summary"])),
                                        open_url=url_for("calculator", kind=row["kind"], **{k: v for k, v in inputs.items()
                                                                                            if isinstance(v, (str, int, float))})))
        resp.headers["X-Robots-Tag"] = "noindex"
        return resp

    # ---------------------------------------------------------------- embeddable calculators
    @app.route("/embed/<kind>")
    def embed(kind):
        if not store.site("embed_widgets"):
            abort(404)
        all_c = calcs()
        if kind not in all_c or all_c[kind]["hidden"]:
            abort(404)
        calc = all_c[kind]
        values = {f["name"]: f.get("default", "") for f in calc["fields"]}
        values.update({k: v for k, v in request.args.items() if k in values})
        table = store.tax_tables().get(calc["tax"]) if calc.get("tax") else None
        g.embed = True
        return render_template("embed.html", kind=kind, calc=calc, values=values, saved=None, tax_table=table,
                               look=embed_look(request.args, calc["color"]))

    # ---------------------------------------------------------------- Telegram
    @app.route("/telegram/<secret>", methods=["POST"])
    def telegram_hook(secret):
        """Telegram calls this for every message to the bot. Only '/start CODE' is used."""
        want = telegram.webhook_secret()
        header = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not want or secret != want or (header and header != want):
            abort(404)
        upd = request.get_json(silent=True) or {}
        msg = upd.get("message") or {}
        text = (msg.get("text") or "").strip()
        chat = (msg.get("chat") or {}).get("id")
        if chat and text.startswith("/start"):
            user = store.link_telegram(text[6:].strip(), chat)
            if user:
                telegram.queue(store, chat, "CalcWise", i18n.translate_text(
                    "Telegram is connected. Your rate alerts will come here.", user.get("lang", "en")), "telegram")
            else:
                telegram.queue(store, chat, "CalcWise", "Open My account on CalcWise and press 'Connect Telegram' to get a code.", "telegram")
        return jsonify(ok=True)

    # ---------------------------------------------------------------- offline page of the app
    @app.route("/offline")
    def offline():
        return render_template("offline.html")

    return {"embed": embed}
