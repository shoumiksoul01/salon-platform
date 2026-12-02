"""FR-04.3 The customer cancels or reschedules a booking."""

from datetime import UTC, datetime, timedelta

from app.slots import DHAKA

from .conftest import create_user, run_sql
from .test_checkout import iso, slot, world


def add_booking(w, customer, *, starts_at=None, minutes=30, status="confirmed", paid=0, method="pay_at_shop",
                mode="pay_at_shop", payment_status="pending", hold=None, requested=False):
    """A booking of `customer` (user id) with one Haircut item. Default start: in 10 days at 10:00."""
    start = starts_at or slot()
    booking = run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, paid_poisha, payment_method, payment_mode, payment_status, hold_expires_at, "
        "confirmation_requested_at) "
        "values (%s, %s, %s, %s, %s, %s, 50000, 50000, %s, %s, %s, %s, %s, %s) returning id",
        (w["shop"], customer, w["staff"], start, start + timedelta(minutes=minutes), status, paid, method, mode,
         payment_status, hold, datetime.now(UTC) if requested else None),
    )[0][0]
    run_sql(
        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) values (%s, %s, 50000, %s)",
        (booking, w["service"], minutes),
    )
    if paid:
        run_sql(
            "insert into payments (booking_id, method, status, amount_poisha, paid_at) values (%s, %s, 'paid', %s, now())",
            (booking, method, paid),
        )
    return booking


def setup(**kwargs):
    w = world(modes=("pay_at_shop", "deposit"))
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, **kwargs)
    return w, customer, headers, booking


def cancel(client, headers, booking, **body):
    return client.post(f"/api/v1/me/bookings/{booking}/cancel", json=body or None, headers=headers)


def reschedule(client, headers, booking, starts_at):
    return client.post(f"/api/v1/me/bookings/{booking}/reschedule", json={"starts_at": starts_at}, headers=headers)


def row(booking):
    return run_sql(
        "select status, starts_at, ends_at, cancelled_by, cancel_reason, hold_expires_at, payment_status "
        "from bookings where id = %s",
        (booking,),
    )[0]


def notifications_of(user_id):
    return run_sql("select type, params, booking_id from notifications where user_id = %s order by created_at", (user_id,))


def owner_of(w):
    return run_sql("select owner_id from shops where id = %s", (w["shop"],))[0][0]


# ---- access -----------------------------------------------------------------------------


def test_customer_only(client):
    w, _, _, booking = setup()
    url = f"/api/v1/me/bookings/{booking}"
    assert client.post(f"{url}/cancel").status_code == 401
    for role in ("owner", "staff", "admin"):
        _, headers = create_user(role)
        assert client.post(f"{url}/cancel", headers=headers).status_code == 403
        assert client.post(f"{url}/reschedule", json={"starts_at": iso(slot(11))}, headers=headers).status_code == 403
        assert client.get(f"{url}/reschedule-options", headers=headers).status_code == 403


def test_someone_elses_booking_is_not_found(client):
    _, _, _, booking = setup()
    _, other = create_user("customer", "Other")
    for response in (
        cancel(client, other, booking),
        reschedule(client, other, booking, iso(slot(11))),
        client.get(f"/api/v1/me/bookings/{booking}/reschedule-options", headers=other),
    ):
        assert response.status_code == 404
        assert response.json()["code"] == "booking_not_found"


# ---- cancel -----------------------------------------------------------------------------


def test_cancel_a_pay_at_shop_booking(client):
    w, customer, headers, booking = setup()
    response = cancel(client, headers, booking, reason="plans")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["status"] == "cancelled" and data["cancelled_by"] == "customer"
    assert data["can_cancel"] is False and data["can_reschedule"] is False
    assert data["refunded_poisha"] == 0
    assert row(booking)[0] == "cancelled" and row(booking)[3:5] == ("customer", "plans")
    assert run_sql("select count(*) from refunds") == [(0,)]
    # The shop owner is told; nobody got money back, so the customer gets nothing.
    assert [(n[0], n[2]) for n in notifications_of(owner_of(w))] == [("booking_cancelled", booking)]
    assert notifications_of(customer) == []


def test_cancel_without_a_body_or_reason(client):
    _, _, headers, booking = setup()
    assert cancel(client, headers, booking).status_code == 200
    assert row(booking)[3:5] == ("customer", None)


def test_cancel_gives_back_a_deposit(client):
    w, customer, headers, booking = setup(paid=15000, method="bkash", mode="deposit", payment_status="paid")
    data = cancel(client, headers, booking, reason="sick").json()
    assert data["status"] == "cancelled" and data["refunded_poisha"] == 15000
    assert data["payment_status"] == "refunded"
    assert run_sql("select status, refunded_poisha from payments") == [("refunded", 15000)]
    assert run_sql("select amount_poisha, status, created_by from refunds") == [(15000, "processed", customer)]
    owner_types = [n[0] for n in notifications_of(owner_of(w))]
    assert owner_types == ["booking_cancelled"]
    refund_note = notifications_of(customer)
    assert [n[0] for n in refund_note] == ["refund_issued"] and refund_note[0][1]["amount"] == "150"


def test_cancel_a_booking_that_waits_for_payment(client):
    hold = datetime.now(UTC) + timedelta(minutes=10)
    _, _, headers, booking = setup(status="pending", mode="deposit", method="bkash", hold=hold)
    assert cancel(client, headers, booking).status_code == 200
    assert row(booking)[0] == "cancelled" and row(booking)[5] is None


def test_cancel_inside_the_window_is_refused(client):
    _, _, headers, booking = setup(starts_at=datetime.now(UTC) + timedelta(hours=2))
    response = cancel(client, headers, booking)
    assert response.status_code == 409 and response.json()["code"] == "change_window_closed"
    assert row(booking)[0] == "confirmed"


def test_cancel_a_booking_in_another_state_is_refused(client):
    for status in ("completed", "cancelled", "no_show", "arrived"):
        _, _, headers, booking = setup(status=status)
        response = cancel(client, headers, booking)
        assert response.status_code == 409 and response.json()["code"] == "invalid_status"


def test_cancelling_twice_is_refused(client):
    _, _, headers, booking = setup()
    assert cancel(client, headers, booking).status_code == 200
    assert cancel(client, headers, booking).json()["code"] == "invalid_status"


def test_a_cancelled_slot_can_be_booked_again(client):
    w, _, headers, booking = setup()
    cancel(client, headers, booking)
    _, other = create_user("customer", "Other")
    response = client.post(
        "/api/v1/bookings",
        json={"shop_id": str(w["shop"]), "service_ids": [str(w["service"])], "staff_id": str(w["staff"]),
              "starts_at": iso(slot())},
        headers=other,
    )
    assert response.status_code == 201, response.text


def test_reason_is_limited(client):
    _, _, headers, booking = setup()
    assert cancel(client, headers, booking, reason="x" * 501).status_code == 422


# ---- reschedule -------------------------------------------------------------------------


def test_reschedule_moves_the_booking(client):
    w, customer, headers, booking = setup(requested=True)
    response = reschedule(client, headers, booking, iso(slot(14)))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["starts_at"] == iso(slot(14)) and data["ends_at"] == iso(slot(14, 30))
    assert data["status"] == "confirmed" and data["staff_name"] == "Rina Akter"
    # A moved booking needs a new "I am coming" answer.
    assert data["confirmation_requested_at"] is None and data["customer_confirmed_at"] is None
    assert row(booking)[1] == slot(14)
    assert [(n[0], n[2]) for n in notifications_of(owner_of(w))] == [("booking_rescheduled", booking)]
    # The list shows the new time.
    listed = client.get("/api/v1/me/bookings", headers=headers).json()["items"]
    assert [item["starts_at"] for item in listed] == [iso(slot(14))]


def test_a_booking_may_move_onto_part_of_its_own_time(client):
    # A 60 minute booking 10:00-11:00 moved by 30 minutes overlaps itself.
    _, _, headers, booking = setup(minutes=60)
    response = reschedule(client, headers, booking, iso(slot(10, 30)))
    assert response.status_code == 200, response.text
    assert response.json()["ends_at"] == iso(slot(11, 30))


def test_reschedule_to_a_taken_time_is_refused(client):
    w, _, headers, booking = setup()
    other, _ = create_user("customer", "Other")
    add_booking(w, other, starts_at=slot(14))
    response = reschedule(client, headers, booking, iso(slot(14)))
    assert response.status_code == 409 and response.json()["code"] == "slot_taken"
    assert row(booking)[1] == slot()


def test_reschedule_outside_the_free_times_is_refused(client):
    _, _, headers, booking = setup()
    too_soon = datetime.now(UTC) + timedelta(hours=1)  # inside the 4 hour lead time, whatever the time of day
    for moment in (slot(20), slot(10, 15), too_soon):  # after closing, off the 30 minute grid, too soon
        response = reschedule(client, headers, booking, iso(moment))
        assert response.status_code == 409 and response.json()["code"] == "slot_taken"


def test_reschedule_to_the_same_time_or_a_bad_time(client):
    _, _, headers, booking = setup()
    response = reschedule(client, headers, booking, iso(slot()))
    assert response.status_code == 400 and response.json()["code"] == "same_time"
    for bad in ("2026-12-10T04:00:00", "tomorrow"):
        response = reschedule(client, headers, booking, bad)
        assert response.status_code == 400 and response.json()["code"] == "invalid_start"


def test_reschedule_is_refused_inside_the_window_or_while_waiting_for_payment(client):
    _, _, headers, soon = setup(starts_at=datetime.now(UTC) + timedelta(hours=2))
    response = reschedule(client, headers, soon, iso(slot(14)))
    assert response.status_code == 409 and response.json()["code"] == "change_window_closed"

    hold = datetime.now(UTC) + timedelta(minutes=10)
    _, _, headers, held = setup(status="pending", mode="deposit", method="bkash", hold=hold)
    response = reschedule(client, headers, held, iso(slot(14)))
    assert response.status_code == 409 and response.json()["code"] == "invalid_status"


def test_a_pending_booking_stays_pending_when_moved(client):
    _, _, headers, booking = setup(status="pending")
    assert reschedule(client, headers, booking, iso(slot(15))).json()["status"] == "pending"


# ---- reschedule options -----------------------------------------------------------------


def test_reschedule_options_list_free_days(client):
    w, _, headers, booking = setup(minutes=60)
    other, _ = create_user("customer", "Other")
    add_booking(w, other, starts_at=slot(14))
    response = client.get(f"/api/v1/me/bookings/{booking}/reschedule-options", headers=headers)
    assert response.status_code == 200, response.text
    options = response.json()
    assert 1 <= len(options) <= 14
    by_date = {o["date"]: o["slots"] for o in options}
    slots = by_date[slot().astimezone(DHAKA).date().isoformat()]
    assert iso(slot(10)) not in slots  # the time it already has
    assert iso(slot(10, 30)) in slots  # overlaps its own time only: free for this booking
    assert iso(slot(14)) not in slots  # taken by someone else
    assert iso(slot(15)) in slots


def test_reschedule_options_are_refused_when_the_booking_cannot_move(client):
    _, _, headers, booking = setup(starts_at=datetime.now(UTC) + timedelta(hours=2))
    response = client.get(f"/api/v1/me/bookings/{booking}/reschedule-options", headers=headers)
    assert response.status_code == 409 and response.json()["code"] == "change_window_closed"
