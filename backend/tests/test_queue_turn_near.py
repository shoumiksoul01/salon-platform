"""FR-06.4 A waiting customer is told when their turn is close."""

import itertools
from datetime import UTC, datetime, timedelta

from .conftest import run_sql
from .test_booking_changes import notifications_of
from .test_booking_progress import add_booking, staff_login
from .test_checkout import world
from .test_owner_queue import STAFF_URL, URL, move, todays_early_booking, walk_in


HOURS = itertools.count(2)


def queue_up(w, name, status="waiting", minutes_ago=0, account=True):
    """A queue entry made straight in the database, so the test decides who is where. A customer with
    an account is a checked-in booking (its own hour, so the bookings do not overlap); a walk-in has
    neither. Returns (entry id, customer id or None)."""
    now = datetime.now(UTC)
    booking = customer = None
    if account:
        booking = add_booking(w, status="arrived", starts_in=-timedelta(hours=next(HOURS)))
        customer = run_sql("select customer_id from bookings where id = %s", (booking,))[0][0]
    entry = run_sql(
        "insert into queue_entries (shop_id, booking_id, customer_id, customer_name, status, is_walk_in, joined_at, started_at) "
        "values (%s, %s, %s, %s, %s, %s, %s, %s) returning id",
        (w["shop"], booking, customer, name, status, booking is None, now - timedelta(minutes=minutes_ago),
         now if status == "in_service" else None),
    )[0][0]
    return entry, customer


def turn_near(customer):
    return [n for n in notifications_of(customer) if n[0] == "queue_turn_near"]


def test_a_booked_customer_checked_in_first_in_line_is_told(client):
    w = world()
    booking = todays_early_booking(w)
    customer = run_sql("select customer_id from bookings where id = %s", (booking,))[0][0]
    data = client.post(f"{URL}/check-in", json={"booking_id": str(booking)}, headers=w["owner"]).json()
    entry = data["entries"][0]["id"]
    [(kind, params, booking_id)] = turn_near(customer)
    assert params == {"shop_name": "Glow Salon", "position": 1, "entry_id": entry}
    assert booking_id == booking


def test_the_customer_who_moves_up_is_told_once(client):
    w = world()
    first, _ = queue_up(w, "Aisha", minutes_ago=40)
    second, second_customer = queue_up(w, "Bina", minutes_ago=30)
    third, third_customer = queue_up(w, "Chandra", minutes_ago=20)
    fourth, fourth_customer = queue_up(w, "Dilara", minutes_ago=10)

    # Aisha is called: Bina is now number 1, Chandra number 2, Dilara number 3.
    assert move(client, w, first, "start").status_code == 200
    assert [n[1]["position"] for n in turn_near(second_customer)] == [1]
    assert [n[1]["position"] for n in turn_near(third_customer)] == [2]
    assert turn_near(fourth_customer) == []

    # Bina leaves: Chandra is number 1 (told already), Dilara number 2 (told now).
    assert move(client, w, second, "remove").status_code == 200
    assert len(turn_near(third_customer)) == 1
    assert [n[1]["position"] for n in turn_near(fourth_customer)] == [2]

    # Nothing changes for the ones already told when somebody finishes.
    assert move(client, w, first, "finish").status_code == 200
    assert [len(turn_near(c)) for c in (second_customer, third_customer, fourth_customer)] == [1, 1, 1]


def test_walk_ins_are_never_told(client):
    w = world()
    walk_ins = [queue_up(w, name, minutes_ago=ago, account=False)[0] for name, ago in (("Karim", 30), ("Selim", 25), ("Rafi", 20))]
    far, far_customer = queue_up(w, "Far", minutes_ago=10)  # number 4

    assert move(client, w, walk_ins[0], "remove").status_code == 200  # Far is number 3: too far back
    assert turn_near(far_customer) == []
    assert move(client, w, walk_ins[1], "remove").status_code == 200  # Far is number 2: told
    assert [n[1]["position"] for n in turn_near(far_customer)] == [2]
    # Only the customer with an account was ever told; the walk-ins have no one to tell.
    assert run_sql("select count(*) from notifications where type = 'queue_turn_near'") == [(1,)]


def test_a_staff_member_starting_someone_tells_the_next_ones(client):
    w = world()
    headers = staff_login(w)
    first, _ = queue_up(w, "Aisha", minutes_ago=30)
    second, second_customer = queue_up(w, "Bina", minutes_ago=20)
    assert client.post(f"{STAFF_URL}/{first}/start", headers=headers).status_code == 200
    assert [n[1]["position"] for n in turn_near(second_customer)] == [1]


def test_a_refused_step_tells_nobody(client):
    w = world()
    waiting, customer = queue_up(w, "Aisha", minutes_ago=10)
    refused = move(client, w, waiting, "finish")  # nobody is being served
    assert refused.status_code == 409
    assert turn_near(customer) == []
