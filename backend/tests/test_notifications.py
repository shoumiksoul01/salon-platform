import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg.rows import dict_row

from app import notifications
from app.notifications import TEXT, TYPES, notify, render

from .conftest import TEST_DATABASE_URL, create_user, run_sql

URL = "/api/v1/me/notifications"


class Recorder:
    """Stands in for an email or SMS adapter."""

    def __init__(self, fail=False):
        self.sent = []
        self.fail = fail

    def send(self, *args):
        if self.fail:
            raise RuntimeError("gateway down")
        self.sent.append(args)


@pytest.fixture
def outbox(monkeypatch):
    email, sms = Recorder(), Recorder()
    monkeypatch.setattr(notifications, "get_email_adapter", lambda: email)
    monkeypatch.setattr(notifications, "get_sms_adapter", lambda: sms)
    return email, sms


def call_notify(*args, **kwargs):
    """notify() on its own connection, committed like a finished request."""
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=dict_row) as conn:
        return notify(conn, *args, **kwargs)


def add_row(user_id, type="booking_confirmed", *, is_read=False, minutes_ago=0, params=None):
    return run_sql(
        "insert into notifications (user_id, type, params, is_read, created_at) "
        "values (%s, %s, %s::jsonb, %s, %s) returning id",
        (
            user_id,
            type,
            "{}" if params is None else json.dumps(params),
            is_read,
            datetime.now(UTC) - timedelta(minutes=minutes_ago),
        ),
    )[0][0]


# --- the texts ---------------------------------------------------------------------


def test_every_type_has_an_english_and_a_bangla_text():
    assert set(TEXT["en"]) == set(TYPES) == set(TEXT["bn"])


def test_render_fills_params_and_tolerates_missing_ones():
    text = render("en", "payment_received", {"amount": 500, "shop_name": "Rupa"})
    assert text == "We received your payment of ৳500 for Rupa."
    assert render("en", "slot_released", {}) == "Your time at  was released."
    assert "Rupa" in render("bn", "booking_confirmed", {"shop_name": "Rupa", "service_name": "x"})
    assert render("fr", "slot_released", {"shop_name": "A"}) == render(
        "en", "slot_released", {"shop_name": "A"}
    )


# --- notify() ----------------------------------------------------------------------


def test_notify_stores_the_row_and_emails_the_user(outbox):
    email, sms = outbox
    user_id, _ = create_user("customer")
    params = {"shop_name": "Rupa Beauty Lounge", "service_name": "Haircut"}

    notification_id = call_notify(user_id, "booking_confirmed", params)

    row = run_sql(
        "select user_id, type, params, booking_id, is_read from notifications where id = %s",
        (notification_id,),
    )[0]
    assert row == (user_id, "booking_confirmed", params, None, False)
    assert email.sent == [
        (f"{user_id}@example.com", "Salon Platform", "Rupa Beauty Lounge confirmed your booking for Haircut.")
    ]
    assert sms.sent == []  # not an urgent type


def test_notify_uses_the_users_language(outbox):
    email, _ = outbox
    user_id, _ = create_user("customer")
    run_sql("update profiles set preferred_language = 'bn' where id = %s", (user_id,))

    call_notify(user_id, "slot_released", {"shop_name": "রূপা"})

    to, subject, body = email.sent[0]
    assert subject == "সেলুন প্ল্যাটফর্ম"
    assert body == "রূপা-এ আপনার সময়টি ছেড়ে দেওয়া হয়েছে।"


def test_urgent_types_also_go_by_sms(outbox):
    email, sms = outbox
    user_id, _ = create_user("customer", phone="01711111111")

    call_notify(user_id, "queue_turn_near", {"shop_name": "Rupa", "position": 2})

    assert len(email.sent) == 1
    assert sms.sent == [("01711111111", "Your turn at Rupa is close. You are number 2 in the line.")]


def test_no_sms_without_a_phone(outbox):
    _, sms = outbox
    user_id, _ = create_user("customer")
    call_notify(user_id, "confirm_request", {"shop_name": "Rupa", "service_name": "Facial"})
    assert sms.sent == []


def test_notify_links_the_booking(outbox):
    user_id, _ = create_user("customer")
    owner_id, _ = create_user("owner")
    shop_id = run_sql(
        "insert into shops (owner_id, name, phone) values (%s, 'Glow', '01711111111') returning id",
        (owner_id,),
    )[0][0]
    staff_id = run_sql(
        "insert into staff (shop_id, full_name, phone) values (%s, 'Rina', '01712345678') returning id",
        (shop_id,),
    )[0][0]
    start = datetime.now(UTC) + timedelta(days=2)
    booking_id = run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, "
        "subtotal_poisha, total_poisha, payment_method) "
        "values (%s, %s, %s, %s, %s, 'confirmed', 50000, 50000, 'pay_at_shop') returning id",
        (shop_id, user_id, staff_id, start, start + timedelta(minutes=30)),
    )[0][0]

    notification_id = call_notify(user_id, "booking_confirmed", {}, booking_id=booking_id)

    stored = run_sql("select booking_id from notifications where id = %s", (notification_id,))
    assert stored == [(booking_id,)]


def test_failing_adapters_do_not_break_notify(monkeypatch, caplog):
    monkeypatch.setattr(notifications, "get_email_adapter", lambda: Recorder(fail=True))
    monkeypatch.setattr(notifications, "get_sms_adapter", lambda: Recorder(fail=True))
    user_id, _ = create_user("customer", phone="01711111111")

    with caplog.at_level(logging.ERROR, logger="salon.notifications"):
        notification_id = call_notify(user_id, "queue_turn_near", {"shop_name": "A", "position": 1})

    assert run_sql("select count(*) from notifications where id = %s", (notification_id,)) == [(1,)]
    ours = [r for r in caplog.records if r.name == "salon.notifications"]
    assert len(ours) == 2  # one for the email, one for the SMS


def test_unknown_type_is_refused(outbox):
    user_id, _ = create_user("customer")
    with pytest.raises(ValueError):
        call_notify(user_id, "made_up")
    assert run_sql("select count(*) from notifications") == [(0,)]


def test_default_adapters_only_log(monkeypatch, caplog):
    notifications.get_email_adapter.cache_clear()
    monkeypatch.delenv("EMAIL_BACKEND", raising=False)
    user_id, _ = create_user("customer")
    with caplog.at_level(logging.INFO, logger="salon.notifications"):
        call_notify(user_id, "slot_released", {"shop_name": "Rupa"})
    assert any("EMAIL to=" in record.getMessage() for record in caplog.records)
    notifications.get_email_adapter.cache_clear()


# --- GET /me/notifications ---------------------------------------------------------


def test_login_is_needed(client):
    assert client.get(URL).status_code == 401
    assert client.get(f"{URL}/unread-count").status_code == 401
    assert client.put(f"{URL}/read-all").status_code == 401
    assert client.put(f"{URL}/{uuid.uuid4()}/read").status_code == 401


def test_empty_list(client):
    _, headers = create_user("customer")
    assert client.get(URL, headers=headers).json() == {
        "items": [],
        "total": 0,
        "unread": 0,
        "limit": 20,
        "offset": 0,
    }


def test_lists_only_my_notifications_newest_first(client):
    me, headers = create_user("customer")
    other, _ = create_user("customer")
    old = add_row(me, "booking_confirmed", minutes_ago=60, is_read=True)
    new = add_row(me, "queue_turn_near", minutes_ago=5, params={"shop_name": "Rupa", "position": 3})
    add_row(other, "booking_confirmed")

    body = client.get(URL, headers=headers).json()
    assert body["total"] == 2 and body["unread"] == 1
    first, second = body["items"]
    assert [first["id"], second["id"]] == [str(new), str(old)]
    assert first["user_id"] == str(me)
    assert first["type"] == "queue_turn_near"
    assert first["params"] == {"shop_name": "Rupa", "position": 3}
    assert first["booking_id"] is None and first["is_read"] is False
    assert first["created_at"].endswith("Z")
    assert second["is_read"] is True


def test_filter_and_pagination(client):
    me, headers = create_user("customer")
    ids = [add_row(me, minutes_ago=m, is_read=(m == 20)) for m in (10, 20, 30)]

    unread = client.get(URL, headers=headers, params={"unread_only": "true"}).json()
    assert unread["total"] == 2 and unread["unread"] == 2
    assert [i["id"] for i in unread["items"]] == [str(ids[0]), str(ids[2])]

    page = client.get(URL, headers=headers, params={"limit": 2}).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    rest = client.get(URL, headers=headers, params={"limit": 2, "offset": 2}).json()
    assert [i["id"] for i in rest["items"]] == [str(ids[2])]

    assert client.get(URL, headers=headers, params={"limit": 101}).status_code == 422
    assert client.get(URL, headers=headers, params={"offset": -1}).status_code == 422


def test_every_role_has_notifications(client):
    for role in ("owner", "staff", "admin"):
        user_id, headers = create_user(role)
        add_row(user_id, "review_received")
        assert client.get(URL, headers=headers).json()["total"] == 1


# --- unread count and marking as read ----------------------------------------------


def test_unread_count(client):
    me, headers = create_user("customer")
    add_row(me)
    add_row(me)
    add_row(me, is_read=True)
    assert client.get(f"{URL}/unread-count", headers=headers).json() == {"unread": 2}


def test_mark_one_read(client):
    me, headers = create_user("customer")
    one = add_row(me)
    two = add_row(me)

    response = client.put(f"{URL}/{one}/read", headers=headers)
    assert response.status_code == 200
    assert response.json()["id"] == str(one) and response.json()["is_read"] is True
    # Doing it again is fine.
    assert client.put(f"{URL}/{one}/read", headers=headers).status_code == 200

    assert client.get(f"{URL}/unread-count", headers=headers).json() == {"unread": 1}
    assert run_sql("select is_read from notifications where id = %s", (two,)) == [(False,)]


def test_cannot_mark_someone_elses_or_a_missing_notification(client):
    me, headers = create_user("customer")
    other, _ = create_user("customer")
    theirs = add_row(other)

    for target in (theirs, uuid.uuid4()):
        response = client.put(f"{URL}/{target}/read", headers=headers)
        assert response.status_code == 404
        assert response.json()["code"] == "notification_not_found"
    assert run_sql("select is_read from notifications where id = %s", (theirs,)) == [(False,)]
    assert client.put(f"{URL}/not-a-uuid/read", headers=headers).status_code == 422


def test_mark_all_read_touches_only_my_rows(client):
    me, headers = create_user("customer")
    other, other_headers = create_user("customer")
    add_row(me)
    add_row(me)
    add_row(me, is_read=True)
    add_row(other)

    assert client.put(f"{URL}/read-all", headers=headers).json() == {"updated": 2}
    assert client.get(f"{URL}/unread-count", headers=headers).json() == {"unread": 0}
    assert client.get(f"{URL}/unread-count", headers=other_headers).json() == {"unread": 1}
    assert client.put(f"{URL}/read-all", headers=headers).json() == {"updated": 0}
