"""Booking receipt and the sandbox payment (FR-03.3)."""

from .conftest import create_user, run_sql
from .test_checkout import book, iso, slot, world

BOOKINGS = "/api/v1/bookings"


# ---- payment_mode and the receipt -----------------------------------------------------


def test_booking_remembers_the_payment_mode(client):
    w = world(modes=("pay_at_shop", "deposit", "full"))
    _, headers = create_user("customer", "Mina")
    response = book(client, w, headers, payment_mode="deposit", payment_method="bkash")
    assert response.status_code == 201, response.text
    assert response.json()["payment_mode"] == "deposit"
    assert run_sql("select payment_mode from bookings") == [("deposit",)]


def test_get_booking_returns_the_same_receipt(client):
    w = world()
    _, headers = create_user("customer", "Mina", "01799999999")
    created = book(client, w, headers).json()
    response = client.get(f"{BOOKINGS}/{created['booking_id']}", headers=headers)
    assert response.status_code == 200
    assert response.json() == created


def test_get_booking_is_private_to_the_customer(client):
    w = world()
    _, mine = create_user("customer", "Mina")
    _, other = create_user("customer", "Other")
    booking_id = book(client, w, mine).json()["booking_id"]
    assert client.get(f"{BOOKINGS}/{booking_id}", headers=other).status_code == 404
    assert client.get(f"{BOOKINGS}/{booking_id}", headers=w["owner"]).status_code == 403
    assert client.get(f"{BOOKINGS}/{booking_id}").status_code == 401
    missing = "00000000-0000-0000-0000-000000000000"
    assert client.get(f"{BOOKINGS}/{missing}", headers=mine).json()["code"] == "booking_not_found"


# ---- sandbox payment ------------------------------------------------------------------


def test_deposit_payment_confirms_the_booking(client):
    w = world(modes=("deposit",))
    _, headers = create_user("customer", "Mina")
    created = book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()
    assert created["status"] == "pending" and created["hold_expires_at"] is not None

    response = client.post(f"{BOOKINGS}/{created['booking_id']}/pay", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "confirmed" and data["payment_status"] == "paid"
    assert data["paid_poisha"] == 15000 and data["due_at_shop_poisha"] == 35000
    assert data["hold_expires_at"] is None and data["payment_method"] == "bkash"
    rows = run_sql("select method, status, amount_poisha, transaction_ref from payments")
    assert len(rows) == 1 and rows[0][:3] == ("bkash", "paid", 15000) and rows[0][3].startswith("SIM-")
    # The receipt page reads the same thing.
    assert client.get(f"{BOOKINGS}/{created['booking_id']}", headers=headers).json() == data


def test_full_payment_leaves_nothing_to_pay_at_the_shop(client):
    w = world(modes=("full",))
    _, headers = create_user("customer", "Mina")
    created = book(client, w, headers, payment_mode="full", payment_method="card").json()
    data = client.post(f"{BOOKINGS}/{created['booking_id']}/pay", headers=headers).json()
    assert data["paid_poisha"] == 50000 and data["due_at_shop_poisha"] == 0 and data["status"] == "confirmed"


def test_paid_booking_still_waits_for_the_owner_when_approval_is_needed(client):
    w = world(modes=("deposit",), approval=True)
    _, headers = create_user("customer", "Mina")
    created = book(client, w, headers, payment_mode="deposit", payment_method="nagad").json()
    data = client.post(f"{BOOKINGS}/{created['booking_id']}/pay", headers=headers).json()
    assert data["status"] == "pending" and data["payment_status"] == "paid" and data["hold_expires_at"] is None


def test_pay_cannot_be_used_twice_or_for_pay_at_shop(client):
    w = world(modes=("pay_at_shop", "deposit"))
    _, headers = create_user("customer", "Mina")
    online = book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()
    assert client.post(f"{BOOKINGS}/{online['booking_id']}/pay", headers=headers).status_code == 200
    again = client.post(f"{BOOKINGS}/{online['booking_id']}/pay", headers=headers)
    assert again.status_code == 409 and again.json()["code"] == "invalid_status"

    later = slot(hour=13)
    shop = book(client, w, headers, starts_at=iso(later)).json()
    refused = client.post(f"{BOOKINGS}/{shop['booking_id']}/pay", headers=headers)
    assert refused.status_code == 409 and refused.json()["code"] == "invalid_status"
    assert len(run_sql("select 1 from payments")) == 1


def test_pay_after_the_hold_ran_out_is_refused(client):
    w = world(modes=("deposit",))
    _, headers = create_user("customer", "Mina")
    created = book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()
    run_sql("update bookings set hold_expires_at = now() - interval '1 minute'")
    response = client.post(f"{BOOKINGS}/{created['booking_id']}/pay", headers=headers)
    assert response.status_code == 409 and response.json()["code"] == "hold_expired"
    assert run_sql("select paid_poisha, payment_status from bookings") == [(0, "pending")]
    assert run_sql("select 1 from payments") == []


def test_pay_is_private_to_the_customer(client):
    w = world(modes=("deposit",))
    _, mine = create_user("customer", "Mina")
    _, other = create_user("customer", "Other")
    created = book(client, w, mine, payment_mode="deposit", payment_method="bkash").json()
    assert client.post(f"{BOOKINGS}/{created['booking_id']}/pay", headers=other).status_code == 404
    assert client.post(f"{BOOKINGS}/{created['booking_id']}/pay").status_code == 401
