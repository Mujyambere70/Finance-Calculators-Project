"""
sms.py - SMS and WhatsApp messages (CalcWise version 1.5).

Two providers can be used. Their keys are secrets of the server, never in the code:

    Africa's Talking (SMS, good prices in Rwanda, Kenya, Uganda, Tanzania, Nigeria ...)
        AT_USERNAME, AT_API_KEY, AT_SENDER (optional sender ID or short code)
        With AT_USERNAME=sandbox the messages go to the sandbox of Africa's Talking (free tests).
    Twilio (SMS everywhere, and WhatsApp)
        TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM (an SMS number, e.g. +15005550006)
        TWILIO_WHATSAPP_FROM (e.g. +14155238886, the WhatsApp sandbox number of Twilio)

SMS_PROVIDER=africastalking or twilio chooses one when both are set (default: Africa's Talking).

Every message goes through the outbox like an e-mail (channel "sms" or "whatsapp"), so the visitor never waits and a
message that the provider does not take is tried again later. SMS cost money, so the administrator sets a monthly
limit on the Settings page; above it the messages are kept and not sent.
"""

import base64
import json
import os
import re
import urllib.parse
import urllib.request

import phonenumbers

AT_URL = "https://api.africastalking.com/version1/messaging"
AT_SANDBOX_URL = "https://api.sandbox.africastalking.com/version1/messaging"
TWILIO_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
# fictional numbers (the 555-01xx range of North America and the drama ranges of the UK) are never sent to
TEST_NUMBERS = re.compile(r"^\+1\d{3}55501\d{2}$|^\+447700900\d{3}$|^\+44113496\d{4}$")


class SmsError(ValueError):
    pass


def provider():
    """'africastalking', 'twilio' or '' (no SMS)."""
    at = bool(os.environ.get("AT_USERNAME") and os.environ.get("AT_API_KEY"))
    tw = bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN") and os.environ.get("TWILIO_FROM"))
    choice = os.environ.get("SMS_PROVIDER", "").lower()
    if choice == "twilio" and tw:
        return "twilio"
    if choice == "africastalking" and at:
        return "africastalking"
    return "africastalking" if at else ("twilio" if tw else "")


def sms_configured():
    return bool(provider())


def whatsapp_configured():
    return bool(os.environ.get("TWILIO_ACCOUNT_SID") and os.environ.get("TWILIO_AUTH_TOKEN")
                and os.environ.get("TWILIO_WHATSAPP_FROM"))


def normalize(text, region="RW"):
    """A phone number in the E.164 form (+250788123456) or SmsError. Local numbers are read for the region."""
    text = (text or "").strip()
    if not text:
        raise SmsError("Please type your phone number.")
    try:
        num = phonenumbers.parse(text, None if text.startswith("+") else region)
    except phonenumbers.NumberParseException:
        raise SmsError("This is not a phone number. Write it with the country code, e.g. +250 788 123 456.")
    if not phonenumbers.is_valid_number(num):
        raise SmsError("This is not a phone number. Write it with the country code, e.g. +250 788 123 456.")
    if phonenumbers.number_type(num) not in (phonenumbers.PhoneNumberType.MOBILE,
                                             phonenumbers.PhoneNumberType.FIXED_LINE_OR_MOBILE):
        raise SmsError("Please use a mobile number - SMS cannot go to a landline.")
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.E164)


def is_test_number(number):
    return bool(TEST_NUMBERS.match(number or ""))


def masked(number):
    """+250 7•• ••• 456 - for pages and the back office."""
    if not number:
        return ""
    return number[:5] + " " + "•" * max(0, len(number) - 8) + " " + number[-3:]


def _post(url, data, headers, opener=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=headers, method="POST")
    with (opener or urllib.request.urlopen)(req, timeout=15) as r:
        return json.loads(r.read().decode() or "{}")


def _twilio(to, body, sender, opener=None):
    sid, token = os.environ["TWILIO_ACCOUNT_SID"], os.environ["TWILIO_AUTH_TOKEN"]
    auth = base64.b64encode(f"{sid}:{token}".encode()).decode()
    out = _post(TWILIO_URL.format(sid=urllib.parse.quote(sid)), {"To": to, "From": sender, "Body": body},
                {"Authorization": "Basic " + auth, "Accept": "application/json"}, opener)
    if not out.get("sid") or out.get("error_code"):
        raise OSError("Twilio did not take the message: " + str(out.get("message") or out.get("error_code") or out)[:200])
    return out["sid"]


def _africastalking(to, body, opener=None):
    user = os.environ["AT_USERNAME"]
    data = {"username": user, "to": to, "message": body}
    if os.environ.get("AT_SENDER"):
        data["from"] = os.environ["AT_SENDER"]
    out = _post(AT_SANDBOX_URL if user == "sandbox" else AT_URL, data,
                {"apiKey": os.environ["AT_API_KEY"], "Accept": "application/json"}, opener)
    rec = ((out.get("SMSMessageData") or {}).get("Recipients") or [{}])[0]
    if rec.get("statusCode") not in (100, 101, 102):                 # processed, sent, queued
        raise OSError("Africa's Talking did not take the message: " + str(rec.get("status") or out)[:200])
    return rec.get("messageId", "")


def deliver(row, opener=None):
    """Send one outbox row (channel sms or whatsapp). Raises OSError when the provider does not take it."""
    to, body = row["to_addr"], row["body"]
    if row.get("channel") == "whatsapp":
        return _twilio("whatsapp:" + to, body, "whatsapp:" + os.environ["TWILIO_WHATSAPP_FROM"].replace("whatsapp:", ""), opener)
    if provider() == "twilio":
        return _twilio(to, body, os.environ["TWILIO_FROM"], opener)
    return _africastalking(to, body, opener)


def short(subject, body, limit=300):
    """SMS are short: the subject and the first lines, at most `limit` characters."""
    text = (subject + ": " + " ".join(body.split())) if subject else " ".join(body.split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def queue(store, number, subject, body, channel="sms", kind="alert"):
    """Put an SMS or WhatsApp message in the outbox; the worker sends it (see jobs.process_outbox)."""
    return store.queue_mail(number, subject, short(subject, body), kind, channel=channel)
