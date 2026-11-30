import uuid

from .conftest import create_user, run_sql
from .test_checkout import slot, world


def add_booking(w, status="pending", hold="null", customer=None, hour=10):
    customer = customer or create_user("customer", "Mina")[0]
    return run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, payment_method, hold_expires_at) values (%s, %s, %s, %s, %s, %s, 50000, 50000, "
        f"'pay_at_shop', {hold}) returning id",
        (w["shop"], customer, w["staff"], slot(hour), slot(hour, 30), status),
    )[0][0]


def post(client, booking_id, action, headers, **body):
    return client.post(f"/api/v1/shops/me/bookings/{booking_id}/{action}", json=body or None, headers=headers)


def status_of(booking_id):
    return run_sql("select status, cancelled_by, cancel_reason from bookings where id = %s", (booking_id,))[0]


# --- accept ------------------------------------------------------------------------


def test_accept_confirms_a_pending_booking(client):
    w = world(approval=True)
    booking = add_booking(w)
    response = post(client, booking, "accept", w["owner"])
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["id"] == str(booking) and data["status"] == "confirmed"
    assert data["customer_name"] == "Mina" and "accept" not in data["actions"] and "cancel" in data["actions"]
    assert status_of(booking)[0] == "confirmed"


def test_accept_is_refused_while_waiting_for_payment_or_when_not_pending(client):
    w = world()
    held = add_booking(w, hold="now() + interval '10 minutes'")
    response = post(client, held, "accept", w["owner"])
    assert response.status_code == 409 and response.json()["code"] == "invalid_status"
    assert status_of(held)[0] == "pending"
    done = add_booking(w, status="confirmed", hour=12)
    assert post(client, done, "accept", w["owner"]).status_code == 409
    assert status_of(done)[0] == "confirmed"


def test_accept_only_for_my_own_shop(client):
    mine, theirs = world(), world()
    booking = add_booking(theirs)
    response = post(client, booking, "accept", mine["owner"])
    assert response.status_code == 404 and response.json()["code"] == "booking_not_found"
    assert post(client, uuid.uuid4(), "accept", mine["owner"]).status_code == 404
    assert status_of(booking)[0] == "pending"


def test_accept_needs_an_owner_with_a_shop(client):
    w = world()
    booking = add_booking(w)
    _, no_shop = create_user("owner")
    assert post(client, booking, "accept", no_shop).json()["code"] == "shop_not_found"
    _, customer = create_user("customer")
    assert post(client, booking, "accept", customer).status_code == 403
    assert client.post(f"/api/v1/shops/me/bookings/{booking}/accept").status_code == 401


# --- reject ------------------------------------------------------------------------


def test_reject_cancels_with_the_reason(client):
    w = world(approval=True)
    booking = add_booking(w)
    response = post(client, booking, "reject", w["owner"], reason="  Closed that day  ")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "cancelled" and data["cancelled_by"] == "shop"
    assert data["cancel_reason"] == "Closed that day" and data["actions"] == []
    assert status_of(booking) == ("cancelled", "shop", "Closed that day")


def test_rejected_time_can_be_booked_again(client):
    w = world(approval=True)
    booking = add_booking(w)
    post(client, booking, "reject", w["owner"], reason="Sorry")
    add_booking(w)  # the exclusion constraint only sees active bookings


def test_reject_needs_a_reason(client):
    w = world()
    booking = add_booking(w)
    for body in ({}, {"reason": ""}, {"reason": "   "}, {"reason": "x" * 501}):
        assert post(client, booking, "reject", w["owner"], **body).status_code == 422
    assert status_of(booking)[0] == "pending"


def test_reject_rules_match_accept(client):
    w, other = world(), world()
    held = add_booking(w, hold="now() + interval '10 minutes'")
    assert post(client, held, "reject", w["owner"], reason="No").json()["code"] == "invalid_status"
    done = add_booking(w, status="confirmed", hour=12)
    assert post(client, done, "reject", w["owner"], reason="No").status_code == 409
    mine = add_booking(w, hour=14)
    assert post(client, mine, "reject", other["owner"], reason="No").json()["code"] == "booking_not_found"
    _, customer = create_user("customer")
    assert post(client, mine, "reject", customer, reason="No").status_code == 403
    assert status_of(mine)[0] == "pending"
