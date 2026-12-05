"""
qrcodes.py - the QR code maker of CalcWise (version 1.3).

Version 1.2 could make a QR code for a link, a text or a Wi-Fi network. Version 1.3 knows 37 kinds of content in
9 groups (contacts, messages, social networks, places and events, payments, apps, business ...). Every kind
has its own fields, a check of the values and a function that writes the text inside the QR code in the
format phones understand (vCard, MECARD, WIFI:, mailto:, SMSTO:, geo:, VEVENT, EPC / GiroCode, upi://, bitcoin: ...).

The look can be changed too: colours, finder colour, background (or none), size, quiet zone, error correction,
a logo in the middle and a line of text under the code. Downloads: PNG, SVG, PDF and EPS, and many codes at once
as a ZIP file.
"""

import base64
import io
import re
import zipfile
from urllib.parse import quote, urlencode

import segno

MAX_TEXT = 1500


class QRError(ValueError):
    def __init__(self, field, message):
        super().__init__(message)
        self.field = field


def F(name, label, kind="text", default="", required=False, help="", options=None):
    return {"name": name, "label": label, "type": kind, "default": default, "required": required, "help": help,
            "options": options or []}


GROUPS = ["Basic", "Contact", "Messages", "Social networks", "Places and events", "Payments", "Apps and media",
          "Business", "Network"]

CATEGORIES = {
    # ---------------------------------------------------------------- basic
    "url": ("Basic", "🔗", "Website link", [F("url", "Link", "url", "https://calcwise.fly.dev", True)]),
    "text": ("Basic", "📝", "Plain text", [F("text", "Text", "textarea", "", True)]),
    "pdf": ("Basic", "📄", "PDF or file link", [F("url", "Link to the file", "url", "", True, "A public https:// link to a PDF, a menu, a price list ...")]),
    "calcwise": ("Basic", "🧮", "CalcWise calculator", [F("calc", "Calculator", "calc", "loan", True, "The QR code opens this calculator.")]),
    # ---------------------------------------------------------------- contact
    "vcard": ("Contact", "👤", "Contact card (vCard)", [
        F("first", "First name", "text", "", True), F("last", "Last name"), F("org", "Company"), F("title", "Job title"),
        F("phone", "Mobile phone", "tel"), F("work_phone", "Work phone", "tel"), F("email", "E-mail", "email"),
        F("url", "Website", "url"), F("street", "Street"), F("city", "City"), F("country", "Country"), F("note", "Note")]),
    "mecard": ("Contact", "🪪", "Short contact (MECARD)", [
        F("name", "Name", "text", "", True), F("phone", "Phone", "tel"), F("email", "E-mail", "email"), F("url", "Website", "url")]),
    "email": ("Contact", "✉️", "E-mail", [F("to", "To", "email", "", True), F("subject", "Subject"), F("body", "Message", "textarea")]),
    "phone": ("Contact", "📞", "Phone call", [F("phone", "Phone number", "tel", "", True, "With the country code, e.g. +250 788 123 456.")]),
    # ---------------------------------------------------------------- messages
    "sms": ("Messages", "💬", "SMS", [F("phone", "Phone number", "tel", "", True), F("message", "Message", "textarea")]),
    "whatsapp": ("Messages", "🟢", "WhatsApp chat", [F("phone", "Phone number", "tel", "", True, "With the country code."), F("message", "First message", "textarea")]),
    "telegram": ("Messages", "✈️", "Telegram", [F("user", "Username or channel", "handle", "", True)]),
    "viber": ("Messages", "🟣", "Viber chat", [F("phone", "Phone number", "tel", "", True)]),
    "skype": ("Messages", "🔵", "Skype call", [F("user", "Skype name", "handle", "", True)]),
    # ---------------------------------------------------------------- social networks
    "instagram": ("Social networks", "📸", "Instagram", [F("user", "Username", "handle", "", True)]),
    "facebook": ("Social networks", "📘", "Facebook page", [F("user", "Page or profile name", "handle", "", True)]),
    "x": ("Social networks", "✖️", "X (Twitter)", [F("user", "Username", "handle", "", True)]),
    "linkedin": ("Social networks", "💼", "LinkedIn profile", [F("user", "Profile name (after /in/)", "handle", "", True)]),
    "youtube": ("Social networks", "▶️", "YouTube channel", [F("user", "Channel handle (without @)", "handle", "", True)]),
    "tiktok": ("Social networks", "🎵", "TikTok", [F("user", "Username", "handle", "", True)]),
    "github": ("Social networks", "🐙", "GitHub", [F("user", "Username", "handle", "", True)]),
    # ---------------------------------------------------------------- places and events
    "geo": ("Places and events", "📍", "Location (geo)", [F("lat", "Latitude", "number", "", True, "e.g. -1.9441"),
                                                         F("lon", "Longitude", "number", "", True, "e.g. 30.0619")]),
    "maps": ("Places and events", "🗺️", "Google Maps place", [F("query", "Address or place name", "text", "", True)]),
    "event": ("Places and events", "📅", "Calendar event", [
        F("summary", "Event name", "text", "", True), F("start", "Starts", "datetime", "", True), F("end", "Ends", "datetime"),
        F("location", "Place"), F("description", "Details", "textarea")]),
    # ---------------------------------------------------------------- payments
    "epc": ("Payments", "🏦", "SEPA bank transfer (EPC / GiroCode)", [
        F("name", "Receiver name", "text", "", True), F("iban", "IBAN", "text", "", True), F("bic", "BIC (optional)"),
        F("amount", "Amount in EUR", "number"), F("text", "Payment reference")]),
    "upi": ("Payments", "🇮🇳", "UPI payment (India)", [F("pa", "UPI ID", "text", "", True, "e.g. shop@bank"),
                                                      F("pn", "Receiver name", "text", "", True), F("am", "Amount in INR", "number"), F("tn", "Note")]),
    "ussd": ("Payments", "📲", "Mobile money / USSD code", [F("code", "USSD code", "text", "", True, "e.g. *182*8*1*123456# - the phone opens the dial screen with it.")]),
    "paypal": ("Payments", "💳", "PayPal.Me", [F("user", "PayPal.Me name", "handle", "", True), F("amount", "Amount (optional)", "number"),
                                              F("currency", "Currency code", "text", "USD")]),
    "bitcoin": ("Payments", "₿", "Bitcoin", [F("address", "Bitcoin address", "text", "", True), F("amount", "Amount in BTC", "number"), F("label", "Label")]),
    "ethereum": ("Payments", "Ξ", "Ethereum", [F("address", "Ethereum address (0x…)", "text", "", True)]),
    # ---------------------------------------------------------------- apps and media
    "google_play": ("Apps and media", "🤖", "Google Play app", [F("app_id", "App id", "text", "", True, "e.g. org.example.app")]),
    "app_store": ("Apps and media", "🍎", "App Store app", [F("app_id", "App number", "text", "", True, "The digits after 'id' in the App Store link.")]),
    "spotify": ("Apps and media", "🎧", "Spotify link", [F("url", "Spotify link", "url", "", True)]),
    "zoom": ("Apps and media", "🎥", "Zoom meeting", [F("meeting", "Meeting ID", "text", "", True), F("password", "Passcode")]),
    # ---------------------------------------------------------------- business
    "review": ("Business", "⭐", "Google review", [F("place_id", "Google place ID", "text", "", True, "From the Google Place ID Finder.")]),
    "coupon": ("Business", "🏷️", "Coupon", [F("code", "Coupon code", "text", "", True), F("offer", "Offer", "text", "10 % off"),
                                          F("until", "Valid until", "date")]),
    "product": ("Business", "📦", "Product number (GTIN)", [F("gtin", "GTIN / EAN / UPC", "text", "", True, "8, 12, 13 or 14 digits; the last one is checked.")]),
    # ---------------------------------------------------------------- network
    "wifi": ("Network", "📶", "Wi-Fi network", [
        F("ssid", "Network name (SSID)", "text", "Cafe-Guest", True), F("password", "Wi-Fi password"),
        F("security", "Security", "choice", "WPA", options=[("WPA", "WPA / WPA2 / WPA3"), ("WEP", "WEP"), ("nopass", "No password")]),
        F("hidden", "Hidden network", "bool")]),
}

STYLE_DEFAULTS = {"dark": "#0f172a", "light": "#ffffff", "finder": "", "transparent": "", "scale": "8", "border": "2",
                  "level": "m", "label": "", "logo": ""}


def categories(off=()):
    """[(group, [(code, icon, label)])] of the switched-on categories."""
    out = []
    for g in GROUPS:
        items = [(code, icon, label) for code, (grp, icon, label, _) in CATEGORIES.items() if grp == g and code not in off]
        if items:
            out.append((g, items))
    return out


# ---------------------------------------------------------------- checks
def _need(data, name, label):
    v = str(data.get(name, "") or "").strip()
    if not v:
        raise QRError(name, f"Please fill in: {label}.")
    return v


def _get(data, name):
    return str(data.get(name, "") or "").strip()


def _phone(v, name):
    digits = re.sub(r"[\s().-]", "", v)
    if not re.fullmatch(r"\+?\d{5,16}", digits):
        raise QRError(name, "Please type a phone number with digits only, e.g. +250788123456.")
    return digits


def _handle(v, name):
    v = v.strip().lstrip("@")
    if "/" in v:
        v = v.rstrip("/").rsplit("/", 1)[-1]               # a whole link was pasted
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", v):
        raise QRError(name, "Use only letters, numbers, dots, - and _.")
    return v


def _url(v, name):
    if not re.match(r"https?://[^\s/$.?#].[^\s]*$", v):
        raise QRError(name, "Please type a full link that starts with https://")
    return v


def _email(v, name):
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v):
        raise QRError(name, "Please enter a valid e-mail.")
    return v


def _num(v, name, lo=None, hi=None):
    try:
        x = float(v.replace(",", "."))
    except ValueError:
        raise QRError(name, "Numbers only.")
    if (lo is not None and x < lo) or (hi is not None and x > hi):
        raise QRError(name, "This number is not possible here.")
    return x


def _esc(v, chars='\\;,:"'):
    return "".join("\\" + ch if ch in chars else ch for ch in v)


def _vtext(v):
    return v.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _gtin_ok(code):
    digits = [int(c) for c in code]
    total = sum(d * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digits[:-1])))
    return (10 - total % 10) % 10 == digits[-1]


def _iban_ok(iban):
    s = iban[4:] + iban[:4]
    n = "".join(str(int(ch, 36)) for ch in s)
    return int(n) % 97 == 1


def _dt(v, name):
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?", v)
    if not m:
        raise QRError(name, "Please choose a date and time.")
    y, mo, d, h, mi = m.groups()
    return f"{y}{mo}{d}T{h or '00'}{mi or '00'}00"


# ---------------------------------------------------------------- the text inside the code
def payload(category, data, base_url="https://calcwise.fly.dev", calcs=()):
    """The text written in the QR code for a category and its values (QRError when a value is wrong)."""
    if category not in CATEGORIES:
        raise QRError("category", "Unknown QR code type.")
    d = data or {}
    if category == "url":
        return _url(_need(d, "url", "Link"), "url")
    if category == "pdf":
        return _url(_need(d, "url", "Link to the file"), "url")
    if category == "text":
        return _need(d, "text", "Text")
    if category == "calcwise":
        kind = _need(d, "calc", "Calculator")
        if calcs and kind not in calcs:
            raise QRError("calc", "Unknown calculator.")
        return f"{base_url.rstrip('/')}/calculator/{kind}"
    if category == "vcard":
        first, last = _need(d, "first", "First name"), _get(d, "last")
        lines = ["BEGIN:VCARD", "VERSION:3.0", f"N:{_vtext(last)};{_vtext(first)};;;", f"FN:{_vtext((first + ' ' + last).strip())}"]
        if _get(d, "org"):
            lines.append(f"ORG:{_vtext(_get(d, 'org'))}")
        if _get(d, "title"):
            lines.append(f"TITLE:{_vtext(_get(d, 'title'))}")
        if _get(d, "phone"):
            lines.append(f"TEL;TYPE=CELL:{_phone(_get(d, 'phone'), 'phone')}")
        if _get(d, "work_phone"):
            lines.append(f"TEL;TYPE=WORK:{_phone(_get(d, 'work_phone'), 'work_phone')}")
        if _get(d, "email"):
            lines.append(f"EMAIL:{_email(_get(d, 'email'), 'email')}")
        if _get(d, "url"):
            lines.append(f"URL:{_url(_get(d, 'url'), 'url')}")
        if _get(d, "street") or _get(d, "city") or _get(d, "country"):
            lines.append(f"ADR:;;{_vtext(_get(d, 'street'))};{_vtext(_get(d, 'city'))};;;{_vtext(_get(d, 'country'))}")
        if _get(d, "note"):
            lines.append(f"NOTE:{_vtext(_get(d, 'note'))}")
        lines.append("END:VCARD")
        return "\n".join(lines)
    if category == "mecard":
        parts = [f"N:{_esc(_need(d, 'name', 'Name'))}"]
        if _get(d, "phone"):
            parts.append(f"TEL:{_phone(_get(d, 'phone'), 'phone')}")
        if _get(d, "email"):
            parts.append(f"EMAIL:{_email(_get(d, 'email'), 'email')}")
        if _get(d, "url"):
            parts.append(f"URL:{_esc(_url(_get(d, 'url'), 'url'))}")
        return "MECARD:" + ";".join(parts) + ";;"
    if category == "email":
        to = _email(_need(d, "to", "To"), "to")
        q = {k: _get(d, k) for k in ("subject", "body") if _get(d, k)}
        return f"mailto:{to}" + ("?" + urlencode(q, quote_via=quote) if q else "")
    if category == "phone":
        return "tel:" + _phone(_need(d, "phone", "Phone number"), "phone")
    if category == "sms":
        return f"SMSTO:{_phone(_need(d, 'phone', 'Phone number'), 'phone')}:{_get(d, 'message')}"
    if category == "whatsapp":
        num = _phone(_need(d, "phone", "Phone number"), "phone").lstrip("+")
        msg = _get(d, "message")
        return f"https://wa.me/{num}" + (f"?text={quote(msg)}" if msg else "")
    if category == "viber":
        return "viber://chat?number=" + quote(_phone(_need(d, "phone", "Phone number"), "phone"))
    if category in ("telegram", "skype", "instagram", "facebook", "x", "linkedin", "youtube", "tiktok", "github", "paypal"):
        label = {"telegram": "Username or channel", "skype": "Skype name"}.get(category, "Username")
        user = _handle(_need(d, "user", label), "user")
        if category == "paypal":
            amount = _get(d, "amount")
            cur = (_get(d, "currency") or "USD").upper()
            if amount:
                if not re.fullmatch(r"[A-Z]{3}", cur):
                    raise QRError("currency", "Three letters, e.g. USD.")
                return f"https://paypal.me/{user}/{_num(amount, 'amount', 0.01, 1e7):g}{cur}"
            return f"https://paypal.me/{user}"
        return {"telegram": f"https://t.me/{user}", "skype": f"skype:{user}?call",
                "instagram": f"https://www.instagram.com/{user}", "facebook": f"https://www.facebook.com/{user}",
                "x": f"https://x.com/{user}", "linkedin": f"https://www.linkedin.com/in/{user}",
                "youtube": f"https://www.youtube.com/@{user}", "tiktok": f"https://www.tiktok.com/@{user}",
                "github": f"https://github.com/{user}"}[category]
    if category == "geo":
        lat = _num(_need(d, "lat", "Latitude"), "lat", -90, 90)
        lon = _num(_need(d, "lon", "Longitude"), "lon", -180, 180)
        return f"geo:{lat:g},{lon:g}"
    if category == "maps":
        return "https://www.google.com/maps/search/?api=1&query=" + quote(_need(d, "query", "Address or place name"))
    if category == "event":
        start = _dt(_need(d, "start", "Starts"), "start")
        lines = ["BEGIN:VEVENT", f"SUMMARY:{_vtext(_need(d, 'summary', 'Event name'))}", f"DTSTART:{start}"]
        if _get(d, "end"):
            end = _dt(_get(d, "end"), "end")
            if end < start:
                raise QRError("end", "The end is before the start.")
            lines.append(f"DTEND:{end}")
        if _get(d, "location"):
            lines.append(f"LOCATION:{_vtext(_get(d, 'location'))}")
        if _get(d, "description"):
            lines.append(f"DESCRIPTION:{_vtext(_get(d, 'description'))}")
        lines.append("END:VEVENT")
        return "\n".join(lines)
    if category == "epc":
        name = _need(d, "name", "Receiver name")[:70]
        iban = re.sub(r"\s", "", _need(d, "iban", "IBAN")).upper()
        if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", iban) or not _iban_ok(iban):
            raise QRError("iban", "This IBAN is not valid (the check digits do not match).")
        bic = re.sub(r"\s", "", _get(d, "bic")).upper()
        if bic and not re.fullmatch(r"[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?", bic):
            raise QRError("bic", "A BIC has 8 or 11 letters and numbers.")
        amount = _get(d, "amount")
        amount = f"EUR{_num(amount, 'amount', 0.01, 999999999.99):.2f}" if amount else ""
        return "\n".join(["BCD", "002", "1", "SCT", bic, name, iban, amount, "", "", _get(d, "text")[:140]])
    if category == "upi":
        pa = _need(d, "pa", "UPI ID")
        if not re.fullmatch(r"[A-Za-z0-9._-]{2,}@[A-Za-z]{2,}", pa):
            raise QRError("pa", "A UPI ID looks like name@bank.")
        q = {"pa": pa, "pn": _need(d, "pn", "Receiver name"), "cu": "INR"}
        if _get(d, "am"):
            q["am"] = f"{_num(_get(d, 'am'), 'am', 0.01, 1e7):.2f}"
        if _get(d, "tn"):
            q["tn"] = _get(d, "tn")
        return "upi://pay?" + urlencode(q, quote_via=quote)
    if category == "ussd":
        code = re.sub(r"\s", "", _need(d, "code", "USSD code"))
        if not re.fullmatch(r"[*#0-9]{3,40}", code):
            raise QRError("code", "Use only digits, * and #.")
        return "tel:" + code.replace("#", "%23")
    if category == "bitcoin":
        addr = _need(d, "address", "Bitcoin address")
        if not re.fullmatch(r"(bc1[ac-hj-np-z02-9]{11,71}|[13][a-km-zA-HJ-NP-Z1-9]{25,34})", addr):
            raise QRError("address", "This does not look like a Bitcoin address.")
        q = {}
        if _get(d, "amount"):
            q["amount"] = f"{_num(_get(d, 'amount'), 'amount', 0.00000001, 21e6):.8f}".rstrip("0").rstrip(".")
        if _get(d, "label"):
            q["label"] = _get(d, "label")
        return f"bitcoin:{addr}" + ("?" + urlencode(q, quote_via=quote) if q else "")
    if category == "ethereum":
        addr = _need(d, "address", "Ethereum address (0x…)")
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", addr):
            raise QRError("address", "An Ethereum address is 0x and 40 letters / numbers.")
        return f"ethereum:{addr}"
    if category == "google_play":
        app = _need(d, "app_id", "App id")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+", app):
            raise QRError("app_id", "An app id looks like org.example.app.")
        return f"https://play.google.com/store/apps/details?id={app}"
    if category == "app_store":
        app = _need(d, "app_id", "App number").lower().lstrip("id")
        if not app.isdigit():
            raise QRError("app_id", "Numbers only.")
        return f"https://apps.apple.com/app/id{app}"
    if category == "spotify":
        url = _url(_need(d, "url", "Spotify link"), "url")
        if "spotify.com" not in url:
            raise QRError("url", "Please paste a link from open.spotify.com.")
        return url
    if category == "zoom":
        meeting = re.sub(r"\D", "", _need(d, "meeting", "Meeting ID"))
        if not 9 <= len(meeting) <= 11:
            raise QRError("meeting", "A Zoom meeting ID has 9 to 11 digits.")
        return f"https://zoom.us/j/{meeting}" + (f"?pwd={quote(_get(d, 'password'))}" if _get(d, "password") else "")
    if category == "review":
        pid = _need(d, "place_id", "Google place ID")
        if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", pid):
            raise QRError("place_id", "This does not look like a Google place ID.")
        return f"https://search.google.com/local/writereview?placeid={pid}"
    if category == "coupon":
        code = _need(d, "code", "Coupon code")
        parts = [f"COUPON: {code}"]
        if _get(d, "offer"):
            parts.append(_get(d, "offer"))
        if _get(d, "until"):
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", _get(d, "until")):
                raise QRError("until", "Please choose a date.")
            parts.append("Valid until " + _get(d, "until"))
        return "\n".join(parts)
    if category == "product":
        gtin = re.sub(r"\s", "", _need(d, "gtin", "GTIN / EAN / UPC"))
        if not (gtin.isdigit() and len(gtin) in (8, 12, 13, 14) and _gtin_ok(gtin)):
            raise QRError("gtin", "This number is not a valid GTIN (8, 12, 13 or 14 digits with a correct check digit).")
        return gtin
    if category == "wifi":
        ssid = _need(d, "ssid", "Network name (SSID)")
        sec = _get(d, "security") if _get(d, "security") in ("WPA", "WEP", "nopass") else "WPA"
        pw = _get(d, "password")
        if sec != "nopass" and not pw:
            raise QRError("password", "Please type the Wi-Fi password, or choose 'No password'.")
        if sec == "WPA" and pw and not 8 <= len(pw) <= 63:
            raise QRError("password", "A WPA password has 8 to 63 characters.")
        hidden = "H:true;" if str(d.get("hidden", "")) in ("1", "true", "on") else ""
        return f"WIFI:T:{sec};S:{_esc(ssid)};P:{_esc(pw) if sec != 'nopass' else ''};{hidden};"
    raise QRError("category", "Unknown QR code type.")                       # pragma: no cover


# ---------------------------------------------------------------- drawing
def _color(v, default):
    return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v or "") else default


def style_of(opts):
    st = dict(STYLE_DEFAULTS)
    st.update({k: str(opts.get(k, st[k]) or "") for k in STYLE_DEFAULTS if k in opts})
    st["dark"] = _color(st["dark"], "#0f172a")
    st["light"] = _color(st["light"], "#ffffff")
    st["finder"] = _color(st["finder"], "")
    st["level"] = st["level"].lower() if st["level"].lower() in ("l", "m", "q", "h") else "m"
    try:
        st["scale"] = str(min(max(int(st["scale"]), 2), 30))
        st["border"] = str(min(max(int(st["border"]), 0), 10))
    except ValueError:
        st["scale"], st["border"] = "8", "2"
    st["label"] = " ".join(st["label"].split())[:40]
    return st


def _qr(text, st):
    if len(text) > MAX_TEXT:
        raise QRError("text", "The text is too long for a QR code (maximum 1,500 characters).")
    level = "h" if st.get("logo") else st["level"]           # a logo hides a part of the code: use the strongest correction
    return segno.make(text, error=level, micro=False)


def _colors(st):
    c = {"dark": st["dark"], "light": None if st.get("transparent") else st["light"]}
    if st.get("finder"):
        c["finder_dark"] = st["finder"]
    return c


def png_bytes(text, st, logo_bytes=None):
    """The PNG with the logo in the middle and the line of text under the code."""
    from PIL import Image, ImageDraw, ImageFont
    qr = _qr(text, dict(st, logo="1" if logo_bytes else ""))
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=int(st["scale"]), border=int(st["border"]), **_colors(st))
    img = Image.open(io.BytesIO(buf.getvalue())).convert("RGBA")
    if logo_bytes:
        try:
            logo = Image.open(io.BytesIO(logo_bytes)).convert("RGBA")
        except Exception:
            raise QRError("logo", "The logo must be a PNG or JPG picture.")
        side = img.width // 4
        logo.thumbnail((side, side))
        pad = Image.new("RGBA", (logo.width + 8, logo.height + 8), st["light"] if not st.get("transparent") else "#ffffff")
        pad.paste(logo, (4, 4), logo)
        img.paste(pad, ((img.width - pad.width) // 2, (img.height - pad.height) // 2))
    if st.get("label"):
        font_path = __import__("os").path.join(__import__("os").path.dirname(__file__), "static", "fonts", "DejaVuSans-Bold.ttf")
        size = max(12, img.width // 14)
        font = ImageFont.truetype(font_path, size)
        band = int(size * 1.9)
        out = Image.new("RGBA", (img.width, img.height + band), (0, 0, 0, 0) if st.get("transparent") else st["light"])
        out.paste(img, (0, 0))
        draw = ImageDraw.Draw(out)
        w = draw.textlength(st["label"], font=font)
        draw.text(((img.width - w) / 2, img.height + (band - size) / 2 - size * 0.15), st["label"], fill=st["dark"], font=font)
        img = out
    res = io.BytesIO()
    img.save(res, "PNG")
    return res.getvalue()


def render(text, st, fmt="png", logo_bytes=None):
    """(bytes, mimetype, extension) in the chosen format."""
    if fmt == "png":
        return png_bytes(text, st, logo_bytes), "image/png", "png"
    qr = _qr(text, st)
    buf = io.BytesIO()
    if fmt == "svg":
        qr.save(buf, kind="svg", scale=int(st["scale"]), border=int(st["border"]), title="QR code", **_colors(st))
        return buf.getvalue(), "image/svg+xml", "svg"
    if fmt in ("pdf", "eps"):
        c = _colors(st)
        c.pop("finder_dark", None)                                      # PDF / EPS writers know two colours only
        if c["light"] is None:
            c.pop("light")
        if fmt == "eps":                                                # the EPS writer writes text
            out = io.StringIO()
            qr.save(out, kind="eps", scale=int(st["scale"]), border=int(st["border"]), **c)
            return out.getvalue().encode("ascii"), "application/postscript", "eps"
        qr.save(buf, kind="pdf", scale=int(st["scale"]), border=int(st["border"]), **c)
        return buf.getvalue(), "application/pdf", "pdf"
    raise QRError("format", "Choose PNG, SVG, PDF or EPS.")


def preview(text, st, logo_bytes=None):
    qr = _qr(text, dict(st, logo="1" if logo_bytes else ""))
    return {"png": "data:image/png;base64," + base64.b64encode(png_bytes(text, st, logo_bytes)).decode(),
            "version": qr.version, "error": qr.error, "characters": len(text), "modules": qr.symbol_size(border=0)[0]}


def batch_zip(lines, category, st):
    """Many codes at once: one line = one link (url) or one text. Returns (zip bytes, count)."""
    lines = [l.strip() for l in (lines or "").replace("\r", "").split("\n") if l.strip()]
    if not lines:
        raise QRError("lines", "Please type at least one line.")
    if len(lines) > 100:
        raise QRError("lines", "At most 100 lines at once.")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, line in enumerate(lines, 1):
            data = {"url": line} if category == "url" else {"text": line}
            try:
                text = payload(category, data)
            except QRError as e:
                raise QRError("lines", f"Line {i}: {e}")
            z.writestr(f"qr_{i:03d}.png", png_bytes(text, st))
        z.writestr("list.txt", "\n".join(f"qr_{i:03d}.png\t{l}" for i, l in enumerate(lines, 1)))
    return buf.getvalue(), len(lines)
