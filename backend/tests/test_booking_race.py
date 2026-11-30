"""Two people book the same slot at the same moment: exactly one wins (FR-03.3).

The exclusion constraint bookings_no_double_booking in the database is the judge, so these
tests use real parallel requests and a real PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

from app.routers import checkout

from .conftest import create_user, run_sql
from .test_checkout import add_staff, body, iso, slot, world, URL


def fire(client, w, people, **overrides):
    """One request per person, all started together. Returns the status codes."""
    with ThreadPoolExecutor(max_workers=len(people)) as pool:
        futures = [
            pool.submit(client.post, URL, json=body(w, **overrides), headers=headers)
            for headers in people
        ]
        return sorted(future.result().status_code for future in futures)


def test_two_people_same_staff_same_slot_one_wins(client):
    w = world()
    people = [create_user("customer")[1] for _ in range(2)]
    for round_number in range(3):  # a few rounds, so a lucky ordering cannot hide a bug
        start = iso(slot(10 + round_number))
        assert fire(client, w, people, starts_at=start) == [201, 409]
    assert run_sql("select count(*) from bookings") == [(3,)]


def test_five_people_anyone_available_fill_the_staff_then_conflict(client):
    w = world()
    add_staff(w["shop"], "Tania Islam", "01788888888", services=[w["service"]])
    people = [create_user("customer")[1] for _ in range(5)]
    codes = fire(client, w, people, staff_id=None)
    assert codes == [201, 201, 409, 409, 409]
    assert run_sql("select count(distinct staff_id) from bookings") == [(2,)]


def test_database_stops_a_booking_that_got_past_the_check(client, monkeypatch):
    # The slot check says "free", but a booking was inserted in the meantime. The constraint says no.
    w = world()
    _, mine = create_user("customer")
    other_id, _ = create_user("customer")
    start = slot()
    run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, payment_method) values (%s, %s, %s, %s, %s + interval '30 minutes', 'confirmed', "
        "50000, 50000, 'pay_at_shop')",
        (w["shop"], other_id, w["staff"], start, start),
    )
    monkeypatch.setattr(checkout, "staff_can_start", lambda *args, **kwargs: True)
    response = client.post(URL, json=body(w), headers=mine)
    assert response.status_code == 409 and response.json()["code"] == "slot_taken"
    assert run_sql("select count(*) from bookings") == [(1,)]
