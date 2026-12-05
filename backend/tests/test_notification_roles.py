"""C-08 part 2: owners and staff get their own wording for the types they receive."""

import json
from pathlib import Path

import pytest

from app import notifications
from app.notifications import ROLE_TEXT, TEXT, TYPES, render

from .conftest import create_user
from .test_notifications import call_notify

LOCALES = Path(__file__).resolve().parents[2] / "frontend" / "src" / "locales"
PARAMS = {"shop_name": "Rupa", "service_name": "Facial"}


class Recorder:
    def __init__(self):
        self.sent = []

    def send(self, *args):
        self.sent.append(args)


@pytest.fixture
def email(monkeypatch):
    recorder = Recorder()
    monkeypatch.setattr(notifications, "get_email_adapter", lambda: recorder)
    monkeypatch.setattr(notifications, "get_sms_adapter", lambda: Recorder())
    return recorder


def test_role_texts_cover_both_languages_and_only_known_types():
    for role, languages in ROLE_TEXT.items():
        assert set(languages) == {"en", "bn"}, role
        assert set(languages["en"]) == set(languages["bn"]) <= set(TYPES), role


def test_render_uses_the_text_of_the_role():
    assert render("en", "booking_cancelled", PARAMS, "owner") == "A booking for Facial at Rupa was cancelled."
    assert render("en", "booking_assigned", PARAMS, "staff") == (
        "A new booking for Facial at Rupa was given to you."
    )
    assert "Rupa" in render("bn", "booking_rescheduled", PARAMS, "owner")


def test_customers_and_unknown_roles_keep_the_plain_texts():
    for role in (None, "customer", "admin"):
        assert render("en", "booking_cancelled", PARAMS, role) == (
            "Your booking for Facial at Rupa was cancelled."
        )
    # A role with no text for the type falls back too (staff are never told of a cancel).
    assert render("en", "booking_cancelled", PARAMS, "staff") == render("en", "booking_cancelled", PARAMS)


def test_an_unknown_language_falls_back_to_english():
    assert render("fr", "booking_assigned", PARAMS, "owner") == render("en", "booking_assigned", PARAMS, "owner")
    assert render("fr", "slot_released", PARAMS, "customer") == TEXT["en"]["slot_released"].format(**PARAMS)


def test_the_page_texts_are_the_same_as_the_email_texts():
    for language in ("en", "bn"):
        file = LOCALES / language / "notifications.json"
        page = json.loads(file.read_text(encoding="utf-8"))["roleText"]
        for role, languages in ROLE_TEXT.items():
            for type, text in languages[language].items():
                assert page[role][type] == text.replace("{", "{{").replace("}", "}}"), (language, role, type)


def test_the_owner_email_uses_the_owner_wording(email):
    owner_id, _ = create_user("owner")
    call_notify(owner_id, "booking_cancelled", PARAMS)
    assert email.sent == [(f"{owner_id}@example.com", "Salon Platform", "A booking for Facial at Rupa was cancelled.")]


def test_the_staff_email_uses_the_staff_wording_in_bangla(email):
    from .conftest import run_sql

    staff_id, _ = create_user("staff")
    run_sql("update profiles set preferred_language = 'bn' where id = %s", (staff_id,))
    call_notify(staff_id, "booking_assigned", PARAMS)
    assert email.sent[0][2] == ROLE_TEXT["staff"]["bn"]["booking_assigned"].format(**PARAMS)


def test_the_customer_email_is_unchanged(email):
    customer_id, _ = create_user("customer")
    call_notify(customer_id, "booking_cancelled", PARAMS)
    assert email.sent[0][2] == "Your booking for Facial at Rupa was cancelled."
