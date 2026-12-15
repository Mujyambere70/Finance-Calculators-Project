"""
events.py - EventPass: events with QR tickets (version 1.6).

An organizer (a signed-in account) makes an event and adds guests, one by one or as a list. Every guest gets a
ticket: a page with a QR code at /t/<token>. The token is 24 random characters (about 144 bits), so nobody can
guess another person's ticket. At the door, the organizer or a helper opens the check-in page (a secret link),
points the phone camera at the ticket and sees "Welcome, Ana - table 3, seat 2" or "Already inside since 18:42".

Also: answers (coming / not coming), a public page where people can register themselves (if the organizer
allows it), seats at tables given out in order, a chat for the guests of one event, arrivals counted every 15
minutes and by group, a calendar file (.ics), e-mail reminders the day before, and printable invitations and
table cards (PDF) with the guest's QR code.
"""

import io
import re
import secrets
from datetime import datetime, timedelta, timezone

from store import now

MAX_GUESTS = 2000
DT_FORMAT = "%Y-%m-%dT%H:%M"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


class EventError(ValueError):
    pass


def _dt(text, label, required=True):
    text = (text or "").strip()
    if not text:
        if required:
            raise EventError(f"{label} is required.")
        return ""
    try:
        return datetime.strptime(text[:16], DT_FORMAT).strftime(DT_FORMAT)
    except ValueError:
        raise EventError(f"{label} must be a date and a time.")


def _int(form, name, label, lo, hi, default):
    raw = str(form.get(name, "") or default).strip()
    if not raw.isdigit() or not lo <= int(raw) <= hi:
        raise EventError(f"{label} must be a whole number from {lo} to {hi}.")
    return int(raw)


def check_event(form):
    title = (form.get("title") or "").strip()
    if not 3 <= len(title) <= 120:
        raise EventError("The title must have 3 to 120 characters.")
    starts = _dt(form.get("starts"), "The start")
    ends = _dt(form.get("ends"), "The end", required=False)
    if ends and ends <= starts:
        raise EventError("The end must be after the start.")
    tables = _int(form, "tables", "Tables", 0, 500, 0)
    seats = _int(form, "seats", "Seats at a table", 1, 50, 8)
    capacity = _int(form, "capacity", "Places", 1, MAX_GUESTS, 100)
    if tables and tables * seats < capacity:
        capacity = tables * seats                      # no more guests than seats
    return {"title": title, "starts": starts, "ends": ends, "place": (form.get("place") or "").strip()[:200],
            "description": (form.get("description") or "").strip()[:2000], "capacity": capacity, "tables": tables,
            "seats": seats, "open_signup": 1 if form.get("open_signup") else 0, "chat_on": 1 if form.get("chat_on") else 0,
            "tz": (form.get("tz") or "").strip()[:40]}


def check_guest(form):
    name = re.sub(r"\s+", " ", (form.get("name") or "").strip())
    if not 2 <= len(name) <= 80:
        raise EventError("The guest's name must have 2 to 80 characters.")
    email = (form.get("email") or "").strip().lower()
    if email and not EMAIL_RE.match(email):
        raise EventError(f"'{email}' is not an e-mail address.")
    phone = re.sub(r"[^\d+]", "", form.get("phone") or "")[:20]
    return {"name": name, "email": email[:120], "phone": phone, "group_name": (form.get("group") or "").strip()[:40]}


def parse_guest_lines(text):
    """'name, e-mail, phone, group' per line (only the name is needed)."""
    out = []
    for i, line in enumerate((text or "").strip().splitlines(), 1):
        if not line.strip():
            continue
        parts = [p.strip() for p in re.split(r"[,;\t]", line)] + ["", "", ""]
        try:
            out.append(check_guest({"name": parts[0], "email": parts[1], "phone": parts[2], "group": parts[3]}))
        except EventError as e:
            raise EventError(f"Line {i}: {e}")
    if len(out) > 500:
        raise EventError("At most 500 guests at once.")
    return out


class Events:
    def __init__(self, store):
        self.s = store

    # ---------------------------------------------------------------- events
    def create(self, uid, form):
        e = check_event(form)
        with self.s.connect() as c:
            if c.execute("SELECT COUNT(*) FROM events WHERE owner_id = ?", (uid,)).fetchone()[0] >= 50:
                raise EventError("An account can keep 50 events. Delete old ones first.")
            code = self._new_code(c)
            eid = c.execute("INSERT INTO events (owner_id, code, checkin_key, title, starts, ends, place, description, capacity, "
                            "tables, seats, open_signup, chat_on, tz, status, created_at) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)",
                            (uid, code, secrets.token_urlsafe(18), e["title"], e["starts"], e["ends"], e["place"],
                             e["description"], e["capacity"], e["tables"], e["seats"], e["open_signup"], e["chat_on"],
                             e["tz"], now())).lastrowid
        return eid

    @staticmethod
    def _new_code(c):
        while True:
            code = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(7))
            if not c.execute("SELECT 1 FROM events WHERE code = ?", (code,)).fetchone():
                return code

    def update(self, uid, eid, form):
        e = check_event(form)
        with self.s.connect() as c:
            n = c.execute("SELECT COUNT(*) FROM event_guests WHERE event_id = ? AND rsvp <> 'no'", (eid,)).fetchone()[0]
            if n > e["capacity"]:
                raise EventError(f"There are already {n} guests; the places cannot be fewer.")
            c.execute("UPDATE events SET title = ?, starts = ?, ends = ?, place = ?, description = ?, capacity = ?, tables = ?, "
                      "seats = ?, open_signup = ?, chat_on = ?, tz = ? WHERE id = ? AND owner_id = ?",
                      (e["title"], e["starts"], e["ends"], e["place"], e["description"], e["capacity"], e["tables"], e["seats"],
                       e["open_signup"], e["chat_on"], e["tz"], eid, uid))

    def delete(self, uid, eid):
        with self.s.connect() as c:
            if not c.execute("SELECT 1 FROM events WHERE id = ? AND owner_id = ?", (eid, uid)).fetchone():
                return False
            c.execute("DELETE FROM event_messages WHERE event_id = ?", (eid,))
            c.execute("DELETE FROM event_guests WHERE event_id = ?", (eid,))
            c.execute("DELETE FROM events WHERE id = ?", (eid,))
        return True

    def new_checkin_key(self, uid, eid):
        with self.s.connect() as c:
            c.execute("UPDATE events SET checkin_key = ? WHERE id = ? AND owner_id = ?", (secrets.token_urlsafe(18), eid, uid))

    def get(self, eid=None, code=None):
        with self.s.connect() as c:
            sql = "SELECT * FROM events WHERE id = ?" if eid else "SELECT * FROM events WHERE code = ?"
            r = c.execute(sql, (eid or code,)).fetchone()
        return dict(r) if r else None

    def mine(self, uid):
        with self.s.connect() as c:
            rows = c.execute("SELECT e.*, (SELECT COUNT(*) FROM event_guests g WHERE g.event_id = e.id) AS guests, "
                             "(SELECT COUNT(*) FROM event_guests g WHERE g.event_id = e.id AND g.checked_in_at <> '') AS arrived "
                             "FROM events e WHERE owner_id = ? ORDER BY starts DESC", (uid,)).fetchall()
        return [dict(r) for r in rows]

    # ---------------------------------------------------------------- guests
    def add_guests(self, event, guests, source="organizer"):
        with self.s.connect() as c:
            taken = c.execute("SELECT COUNT(*) FROM event_guests WHERE event_id = ? AND rsvp <> 'no'",
                              (event["id"],)).fetchone()[0]
            if taken + len(guests) > event["capacity"]:
                raise EventError(f"Only {event['capacity'] - taken} places are left.")
            seats = self._free_seats(c, event)
            ids = []
            for g in guests:
                table, seat = seats.pop(0) if seats else (0, 0)
                ids.append(c.execute(
                    "INSERT INTO event_guests (event_id, name, email, phone, group_name, table_no, seat_no, token, rsvp, "
                    "checked_in_at, source, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)",
                    (event["id"], g["name"], g["email"], g["phone"], g["group_name"], table, seat, secrets.token_urlsafe(18),
                     "yes" if source == "self" else "waiting", source, now())).lastrowid)
        return ids

    @staticmethod
    def _free_seats(c, event):
        if not event["tables"]:
            return []
        used = {(r["table_no"], r["seat_no"]) for r in
                c.execute("SELECT table_no, seat_no FROM event_guests WHERE event_id = ? AND rsvp <> 'no'", (event["id"],))}
        return [(t, s) for t in range(1, event["tables"] + 1) for s in range(1, event["seats"] + 1) if (t, s) not in used]

    def guests(self, eid):
        with self.s.connect() as c:
            rows = c.execute("SELECT * FROM event_guests WHERE event_id = ? ORDER BY table_no, seat_no, name", (eid,)).fetchall()
        return [dict(r) for r in rows]

    def guest(self, token):
        if not token or len(token) > 40:
            return None
        with self.s.connect() as c:
            r = c.execute("SELECT * FROM event_guests WHERE token = ?", (token,)).fetchone()
        return dict(r) if r else None

    def remove_guest(self, eid, gid):
        with self.s.connect() as c:
            return c.execute("DELETE FROM event_guests WHERE id = ? AND event_id = ?", (gid, eid)).rowcount > 0

    def move_guest(self, event, gid, table, seat):
        if not (1 <= table <= event["tables"] and 1 <= seat <= event["seats"]):
            raise EventError("That seat does not exist.")
        with self.s.connect() as c:
            other = c.execute("SELECT id FROM event_guests WHERE event_id = ? AND table_no = ? AND seat_no = ? AND id <> ? "
                              "AND rsvp <> 'no'", (event["id"], table, seat, gid)).fetchone()
            if other:
                raise EventError(f"Table {table}, seat {seat} is taken.")
            c.execute("UPDATE event_guests SET table_no = ?, seat_no = ? WHERE id = ? AND event_id = ?", (table, seat, gid, event["id"]))

    def answer(self, token, rsvp):
        """The guest says yes or no. 'No' frees the seat; 'yes' again takes the next free one."""
        if rsvp not in ("yes", "no"):
            raise EventError("Choose yes or no.")
        g = self.guest(token)
        if not g:
            raise EventError("This ticket does not exist.")
        event = self.get(g["event_id"])
        with self.s.connect() as c:
            if rsvp == "no":
                c.execute("UPDATE event_guests SET rsvp = 'no', table_no = 0, seat_no = 0 WHERE id = ?", (g["id"],))
            else:
                if g["rsvp"] == "no":
                    taken = c.execute("SELECT COUNT(*) FROM event_guests WHERE event_id = ? AND rsvp <> 'no'",
                                      (event["id"],)).fetchone()[0]
                    if taken >= event["capacity"]:
                        raise EventError("Sorry, the event is full now.")
                seat = (g["table_no"], g["seat_no"])
                if event["tables"] and not seat[0]:
                    free = self._free_seats(c, event)
                    seat = free[0] if free else (0, 0)
                c.execute("UPDATE event_guests SET rsvp = 'yes', table_no = ?, seat_no = ? WHERE id = ?", (*seat, g["id"]))
        return self.guest(token)

    # ---------------------------------------------------------------- the door
    def check_in(self, event, token, by="door"):
        """{'status': 'welcome' | 'again' | 'other_event' | 'unknown' | 'declined', 'guest': {...}}"""
        token = (token or "").strip()
        m = re.search(r"/t/([A-Za-z0-9_\-]{10,40})", token)            # a scanned URL or the bare token
        token = m.group(1) if m else token
        g = self.guest(token)
        if not g:
            return {"status": "unknown"}
        info = {"name": g["name"], "table": g["table_no"], "seat": g["seat_no"], "group": g["group_name"], "id": g["id"]}
        if g["event_id"] != event["id"]:
            return {"status": "other_event", "guest": {"name": g["name"]}}
        if g["checked_in_at"]:
            return {"status": "again", "guest": info, "since": g["checked_in_at"]}
        with self.s.connect() as c:
            done = c.execute("UPDATE event_guests SET checked_in_at = ?, checked_by = ? WHERE id = ? AND checked_in_at = ''",
                             (now(), by[:40], g["id"])).rowcount
        if not done:                                                   # two phones scanned the same ticket at once
            return {"status": "again", "guest": info, "since": self.guest(token)["checked_in_at"]}
        return {"status": "declined" if g["rsvp"] == "no" else "welcome", "guest": info}

    def undo_check_in(self, eid, gid):
        with self.s.connect() as c:
            c.execute("UPDATE event_guests SET checked_in_at = '', checked_by = '' WHERE id = ? AND event_id = ?", (gid, eid))

    def stats(self, event):
        guests = self.guests(event["id"])
        arrived = [g for g in guests if g["checked_in_at"]]
        buckets = {}
        for g in arrived:
            t = datetime.strptime(g["checked_in_at"][:16], "%Y-%m-%d %H:%M")
            key = t.replace(minute=t.minute - t.minute % 15).strftime("%H:%M")
            buckets[key] = buckets.get(key, 0) + 1
        groups = {}
        for g in guests:
            if g["rsvp"] == "no":
                continue
            k = g["group_name"] or "No group"
            a, t = groups.get(k, (0, 0))
            groups[k] = (a + (1 if g["checked_in_at"] else 0), t + 1)
        return {"invited": len(guests), "yes": sum(g["rsvp"] == "yes" for g in guests),
                "no": sum(g["rsvp"] == "no" for g in guests), "waiting": sum(g["rsvp"] == "waiting" for g in guests),
                "arrived": len(arrived), "places": event["capacity"],
                "timeline": sorted(buckets.items()),
                "groups": sorted(({"group": k, "arrived": a, "total": t} for k, (a, t) in groups.items()),
                                 key=lambda x: (-x["arrived"], x["group"]))}

    # ---------------------------------------------------------------- chat
    def post(self, event, author, body, guest_id=None):
        body = re.sub(r"\s+", " ", (body or "")).strip()
        if not event["chat_on"]:
            raise EventError("The chat of this event is closed.")
        if not 1 <= len(body) <= 500:
            raise EventError("A message has 1 to 500 characters.")
        with self.s.connect() as c:
            if guest_id:
                last = c.execute("SELECT created_at FROM event_messages WHERE event_id = ? AND guest_id = ? ORDER BY id DESC LIMIT 1",
                                 (event["id"], guest_id)).fetchone()
                if last and last["created_at"] >= (datetime.now() - timedelta(seconds=5)).strftime("%Y-%m-%d %H:%M:%S"):
                    raise EventError("Wait a few seconds before the next message.")
            return c.execute("INSERT INTO event_messages (event_id, guest_id, author, body, hidden, created_at) "
                             "VALUES (?, ?, ?, ?, 0, ?)", (event["id"], guest_id, author[:80], body, now())).lastrowid

    def messages(self, eid, after=0, with_hidden=False):
        with self.s.connect() as c:
            rows = c.execute("SELECT id, guest_id, author, body, hidden, created_at FROM event_messages WHERE event_id = ? AND id > ? "
                             "AND (hidden = 0 OR ? = 1) ORDER BY id LIMIT 200", (eid, after, 1 if with_hidden else 0)).fetchall()
        return [dict(r) for r in rows]

    def hide_message(self, eid, mid):
        with self.s.connect() as c:
            c.execute("UPDATE event_messages SET hidden = 1 WHERE id = ? AND event_id = ?", (mid, eid))

    # ---------------------------------------------------------------- reminders (scheduled job)
    def due_reminders(self, hours=24):
        """Guests with an e-mail whose event starts in the next `hours` hours and who got no reminder yet."""
        start, end = datetime.now().strftime(DT_FORMAT), (datetime.now() + timedelta(hours=hours)).strftime(DT_FORMAT)
        with self.s.connect() as c:
            rows = c.execute("SELECT g.*, e.title, e.starts, e.place, e.code FROM event_guests g JOIN events e ON e.id = g.event_id "
                             "WHERE e.starts >= ? AND e.starts <= ? AND g.email <> '' AND g.rsvp <> 'no' AND g.reminded_at = '' "
                             "AND e.status = 'open' LIMIT 200", (start, end)).fetchall()
        return [dict(r) for r in rows]

    def mark_reminded(self, gid):
        with self.s.connect() as c:
            c.execute("UPDATE event_guests SET reminded_at = ? WHERE id = ?", (now(), gid))


# ------------------------------------------------------------------ calendar file

def ics(event, url):
    def esc(t):
        return (t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    start = datetime.strptime(event["starts"], DT_FORMAT)
    end = datetime.strptime(event["ends"], DT_FORMAT) if event["ends"] else start + timedelta(hours=2)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//CalcWise//EventPass 1.6//EN", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
             f"UID:{event['code']}@calcwise", f"DTSTAMP:{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
             f"DTSTART:{start.strftime('%Y%m%dT%H%M%S')}", f"DTEND:{end.strftime('%Y%m%dT%H%M%S')}",
             f"SUMMARY:{esc(event['title'])}", f"LOCATION:{esc(event['place'])}",
             f"DESCRIPTION:{esc((event['description'] or '')[:900] + chr(10) + url)}", f"URL:{url}",
             "BEGIN:VALARM", "TRIGGER:-PT2H", "ACTION:DISPLAY", f"DESCRIPTION:{esc(event['title'])}", "END:VALARM",
             "END:VEVENT", "END:VCALENDAR"]
    out = []
    for ln in lines:                                   # lines longer than 75 bytes are folded (RFC 5545)
        while len(ln.encode()) > 75:
            cut = 75
            while len(ln[:cut].encode()) > 75:
                cut -= 1
            out.append(ln[:cut])
            ln = " " + ln[cut:]
        out.append(ln)
    return "\r\n".join(out) + "\r\n"


# ------------------------------------------------------------------ printable invitations and table cards

def cards_pdf(event, guests, base_url, kind="invitations"):
    """A4 pages: invitations (2 per page, with the QR ticket) or table cards (folded, 4 per page)."""
    import segno
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    import pdfreport
    pdfreport._register()
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=A4)
    pdf.setTitle(f"{event['title']} - {kind}")
    W, H = A4
    when = datetime.strptime(event["starts"], DT_FORMAT).strftime("%d %B %Y, %H:%M")
    per_page = 2 if kind == "invitations" else 4
    for i, g in enumerate(guests):
        slot = i % per_page
        if i and slot == 0:
            pdf.showPage()
        if kind == "invitations":
            y0 = H / 2 if slot == 0 else 0
            pdf.setStrokeColorRGB(0.8, 0.8, 0.8)
            pdf.setDash(4, 4)
            pdf.line(20, H / 2, W - 20, H / 2)
            pdf.setDash()
            pdf.setFillColorRGB(0.05, 0.58, 0.53)
            pdf.rect(40, y0 + H / 2 - 80, W - 80, 6, stroke=0, fill=1)
            pdf.setFillColorRGB(0.1, 0.1, 0.12)
            pdf.setFont("DejaVu", 11)
            pdf.drawString(50, y0 + H / 2 - 110, "You are invited to")
            pdf.setFont("DejaVu-Bold", 22)
            pdf.drawString(50, y0 + H / 2 - 140, event["title"][:40])
            pdf.setFont("DejaVu", 12)
            pdf.drawString(50, y0 + H / 2 - 170, when)
            pdf.drawString(50, y0 + H / 2 - 190, (event["place"] or "")[:60])
            pdf.setFont("DejaVu-Bold", 15)
            pdf.drawString(50, y0 + H / 2 - 240, g["name"][:40])
            pdf.setFont("DejaVu", 11)
            if g["table_no"]:
                pdf.drawString(50, y0 + H / 2 - 262, f"Table {g['table_no']}, seat {g['seat_no']}")
            pdf.drawString(50, y0 + 60, "Show this QR code at the door.")
            png = io.BytesIO()
            segno.make(f"{base_url}/t/{g['token']}", error="m").save(png, kind="png", scale=8, border=2)
            png.seek(0)
            pdf.drawImage(ImageReader(png), W - 230, y0 + 70, 170, 170)
        else:
            col, row = slot % 2, slot // 2
            x, y = 30 + col * (W - 60) / 2, H - 30 - (row + 1) * (H - 60) / 2
            w, h = (W - 60) / 2 - 10, (H - 60) / 2 - 10
            pdf.setStrokeColorRGB(0.75, 0.75, 0.75)
            pdf.rect(x, y, w, h)
            pdf.setDash(3, 3)
            pdf.line(x, y + h / 2, x + w, y + h / 2)              # fold here
            pdf.setDash()
            for top in (False, True):                             # the same text on both halves, one upside down
                pdf.saveState()
                if top:
                    pdf.translate(x + w, y + h)
                    pdf.rotate(180)
                    bx, by = 0, 0
                else:
                    bx, by = x, y
                pdf.setFont("DejaVu-Bold", 20)
                pdf.drawCentredString(bx + w / 2, by + h / 4, g["name"][:28])
                pdf.setFont("DejaVu", 11)
                pdf.drawCentredString(bx + w / 2, by + h / 4 - 22,
                                      (f"Table {g['table_no']} · seat {g['seat_no']}" if g["table_no"] else event["title"][:40]))
                pdf.restoreState()
    if not guests:
        pdf.setFont("DejaVu", 14)
        pdf.drawString(50, H - 80, "There are no guests yet.")
    pdf.save()
    return buf.getvalue()
