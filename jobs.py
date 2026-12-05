"""
jobs.py - work that runs in the background (version 1.4), so a visitor never waits for it:

  - the outbox: e-mails and Telegram messages are sent one after another; when the mail server or Telegram does
    not answer, the message is tried again after 1, 5, 15, 60, 240 ... minutes (the administrator chooses how many
    times on the Settings page); after the last try it is marked "failed" and can be sent again by hand,
  - the weekly report e-mail to the administrators (Monday),
  - rate alerts: the latest rates are checked every few minutes, so alerts fire even when nobody opens the site.

Every server process starts one worker thread. A message is "claimed" in the database before it is sent, so two
processes never send the same message twice. Tests call process_outbox() directly with a fake mail server.
"""

import os
import threading
import time
import traceback
from datetime import date

import mailer
import sms
import telegram

BACKOFF = [60, 300, 900, 3600, 14400, 43200, 86400, 86400, 86400, 86400]    # seconds before try 2, 3, 4 ...
INTERVAL = 20                                                                # seconds between two looks at the outbox


def process_outbox(store, smtp_class=None, opener=None, limit=20):
    """Send the messages that are due. Returns how many were handled (sent, retried or failed)."""
    store.release_stuck()
    rows = store.claim_due(limit)
    retries = store.site_int("mail_retries")
    for row in rows:
        attempts = (row.get("attempts") or 0) + 1
        try:
            if row.get("channel") in ("sms", "whatsapp"):               # version 1.5
                ok = sms.whatsapp_configured() if row["channel"] == "whatsapp" else sms.sms_configured()
                if sms.is_test_number(row["to_addr"]):
                    store.mail_attempted(row["id"], "not sent (test number)", "", attempts)
                    continue
                if not ok:
                    store.mail_attempted(row["id"], "kept (no SMS provider)", "", attempts)
                    continue
                if store.sms_sent_this_month() >= store.site_int("sms_month_limit"):
                    store.mail_attempted(row["id"], "kept (monthly SMS limit)", "", attempts)
                    continue
                sms.deliver(row, opener)
            elif row.get("channel") == "telegram":
                if not telegram.configured():
                    store.mail_attempted(row["id"], "kept (no Telegram bot)", "", attempts)
                    continue
                telegram.deliver(row, opener)
            else:
                if mailer.is_test_address(row["to_addr"]):
                    store.mail_attempted(row["id"], "not sent (test address)", "", attempts)
                    continue
                if not mailer.configured():
                    store.mail_attempted(row["id"], "kept (no mail server)", "", attempts)
                    continue
                mailer.deliver(store, row, smtp_class)
        except Exception as e:                       # the server did not take it: try again later, or give up
            if attempts > retries:
                store.mail_attempted(row["id"], "failed", str(e), attempts)
            else:
                store.mail_retry(row["id"], str(e), attempts, BACKOFF[min(attempts - 1, len(BACKOFF) - 1)])
            continue
        store.mail_attempted(row["id"], "sent", "", attempts)
    return len(rows)


def send_weekly_report(store, force=False, today=None):
    """Monday: one e-mail with the numbers of the last 7 days to every active administrator. Returns how many."""
    today = today or date.today()
    if not force:
        if not store.site("weekly_report") or today.weekday() != 0:
            return 0
        key = "weekly_report_sent"
        if store.setting(key) == today.isoformat():
            return 0
        store.set_setting(key, today.isoformat())
    w = store.week_report()
    lines = [f"The week from {w['since']} to {today.isoformat()}:", "",
             f"Visitors: {w['visitors']}", f"Calculations: {w['calculations']}", f"New accounts: {w['new_users']}",
             f"Saved calculations: {w['saved']}", f"Contact messages: {w['messages']}", f"QR code scans: {w['qr_scans']}",
             f"E-mails that failed: {w['emails_failed']}", f"Server errors: {w['errors']}", ""]
    if w["top"]:
        lines.append("Most used: " + ", ".join(f"{k} ({n})" for k, n in w["top"]))
    with store.connect() as c:
        admins = [r["email"] for r in c.execute("SELECT email FROM staff WHERE role = 'admin' AND active = 1")]
    for a in admins:
        mailer.send(store, a, store.site("site_name") + " - weekly report", "\n".join(lines), "weekly")
    return len(admins)


_LOOKED = {}


def run_scheduled(store, scheduled, today=None, force=False):
    """Version 1.5: jobs that run once a day or once a month. scheduled = [(name, function, seconds between looks)].
    The function decides itself whether there is work; when it did something, the time is kept in the settings
    (job.<name>) and shown on the launch page."""
    for name, fn, every in scheduled:
        if not force and time.time() - _LOOKED.get(name, 0) < every:
            continue
        _LOOKED[name] = time.time()
        try:
            if fn(today) if today else fn():
                store.job_ran(name)
        except Exception:
            store.log_error("job " + name, traceback.format_exc())


class Worker(threading.Thread):
    """One background thread per server process - or, since version 1.5, one separate process (worker.py)."""

    def __init__(self, store, fx=None, interval=INTERVAL, scheduled=(), mode="thread"):
        super().__init__(daemon=True, name="calcwise-jobs")
        self.store, self.fx, self.interval = store, fx, interval
        self.scheduled, self.mode = list(scheduled), mode
        self.stop = threading.Event()
        self.last_rates = self.last_beat = 0.0

    def run(self):
        while not self.stop.wait(self.interval):
            self.tick()

    def tick(self):
        try:
            process_outbox(self.store)
            if send_weekly_report(self.store):
                self.store.job_ran("weekly_report")
            run_scheduled(self.store, self.scheduled)
            if time.time() - self.last_beat > 300:          # version 1.5: the launch page shows that the worker lives
                self.last_beat = time.time()
                self.store.set_setting("worker.beat", f"{time.time():.0f}|{self.mode}")
            if self.fx is not None and time.time() - self.last_rates > max(600, self.fx.ttl):
                self.last_rates = time.time()
                try:
                    self.fx.latest()                 # new rates fire the rate alerts (fx.on_new_rates)
                except Exception:
                    pass
        except Exception:
            self.store.log_error("background", traceback.format_exc())


def start(store, fx=None, scheduled=()):
    """Start the worker unless switched off (tests, one-off scripts and - version 1.5 - web processes when the separate
    worker process runs set CALCWISE_WORKER=0)."""
    if os.environ.get("CALCWISE_WORKER", "1") == "0":
        return None
    w = Worker(store, fx, scheduled=scheduled)
    w.start()
    return w
