"""C-08 Send notifications: one place that every feature calls.

    from ..notifications import notify

    notify(conn, customer_id, "booking_confirmed",
           {"shop_name": "Rupa Beauty Lounge", "service_name": "Haircut"}, booking_id=booking_id)

What it does:
  1. in-app: inserts a row into `notifications` (the page builds the text from type and params,
     so the row holds no text). This is always done, in the caller's transaction.
  2. email: sends the same news to the user's email (Bangla or English, by preferred_language).
  3. SMS: only for the urgent types in SMS_TYPES, through a fake adapter that writes to the log
     until a paid gateway exists.

Email and SMS are best effort: a failure is logged and never breaks the request that called
notify(). Call notify() as the last step of a request, because the email goes out at once while
the database commit happens when the request ends.
"""

import logging
import smtplib
import uuid
from collections import defaultdict
from email.message import EmailMessage
from functools import lru_cache
from typing import Protocol

from psycopg import Connection
from psycopg.types.json import Jsonb

from .config import get_settings

log = logging.getLogger("salon.notifications")

TYPES = (
    "booking_requested",
    "booking_confirmed",
    "booking_rejected",
    "booking_cancelled",
    "booking_rescheduled",
    "booking_assigned",
    "confirm_request",
    "slot_released",
    "payment_received",
    "refund_issued",
    "queue_turn_near",
    "queue_wait_changed",
    "review_received",
)

# Short, time-critical news also goes by SMS.
SMS_TYPES = ("confirm_request", "queue_turn_near")

# Texts for email and SMS: {language: {type: text}}. Placeholders are the `params` keys; a missing
# key becomes an empty string. The first 8 customer texts are the same as in
# frontend/src/locales/*/notifications.json.
TEXT = {
    "en": {
        "booking_requested": "Your booking request for {service_name} at {shop_name} was sent. The shop will reply soon.",
        "booking_confirmed": "{shop_name} confirmed your booking for {service_name}.",
        "booking_rejected": "{shop_name} could not accept your booking for {service_name}.",
        "booking_cancelled": "Your booking for {service_name} at {shop_name} was cancelled.",
        "booking_rescheduled": "Your booking for {service_name} at {shop_name} was moved to a new time.",
        "booking_assigned": "You have a new booking for {service_name}.",
        "confirm_request": "Please confirm that you are coming for {service_name} at {shop_name}.",
        "slot_released": "Your time at {shop_name} was released.",
        "payment_received": "We received your payment of ৳{amount} for {shop_name}.",
        "refund_issued": "Your refund of ৳{amount} from {shop_name} was sent.",
        "queue_turn_near": "Your turn at {shop_name} is close. You are number {position} in the line.",
        "queue_wait_changed": "The wait at {shop_name} changed. It is now about {minutes} min.",
        "review_received": "A customer left a new review for {shop_name}.",
    },
    "bn": {
        "booking_requested": "{shop_name}-এ {service_name}-এর বুকিং অনুরোধ পাঠানো হয়েছে। সেলুন শিগগিরই জানাবে।",
        "booking_confirmed": "{shop_name} আপনার {service_name} বুকিং নিশ্চিত করেছে।",
        "booking_rejected": "{shop_name} আপনার {service_name} বুকিং গ্রহণ করতে পারেনি।",
        "booking_cancelled": "{shop_name}-এ আপনার {service_name} বুকিং বাতিল হয়েছে।",
        "booking_rescheduled": "{shop_name}-এ আপনার {service_name} বুকিং নতুন সময়ে সরানো হয়েছে।",
        "booking_assigned": "{service_name}-এর জন্য আপনার একটি নতুন বুকিং আছে।",
        "confirm_request": "{shop_name}-এ {service_name}-এর জন্য আপনি আসছেন কি না নিশ্চিত করুন।",
        "slot_released": "{shop_name}-এ আপনার সময়টি ছেড়ে দেওয়া হয়েছে।",
        "payment_received": "{shop_name}-এর জন্য আপনার ৳{amount} পেমেন্ট পাওয়া গেছে।",
        "refund_issued": "{shop_name} থেকে আপনার ৳{amount} ফেরত পাঠানো হয়েছে।",
        "queue_turn_near": "{shop_name}-এ আপনার পালা কাছে এসেছে। আপনি লাইনে {position} নম্বরে আছেন।",
        "queue_wait_changed": "{shop_name}-এ অপেক্ষার সময় বদলেছে। এখন প্রায় {minutes} মিনিট।",
        "review_received": "{shop_name}-এর জন্য একজন গ্রাহক নতুন রিভিউ দিয়েছেন।",
    },
}
# Owners and staff receive some types too, and those texts are worded for them (the plain texts
# above say "your booking"). {role: {language: {type: text}}}. A type with no text here for
# the role falls back to TEXT. The page has the same texts in
# frontend/src/locales/*/notifications.json (`roleText`); test_notification_roles.py checks that.
ROLE_TEXT = {
    "owner": {
        "en": {
            "booking_assigned": "You have a new booking for {service_name} at {shop_name}.",
            "booking_cancelled": "A booking for {service_name} at {shop_name} was cancelled.",
            "booking_rescheduled": "A customer moved a booking for {service_name} at {shop_name} to a new time.",
            "review_received": "A customer left a new review for {shop_name}. You can reply to it on the Reviews page.",
        },
        "bn": {
            "booking_assigned": "{shop_name}-এ {service_name}-এর জন্য আপনার একটি নতুন বুকিং এসেছে।",
            "booking_cancelled": "{shop_name}-এ {service_name}-এর একটি বুকিং বাতিল হয়েছে।",
            "booking_rescheduled": "একজন গ্রাহক {shop_name}-এ {service_name}-এর একটি বুকিং নতুন সময়ে সরিয়েছেন।",
            "review_received": "{shop_name}-এর জন্য একজন গ্রাহক নতুন রিভিউ দিয়েছেন। রিভিউ পাতা থেকে উত্তর দিতে পারেন।",
        },
    },
    "staff": {
        "en": {
            "booking_assigned": "A new booking for {service_name} at {shop_name} was given to you.",
        },
        "bn": {
            "booking_assigned": "{shop_name}-এ {service_name}-এর একটি নতুন বুকিং আপনাকে দেওয়া হয়েছে।",
        },
    },
}
SUBJECT = {"en": "Salon Platform", "bn": "সেলুন প্ল্যাটফর্ম"}


def render(language: str, type: str, params: dict, role: str | None = None) -> str:
    """The notification text in a language, for the role that gets it (owner and staff have their
    own wording for some types). Missing params become empty strings."""
    language = language if language in TEXT else "en"
    template = ROLE_TEXT.get(role, {}).get(language, {}).get(type) or TEXT[language][type]
    return template.format_map(defaultdict(str, params))


# --- adapters ------------------------------------------------------------------


class EmailAdapter(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmsAdapter(Protocol):
    def send(self, to: str, body: str) -> None: ...


class LogEmailAdapter:
    """Writes the email into the server log. Nothing leaves the computer."""

    def send(self, to: str, subject: str, body: str) -> None:
        log.info("EMAIL to=%s subject=%s body=%s", to, subject, body)


class SmtpEmailAdapter:
    """Sends through any SMTP server (STARTTLS), using only the standard library."""

    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender

    def send(self, to: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(self.host, self.port, timeout=10) as server:
            server.starttls()
            if self.user:
                server.login(self.user, self.password)
            server.send_message(message)


class FakeSmsAdapter:
    """No SMS gateway yet: writes the message into the server log."""

    def send(self, to: str, body: str) -> None:
        log.info("SMS to=%s body=%s", to, body)


@lru_cache
def get_email_adapter() -> EmailAdapter:
    settings = get_settings()
    if settings.email_backend == "smtp" and settings.smtp_host and settings.email_from:
        return SmtpEmailAdapter(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_user,
            settings.smtp_password,
            settings.email_from,
        )
    if settings.email_backend == "smtp":
        log.warning("EMAIL_BACKEND=smtp but SMTP_HOST or EMAIL_FROM is empty; logging emails")
    return LogEmailAdapter()


@lru_cache
def get_sms_adapter() -> SmsAdapter:
    return FakeSmsAdapter()


# --- the one function other features call ---------------------------------------


def notify(
    conn: Connection,
    user_id: uuid.UUID,
    type: str,
    params: dict | None = None,
    booking_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Creates the in-app notification and sends the email (and the SMS for urgent types)."""
    if type not in TYPES:
        raise ValueError(f"Unknown notification type: {type}")
    params = params or {}

    row = conn.execute(
        """
        insert into notifications (user_id, type, params, booking_id)
        values (%s, %s, %s, %s)
        returning id
        """,
        (user_id, type, Jsonb(params), booking_id),
    ).fetchone()

    _deliver_outside(conn, user_id, type, params)
    return row["id"]


def _deliver_outside(conn: Connection, user_id: uuid.UUID, type: str, params: dict) -> None:
    """Email and SMS. Never raises: the in-app row is what counts."""
    try:
        # A savepoint, so a failed lookup cannot abort the caller's transaction.
        with conn.transaction():
            person = conn.execute(
                """
                select p.phone, p.preferred_language, p.role, u.email
                from profiles p
                left join auth.users u on u.id = p.id
                where p.id = %s
                """,
                (user_id,),
            ).fetchone()
        if person is None:
            return
        language = person["preferred_language"] or "en"
        text = render(language, type, params, person["role"])
        if person["email"]:
            try:
                get_email_adapter().send(person["email"], SUBJECT[language], text)
            except Exception:
                log.exception("Could not send the %s email", type)
        if type in SMS_TYPES and person["phone"]:
            try:
                get_sms_adapter().send(person["phone"], text)
            except Exception:
                log.exception("Could not send the %s SMS", type)
    except Exception:
        log.exception("Could not deliver the %s notification outside the app", type)
