"""FR-06.3 The customer sees their place in the live queue."""

from datetime import UTC, datetime, timedelta

from app.booking_rules import dhaka_day_bounds

from .conftest import make_token, run_sql
from .test_booking_progress import add_booking
from .test_checkout import world

ME = "/api/v1/me/queue"
QUEUE = "/api/v1/shops/me/queue"


def early_booking(w):
    """A confirmed booking early today (Dhaka) with one item. Returns (booking, customer headers)."""
    now = datetime.now(UTC)
    booking = add_booking(w, starts_in=dhaka_day_bounds(now)[0] + timedelta(minutes=1) - now)
    run_sql(
        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) values (%s, %s, 50000, 30)",
        (booking, w["service"]),
    )
    customer = run_sql("select customer_id from bookings where id = %s", (booking,))[0][0]
    return booking, {"Authorization": f"Bearer {make_token(customer)}"}


def check_in(client, w, booking):
    response = client.post(f"{QUEUE}/check-in", json={"booking_id": str(booking)}, headers=w["owner"])
    assert response.status_code == 200
    return response.json()["entries"][-1]["id"]


def walk_in(client, w, name="Karim"):
    body = {"customer_name": name, "service_ids": [str(w["service"])], "staff_id": None}
    return client.post(f"{QUEUE}/walk-ins", json=body, headers=w["owner"]).json()["entries"][-1]["id"]


def test_only_customers_can_ask(client):
    w = world()
    assert client.get(ME).status_code == 401
    assert client.get(ME, headers=w["owner"]).status_code == 403


def test_not_in_a_queue_gives_null(client):
    _, headers = early_booking(world())
    response = client.get(ME, headers=headers)
    assert response.status_code == 200 and response.json() is None


def test_checked_in_customer_sees_their_place_and_the_line(client):
    w = world()
    walk_in(client, w, "Karim")  # first in line
    booking, headers = early_booking(w)
    check_in(client, w, booking)
    data = client.get(ME, headers=headers).json()
    assert data["shop_name"] == "Glow Salon" and data["shop_id"] == str(w["shop"])
    assert data["booking_id"] == str(booking) and data["status"] == "waiting"
    assert data["position"] == 2 and data["people_ahead"] == 1 and data["in_service_count"] == 0
    assert data["service_names"] == ["Haircut"] or len(data["service_names"]) == 1
    assert data["estimated_wait_minutes"] is not None and data["estimated_wait_minutes"] > 0
    assert [r["is_you"] for r in data["rows"]] == [False, True]
    assert [r["position"] for r in data["rows"]] == [1, 2]
    assert [r["is_walk_in"] for r in data["rows"]] == [True, False]


def test_other_people_are_anonymous(client):
    w = world()
    walk_in(client, w, "Secret Name")
    booking, headers = early_booking(w)
    check_in(client, w, booking)
    text = client.get(ME, headers=headers).text
    assert "Secret Name" not in text and "customer_name" not in text and "customer_id" not in text


def test_next_in_line_and_being_served(client):
    w = world()
    booking, headers = early_booking(w)
    entry = check_in(client, w, booking)
    data = client.get(ME, headers=headers).json()
    assert data["position"] == 1 and data["people_ahead"] == 0
    assert data["staff_name"] == run_sql("select full_name from staff where id = %s", (w["staff"],))[0][0]

    client.post(f"{QUEUE}/{entry}/start", headers=w["owner"])
    data = client.get(ME, headers=headers).json()
    assert data["status"] == "in_service" and data["position"] is None
    assert data["people_ahead"] == 0 and data["in_service_count"] == 1
    assert data["rows"][0]["status"] == "in_service" and data["rows"][0]["is_you"] is True


def test_the_queue_moves_when_the_person_ahead_is_removed(client):
    w = world()
    ahead = walk_in(client, w)
    booking, headers = early_booking(w)
    check_in(client, w, booking)
    assert client.get(ME, headers=headers).json()["position"] == 2
    client.post(f"{QUEUE}/{ahead}/remove", headers=w["owner"])
    assert client.get(ME, headers=headers).json()["position"] == 1


def test_finished_customer_is_no_longer_in_a_queue(client):
    w = world()
    booking, headers = early_booking(w)
    entry = check_in(client, w, booking)
    client.post(f"{QUEUE}/{entry}/start", headers=w["owner"])
    client.post(f"{QUEUE}/{entry}/finish", headers=w["owner"])
    assert client.get(ME, headers=headers).json() is None


def test_another_customer_does_not_see_it(client):
    w = world()
    booking, _ = early_booking(w)
    check_in(client, w, booking)
    _, other = early_booking(world())
    assert client.get(ME, headers=other).json() is None
