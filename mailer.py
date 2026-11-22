"""
mailer.py - e-mails of CalcWise (version 3): password-reset links, rate alerts and answers to messages.

Every e-mail is first written to the table `outbox`, so the staff can see it in the back office. It is sent
only when a mail server is set with secrets (never in the code):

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
    """Write the e-mail to the outbox and send it when possible. Returns the outbox status."""
    site = store.site()
    body = f"{body}\n\n--\n{site.get('mail_signature', '')}\n{site.get('site_name', 'CalcWise')}"
    mid = store.queue_mail(to, subject, body, kind)
    if is_test_address(to):
        store.mail_done(mid, "not sent (test address)")
        return "not sent (test address)"
    if not configured():
        store.mail_done(mid, "kept (no mail server)")
        return "kept (no mail server)"
    msg = EmailMessage()
    msg["From"] = f"{site.get('mail_from_name', 'CalcWise')} <{os.environ['MAIL_FROM']}>"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", "587")), timeout=15) as s:
            s.starttls(context=ssl.create_default_context())
            if os.environ.get("SMTP_USER"):
                s.login(os.environ["SMTP_USER"], os.environ.get("SMTP_PASSWORD", ""))
            s.send_message(msg)
    except (OSError, smtplib.SMTPException) as e:
        store.mail_done(mid, "failed", str(e))
        return "failed"
    store.mail_done(mid, "sent")
    return "sent"
