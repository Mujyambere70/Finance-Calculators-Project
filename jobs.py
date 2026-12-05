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
            if row.get("channel") == "telegram":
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


class Worker(threading.Thread):
    """One background thread per server process."""

    def __init__(self, store, fx=None, interval=INTERVAL):
        super().__init__(daemon=True, name="calcwise-jobs")
        self.store, self.fx, self.interval = store, fx, interval
        self.stop = threading.Event()
        self.last_rates = 0.0

    def run(self):
        while not self.stop.wait(self.interval):
            self.tick()

    def tick(self):
        try:
            process_outbox(self.store)
            send_weekly_report(self.store)
            if self.fx is not None and time.time() - self.last_rates > max(600, self.fx.ttl):
                self.last_rates = time.time()
                try:
                    self.fx.latest()                 # new rates fire the rate alerts (fx.on_new_rates)
                except Exception:
                    pass
        except Exception:
            self.store.log_error("background", traceback.format_exc())


def start(store, fx=None):
    """Start the worker unless switched off (tests and one-off scripts set CALCWISE_WORKER=0)."""
    if os.environ.get("CALCWISE_WORKER", "1") == "0":
        return None
    w = Worker(store, fx)
    w.start()
    return w
