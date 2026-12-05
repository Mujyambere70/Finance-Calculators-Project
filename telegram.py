"""
telegram.py - rate alerts in Telegram (version 1.4).

How a visitor connects Telegram:
  1. My account -> "Connect Telegram" shows a code like CW7K2M9QXA and a link t.me/<bot>?start=CW7K2M9QXA
  2. The visitor opens the link and presses Start. Telegram sends "/start CW7K2M9QXA" to CalcWise
     (the webhook /telegram/<secret>), CalcWise finds the account with this code and keeps the chat number.
  3. From now on rate alerts also go to this chat (or only to it - the visitor chooses).

Secrets (never in the code):  TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_NAME (without @), TELEGRAM_WEBHOOK_SECRET.
Without them the Telegram part of the site is simply hidden. Messages go through the same outbox as e-mails,
so a Telegram that does not answer is tried again later.
"""

import json
import os
import urllib.request

API = "https://api.telegram.org/bot{token}/{method}"


def configured():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_BOT_NAME"))


def bot_name():
    return os.environ.get("TELEGRAM_BOT_NAME", "").lstrip("@")


def webhook_secret():
    return os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")


def call(method, payload, opener=None):
    """POST to the Bot API. Raises OSError / ValueError when Telegram does not accept it."""
    req = urllib.request.Request(API.format(token=os.environ["TELEGRAM_BOT_TOKEN"], method=method),
                                 data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    with (opener or urllib.request.urlopen)(req, timeout=10) as r:  # nosec B310 - fixed https:// address
        data = json.loads(r.read().decode("utf-8"))
    if not data.get("ok"):
        raise ValueError(data.get("description") or "Telegram did not accept the message")
    return data


def deliver(row, opener=None):
    """Send one Telegram message of the outbox (to_addr = 'tg:<chat id>')."""
    chat = row["to_addr"][3:]
    text = (row["subject"] + "\n\n" + row["body"])[:4000]
    call("sendMessage", {"chat_id": chat, "text": text, "disable_web_page_preview": True}, opener)


def queue(store, chat_id, subject, body, kind="alert"):
    """Put a Telegram message in the outbox; the worker sends it."""
    return store.queue_mail(f"tg:{chat_id}", subject, body[:3500], kind, channel="telegram")
