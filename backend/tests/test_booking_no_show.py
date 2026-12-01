"""FR-05.4 A confirmed customer who never came is recorded as a no-show."""

from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.rows import dict_row

from app.booking_jobs import mark_no_shows
from app.booking_rules import is_no_show

from .conftest import TEST_DATABASE_URL, create_user, run_sql
from .test_booking_changes import add_booking, notifications_of, row
from .test_checkout import world

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def ago(minutes):
    return datetime.now(UTC) - timedelta(minutes=minutes)


def run_job():
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=dict_row) as conn:
        return mark_no_shows(conn, datetime.now(UTC))


def test_the_rule():
    assert is_no_show(status="confirmed", starts_at=NOW - timedelta(minutes=30), now=NOW)
    assert is_no_show(status="confirmed", starts_at=NOW - timedelta(hours=3), now=NOW)
    assert not is_no_show(status="confirmed", starts_at=NOW - timedelta(minutes=29), now=NOW)
    assert not is_no_show(status="confirmed", starts_at=NOW + timedelta(hours=1), now=NOW)
    for status in ("pending", "arrived", "in_service", "completed", "cancelled", "no_show"):
        assert not is_no_show(status=status, starts_at=NOW - timedelta(hours=3), now=NOW)


def test_a_customer_who_never_came_is_recorded_and_the_time_is_free(client):
    w = world()
    mina, headers = create_user("customer", "Mina")
    nour, _ = create_user("customer", "Nour")
    start = ago(45)
    booking = add_booking(w, mina, starts_at=start, minutes=60)

    assert run_job() == 1
    assert row(booking)[0] == "no_show"
    listed = client.get("/api/v1/me/bookings", headers=headers).json()["items"][0]
    assert listed["status"] == "no_show"
    # Only active bookings block a staff member, so the time can be booked again.
    assert row(add_booking(w, nour, starts_at=start, minutes=60))[0] == "confirmed"


def test_the_deposit_stays_with_the_shop(client):
    w = world(modes=("pay_at_shop", "deposit"))
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(
        w, customer, starts_at=ago(60), paid=15000, method="bkash", mode="deposit", payment_status="paid"
    )
    assert run_job() == 1
    assert row(booking)[6] == "paid"
    assert run_sql("select status, refunded_poisha from payments where booking_id = %s", (booking,)) == [("paid", 0)]
    assert run_sql("select count(*) from refunds where booking_id = %s", (booking,)) == [(0,)]


def test_bookings_that_are_not_no_shows_are_left_alone(client):
    w = world()
    mina, _ = create_user("customer", "Mina")
    recent = add_booking(w, mina, starts_at=ago(20), minutes=5)
    upcoming = add_booking(w, mina, starts_at=ago(-60), minutes=5)
    arrived = add_booking(w, mina, starts_at=ago(120), minutes=5, status="arrived")
    pending = add_booking(w, mina, starts_at=ago(90), minutes=5, status="pending")
    done = add_booking(w, mina, starts_at=ago(240), minutes=5, status="completed")

    assert run_job() == 0
    assert [row(b)[0] for b in (recent, upcoming, arrived, pending, done)] == [
        "confirmed", "confirmed", "arrived", "pending", "completed",
    ]
    assert notifications_of(mina) == []


def test_running_it_twice_changes_nothing_more(client):
    w = world()
    customer, _ = create_user("customer", "Mina")
    add_booking(w, customer, starts_at=ago(90), minutes=5)
    add_booking(w, customer, starts_at=ago(60), minutes=5)
    assert run_job() == 2
    assert run_job() == 0
