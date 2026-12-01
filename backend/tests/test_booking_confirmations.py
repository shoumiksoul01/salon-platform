"""FR-05.1 The shop asks the customer to confirm that they are coming."""

from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.rows import dict_row

from app.booking_rules import can_request_confirmation
from app.routers.booking_confirmations import request_due_confirmations

from .conftest import TEST_DATABASE_URL, create_user, run_sql
from .test_booking_changes import add_booking, notifications_of
from .test_checkout import world

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def soon(hours):
    return datetime.now(UTC) + timedelta(hours=hours)


def ask(client, w, booking, headers=None):
    return client.post(f"/api/v1/shops/me/bookings/{booking}/request_confirmation", headers=headers or w["owner"])


def setup(hours=5, **kwargs):
    w = world()
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, starts_at=soon(hours), **kwargs)
    return w, customer, headers, booking


def rule(**changes):
    values = dict(
        status="confirmed", starts_at=NOW + timedelta(hours=5),
        confirmation_requested_at=None, customer_confirmed_at=None, now=NOW,
    )
    return can_request_confirmation(**{**values, **changes})


def test_the_rule():
    assert rule()
    assert rule(starts_at=NOW + timedelta(hours=24))
    assert not rule(starts_at=NOW + timedelta(hours=25))
    assert not rule(starts_at=NOW)
    assert not rule(starts_at=NOW - timedelta(minutes=1))
    assert not rule(status="pending")
    assert not rule(confirmation_requested_at=NOW)
    assert not rule(customer_confirmed_at=NOW)


def test_owner_asks_and_the_customer_is_told(client):
    w, customer, headers, booking = setup()
    listed = client.get("/api/v1/shops/me/bookings", headers=w["owner"]).json()["items"][0]
    assert listed["can_request_confirmation"] is True and listed["confirmation_requested_at"] is None

    response = ask(client, w, booking)
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "confirmed" and data["can_request_confirmation"] is False
    assert data["confirmation_requested_at"].endswith("Z") and data["customer_confirmed_at"] is None

    rows = notifications_of(customer)
    assert len(rows) == 1 and rows[0][0] == "confirm_request" and rows[0][2] == booking
    assert rows[0][1] == {"shop_name": "Glow Salon", "service_name": "Haircut"}
    # The customer's own list now lets them answer (FR-05.2).
    mine = client.get("/api/v1/me/bookings", headers=headers).json()["items"][0]
    assert mine["can_confirm"] is True


def test_cannot_ask_too_early_too_late_or_when_not_confirmed(client):
    for hours, kwargs in ((72, {}), (-1, {}), (5, {"status": "pending"}), (5, {"status": "cancelled"})):
        w, customer, _, booking = setup(hours, **kwargs)
        response = ask(client, w, booking)
        assert response.status_code == 409 and response.json()["code"] == "invalid_status"
        assert notifications_of(customer) == []
        assert run_sql("select confirmation_requested_at from bookings where id = %s", (booking,)) == [(None,)]


def test_asking_twice_is_refused(client):
    w, customer, _, booking = setup()
    assert ask(client, w, booking).status_code == 200
    again = ask(client, w, booking)
    assert again.status_code == 409 and again.json()["code"] == "invalid_status"
    assert len(notifications_of(customer)) == 1


def test_only_the_owner_of_that_shop_can_ask(client):
    w, other = world(), world()
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, starts_at=soon(5))
    wrong_shop = ask(client, other, booking)
    assert wrong_shop.status_code == 404 and wrong_shop.json()["code"] == "booking_not_found"
    assert ask(client, w, booking, headers).status_code == 403


def test_due_requests_follow_the_shops_lead_hours(client):
    w = world()
    run_sql("update shops set confirmation_lead_hours = 3 where id = %s", (w["shop"],))
    mina, _ = create_user("customer", "Mina")
    due = add_booking(w, mina, starts_at=soon(2))
    add_booking(w, mina, starts_at=soon(5))  # too far away
    asked = add_booking(w, mina, starts_at=soon(1), requested=True)  # asked already
    add_booking(w, mina, starts_at=soon(-1))  # already started
    add_booking(w, mina, starts_at=soon(2.75), status="pending")  # not confirmed

    with psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=dict_row) as conn:
        assert request_due_confirmations(conn, datetime.now(UTC)) == 1
        assert request_due_confirmations(conn, datetime.now(UTC)) == 0

    ids = {row[0] for row in run_sql("select id from bookings where confirmation_requested_at is not null")}
    assert ids == {due, asked}
    assert run_sql("select count(*) from notifications where type = 'confirm_request'") == [(1,)]


def confirm(client, headers, booking):
    return client.post(f"/api/v1/me/bookings/{booking}/confirm", headers=headers)


def test_customer_confirms_after_being_asked(client):
    w, customer, headers, booking = setup(requested=True)
    mine = client.get("/api/v1/me/bookings", headers=headers).json()["items"][0]
    assert mine["can_confirm"] is True and mine["customer_confirmed_at"] is None

    response = confirm(client, headers, booking)
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(booking) and data["status"] == "confirmed" and data["can_confirm"] is False
    assert data["customer_confirmed_at"].endswith("Z")
    assert run_sql("select customer_confirmed_at is not null from bookings where id = %s", (booking,)) == [(True,)]

    # The owner sees the answer and can no longer ask.
    listed = client.get("/api/v1/shops/me/bookings", headers=w["owner"]).json()["items"][0]
    assert listed["customer_confirmed_at"] is not None and listed["can_request_confirmation"] is False


def test_the_full_flow_ask_then_confirm(client):
    w, customer, headers, booking = setup()
    assert confirm(client, headers, booking).status_code == 409  # not asked yet
    assert ask(client, w, booking).status_code == 200
    assert confirm(client, headers, booking).status_code == 200


def test_cannot_confirm_when_not_asked_twice_or_not_confirmed(client):
    for kwargs in ({}, {"requested": True, "status": "pending"}, {"requested": True, "status": "cancelled"}):
        _, _, headers, booking = setup(**kwargs)
        response = confirm(client, headers, booking)
        assert response.status_code == 409 and response.json()["code"] == "invalid_status"
        assert run_sql("select customer_confirmed_at from bookings where id = %s", (booking,)) == [(None,)]

    _, _, headers, booking = setup(requested=True)
    assert confirm(client, headers, booking).status_code == 200
    again = confirm(client, headers, booking)
    assert again.status_code == 409 and again.json()["code"] == "invalid_status"


def test_only_the_customer_of_that_booking_can_confirm(client):
    w, customer, headers, booking = setup(requested=True)
    _, stranger = create_user("customer", "Rafi")
    wrong = confirm(client, stranger, booking)
    assert wrong.status_code == 404 and wrong.json()["code"] == "booking_not_found"
    assert confirm(client, w["owner"], booking).status_code == 403
    assert run_sql("select customer_confirmed_at from bookings where id = %s", (booking,)) == [(None,)]
    assert client.post(f"/api/v1/me/bookings/{booking}/confirm").status_code == 401
