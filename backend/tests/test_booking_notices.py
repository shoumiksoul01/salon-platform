"""C-08a: who is told what when a booking is made, paid, accepted, rejected or cancelled by the shop."""

from .conftest import create_user, run_sql
from .test_booking_actions import add_booking, post
from .test_checkout import book, world


def notes(user_id):
    rows = run_sql(
        "select type, params from notifications where user_id = %s order by created_at, id", (user_id,)
    )
    return [(kind, params) for kind, params in rows]


def types(user_id):
    """The types, sorted: notices of one request share a timestamp, so their order is not fixed."""
    return sorted(kind for kind, _ in notes(user_id))


def owner_of(w):
    return run_sql("select owner_id from shops where id = %s", (w["shop"],))[0][0]


def test_pay_at_shop_booking_tells_the_customer_and_the_owner(client):
    w = world()
    customer, headers = create_user("customer", "Mina")
    assert book(client, w, headers).status_code == 201
    assert types(customer) == ["booking_confirmed"]
    assert types(owner_of(w)) == ["booking_assigned"]
    assert notes(customer)[0][1] == {"shop_name": "Glow Salon", "service_name": "Haircut"}


def test_booking_that_waits_for_the_shop_is_a_request(client):
    w = world(approval=True)
    customer, headers = create_user("customer", "Mina")
    assert book(client, w, headers).status_code == 201
    assert types(customer) == ["booking_requested"]
    assert types(owner_of(w)) == ["booking_assigned"]


def test_staff_member_with_a_login_is_told_too(client):
    w = world()
    staff_user, _ = create_user("staff", "Rina")
    run_sql("update staff set user_id = %s where id = %s", (staff_user, w["staff"]))
    _, headers = create_user("customer", "Mina")
    assert book(client, w, headers).status_code == 201
    assert types(staff_user) == ["booking_assigned"]


def test_payment_hold_sends_nothing_until_it_is_paid(client):
    w = world(modes=("pay_at_shop", "deposit", "full"))
    customer, headers = create_user("customer", "Mina")
    receipt = book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()
    assert types(customer) == [] and types(owner_of(w)) == []

    paid = client.post(f"/api/v1/bookings/{receipt['booking_id']}/pay", headers=headers)
    assert paid.status_code == 200, paid.text
    assert types(customer) == sorted(["payment_received", "booking_confirmed"])
    assert dict(notes(customer))["payment_received"]["amount"] == "150"
    assert types(owner_of(w)) == ["booking_assigned"]


def test_paid_booking_of_a_shop_that_approves_is_a_request(client):
    w = world(modes=("pay_at_shop", "full"), approval=True)
    customer, headers = create_user("customer", "Mina")
    receipt = book(client, w, headers, payment_mode="full", payment_method="card").json()
    assert client.post(f"/api/v1/bookings/{receipt['booking_id']}/pay", headers=headers).status_code == 200
    assert types(customer) == sorted(["payment_received", "booking_requested"])


def test_accept_tells_the_customer(client):
    w = world(approval=True)
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(w, customer=customer)
    assert post(client, booking, "accept", w["owner"]).status_code == 200
    assert types(customer) == ["booking_confirmed"]


def test_failed_accept_tells_nobody(client):
    w = world()
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(w, status="confirmed", customer=customer)
    assert post(client, booking, "accept", w["owner"]).status_code == 409
    assert types(customer) == []


def test_reject_tells_the_customer_and_the_refund(client):
    w = world(approval=True)
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(w, customer=customer)
    run_sql(
        "insert into payments (booking_id, method, status, amount_poisha, paid_at) "
        "values (%s, 'bkash', 'paid', 15000, now())",
        (booking,),
    )
    run_sql("update bookings set paid_poisha = 15000, payment_status = 'paid' where id = %s", (booking,))
    assert post(client, booking, "reject", w["owner"], reason="Closed that day").status_code == 200
    assert types(customer) == sorted(["booking_rejected", "refund_issued"])
    assert dict(notes(customer))["refund_issued"]["amount"] == "150"


def test_reject_without_payment_has_no_refund_notice(client):
    w = world(approval=True)
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(w, customer=customer)
    assert post(client, booking, "reject", w["owner"], reason="Closed that day").status_code == 200
    assert types(customer) == ["booking_rejected"]


def test_shop_cancel_tells_the_customer(client):
    w = world()
    customer, _ = create_user("customer", "Mina")
    booking = add_booking(w, status="confirmed", customer=customer)
    assert post(client, booking, "cancel", w["owner"], reason="Power cut").status_code == 200
    assert types(customer) == ["booking_cancelled"]
