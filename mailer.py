"""
mailer.py - e-mails of CalcWise: password-reset links, rate alerts, answers to messages and (version 1.4) the weekly
report for the administrators.

Version 1.4: nobody waits for the mail server any more. send() only writes the e-mail to the table `outbox` with the
status "queued" and returns at once; the background worker in jobs.py sends it a moment later and, if the mail
server does not answer, tries again later (1, 5, 15, 60, 240 minutes ...). Only after the last try is the e-mail
marked "failed". The staff can see every e-mail in the back office and send it again.

The mail server is set with secrets (never in the code):

    SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, MAIL_FROM

Addresses of the demo data and test domains (.example, .test, .invalid, .localhost, example.com/net/org)
are never sent to - they stay in the outbox with the status "not sent (test address)".
"""

import os
import smtplib
import ssl
from email.message import EmailMessage

TEST_DOMAINS = (".example", ".test", ".invalid", ".localhost", "@example.com", "@example.net", "@example.org")


def is_test_address(addr):
    a = (addr or "").lower().strip()
    return any(a.endswith(d) for d in TEST_DOMAINS)


def configured():
    return bool(os.environ.get("SMTP_HOST") and os.environ.get("MAIL_FROM"))


def send(store, to, subject, body, kind=""):
    """Put the e-mail in the outbox. Returns the outbox status: 'queued' (the worker sends it),
    'not sent (test address)' or 'kept (no mail server)'."""
    site = store.site()
    body = f"{body}\n\n--\n{site.get('mail_signature', '')}\n{site.get('site_name', 'CalcWise')}"
    mid = store.queue_mail(to, subject, body, kind)
    if is_test_address(to):
        store.mail_done(mid, "not sent (test address)")
        return "not sent (test address)"
    if not configured():
        store.mail_done(mid, "kept (no mail server)")
        return "kept (no mail server)"
    return "queued"


def deliver(store, row, smtp_class=None):
    """Send one e-mail of the outbox now. Raises OSError / SMTPException when the server does not take it."""
    site = store.site()
    msg = EmailMessage()
    msg["From"] = f"{site.get('mail_from_name', 'CalcWise')} <{os.environ['MAIL_FROM']}>"
    msg["To"] = row["to_addr"]
    msg["Subject"] = row["subject"]
    msg.set_content(row["body"])
    smtp_class = smtp_class or smtplib.SMTP
    with smtp_class(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=15) as s:
        s.starttls(context=ssl.create_default_context())
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
        s.send_message(msg)
