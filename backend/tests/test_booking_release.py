"""FR-05.3 A booking that the customer never confirmed is released."""

from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.rows import dict_row

from app.booking_jobs import release_unconfirmed
from app.booking_rules import can_release

from .conftest import TEST_DATABASE_URL, create_user, run_sql
from .test_booking_changes import add_booking, notifications_of, owner_of, row
from .test_checkout import world

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)


def soon(minutes):
    return datetime.now(UTC) + timedelta(minutes=minutes)


def run_job():
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=dict_row) as conn:
        return release_unconfirmed(conn, datetime.now(UTC))


def rule(**changes):
    values = dict(
        status="confirmed", starts_at=NOW + timedelta(minutes=20),
        confirmation_requested_at=NOW - timedelta(hours=1), customer_confirmed_at=None, now=NOW,
    )
    return can_release(**{**values, **changes})


def test_the_rule():
    assert rule()
    assert rule(starts_at=NOW + timedelta(minutes=30))
    assert not rule(starts_at=NOW + timedelta(minutes=31))
    assert not rule(starts_at=NOW)  # already started: a no-show, not a release
    assert not rule(starts_at=NOW - timedelta(minutes=5))
    assert not rule(status="pending")
    assert not rule(status="arrived")
    assert not rule(confirmation_requested_at=None)  # the customer was never asked
    assert not rule(customer_confirmed_at=NOW)


def test_an_unconfirmed_booking_is_released_and_everyone_is_told(client):
    w = world()
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, starts_at=soon(20), requested=True)

    assert run_job() == 1
    status, _, _, cancelled_by, reason, hold, _ = row(booking)
    assert status == "cancelled" and cancelled_by == "system" and hold is None
    assert reason == "Released: the customer did not confirm"

    mine = [n[0] for n in notifications_of(customer)]
    assert mine == ["slot_released"]
    assert notifications_of(customer)[0][1] == {"shop_name": "Glow Salon", "service_name": "Haircut"}
    assert [n[0] for n in notifications_of(owner_of(w))] == ["booking_cancelled"]
    # The customer's own list shows who cancelled it.
    listed = client.get("/api/v1/me/bookings", headers=headers).json()["items"][0]
    assert listed["status"] == "cancelled" and listed["cancelled_by"] == "system"


def test_the_time_is_free_again(client):
    w = world()
    mina, _ = create_user("customer", "Mina")
    nour, _ = create_user("customer", "Nour")
    start = soon(20)
    add_booking(w, mina, starts_at=start, requested=True)
    assert run_job() == 1
    # The exclusion constraint no longer blocks the same staff member and time.
    again = add_booking(w, nour, starts_at=start)
    assert row(again)[0] == "confirmed"


def test_what_was_paid_is_given_back(client):
    w = world(modes=("pay_at_shop", "deposit"))
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(
        w, customer, starts_at=soon(20), requested=True, paid=15000, method="bkash",
        mode="deposit", payment_status="paid",
    )
    assert run_job() == 1
    assert row(booking)[6] == "refunded"
    assert run_sql("select status, refunded_poisha from payments where booking_id = %s", (booking,)) == [("refunded", 15000)]
    refunds = run_sql("select amount_poisha, status, created_by from refunds where booking_id = %s", (booking,))
    assert refunds == [(15000, "processed", None)]
    types = [n[0] for n in notifications_of(customer)]
    assert types == ["slot_released", "refund_issued"]
    assert notifications_of(customer)[1][1]["amount"] == "150"


def test_bookings_that_must_stay_are_left_alone(client):
    w = world()
    mina, _ = create_user("customer", "Mina")
    confirmed = add_booking(w, mina, starts_at=soon(10), minutes=5, requested=True)
    run_sql("update bookings set customer_confirmed_at = now() where id = %s", (confirmed,))
    never_asked = add_booking(w, mina, starts_at=soon(40), minutes=5)
    too_early = add_booking(w, mina, starts_at=soon(120), minutes=5, requested=True)
    started = add_booking(w, mina, starts_at=soon(-8), minutes=5, requested=True)
    pending = add_booking(w, mina, starts_at=soon(15), minutes=5, requested=True, status="pending")

    assert run_job() == 0
    assert [row(b)[0] for b in (confirmed, never_asked, too_early, started, pending)] == [
        "confirmed", "confirmed", "confirmed", "confirmed", "pending",
    ]
    assert notifications_of(mina) == []


def test_running_it_twice_changes_nothing_more(client):
    w = world()
    customer, _ = create_user("customer", "Mina")
    add_booking(w, customer, starts_at=soon(20), minutes=5, requested=True)
    add_booking(w, customer, starts_at=soon(27), minutes=5, requested=True)
    assert run_job() == 2
    assert run_job() == 0
    assert [n[0] for n in notifications_of(customer)] == ["slot_released", "slot_released"]
