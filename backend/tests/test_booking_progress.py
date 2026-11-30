"""FR-04.4 arrive, start, complete, no-show; the shop cancels; refunds (owner and staff)."""

import uuid
from datetime import UTC, datetime, timedelta

from .conftest import create_user, run_sql
from .test_checkout import world

NOW_ISH = timedelta(hours=1)


def add_booking(w, status="confirmed", starts_in=-NOW_ISH, paid=0, method="pay_at_shop", mode="pay_at_shop",
                payment_status="pending", hold=None):
    start = datetime.now(UTC) + starts_in
    customer = create_user("customer", "Mina")[0]
    booking = run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, paid_poisha, payment_method, payment_mode, payment_status, hold_expires_at) "
        "values (%s, %s, %s, %s, %s, %s, 50000, 50000, %s, %s, %s, %s, %s) returning id",
        (w["shop"], customer, w["staff"], start, start + timedelta(minutes=30), status, paid, method, mode,
         payment_status, hold),
    )[0][0]
    if paid:
        run_sql(
            "insert into payments (booking_id, method, status, amount_poisha, paid_at) values (%s, %s, 'paid', %s, now())",
            (booking, method, paid),
        )
    return booking


def owner_post(client, w, booking, action, **body):
    return client.post(f"/api/v1/shops/me/bookings/{booking}/{action}", json=body or None, headers=w["owner"])


def row(booking):
    return run_sql(
        "select status, paid_poisha, payment_status, cancelled_by, cancel_reason from bookings where id = %s",
        (booking,),
    )[0]


def staff_login(w):
    staff_user, headers = create_user("staff", "Rina Akter")
    run_sql("update staff set user_id = %s where id = %s", (staff_user, w["staff"]))
    return headers


# ---- the visit, step by step ----------------------------------------------------------


def test_owner_moves_a_booking_through_the_visit(client):
    w = world()
    booking = add_booking(w)
    data = owner_post(client, w, booking, "arrive").json()
    assert data["status"] == "arrived" and data["actions"] == ["start"]
    data = owner_post(client, w, booking, "start").json()
    assert data["status"] == "in_service" and data["actions"] == ["complete"]
    data = owner_post(client, w, booking, "complete").json()
    assert data["status"] == "completed" and data["actions"] == []
    # Pay at shop: the money is collected when the visit ends.
    assert row(booking) == ("completed", 50000, "paid", None, None)
    assert run_sql("select method, status, amount_poisha from payments") == [("pay_at_shop", "paid", 50000)]


def test_completing_after_a_deposit_collects_only_the_rest(client):
    w = world()
    booking = add_booking(w, status="in_service", paid=15000, method="bkash", mode="deposit", payment_status="paid")
    assert owner_post(client, w, booking, "complete").status_code == 200
    assert row(booking)[1:3] == (50000, "paid")
    assert run_sql("select method, amount_poisha from payments order by amount_poisha") == [
        ("bkash", 15000),
        ("pay_at_shop", 35000),
    ]


def test_steps_cannot_be_skipped_or_repeated(client):
    w = world()
    booking = add_booking(w)
    for action in ("start", "complete"):
        response = owner_post(client, w, booking, action)
        assert response.status_code == 409 and response.json()["code"] == "invalid_status"
    assert owner_post(client, w, booking, "arrive").status_code == 200
    assert owner_post(client, w, booking, "arrive").status_code == 409
    assert row(booking)[0] == "arrived"


def test_arrive_waits_for_the_booking_day_and_no_show_for_the_start_time(client):
    w = world()
    later = add_booking(w, starts_in=timedelta(days=5))
    assert owner_post(client, w, later, "arrive").status_code == 409
    assert owner_post(client, w, later, "no_show").status_code == 409
    assert row(later)[0] == "confirmed"
    soon = add_booking(w, starts_in=timedelta(minutes=30))
    assert owner_post(client, w, soon, "no_show").status_code == 409


def test_no_show_marks_a_confirmed_booking_whose_time_passed(client):
    w = world()
    booking = add_booking(w)
    data = owner_post(client, w, booking, "no_show").json()
    assert data["status"] == "no_show"
    assert row(booking)[0] == "no_show" and run_sql("select 1 from payments") == []


def test_only_the_owner_of_the_shop_can_update_it(client):
    mine, theirs = world(), world()
    booking = add_booking(theirs)
    response = owner_post(client, mine, booking, "arrive")
    assert response.status_code == 404 and response.json()["code"] == "booking_not_found"
    assert owner_post(client, mine, uuid.uuid4(), "arrive").status_code == 404
    _, customer = create_user("customer", "Someone")
    assert client.post(f"/api/v1/shops/me/bookings/{booking}/arrive", headers=customer).status_code == 403
    assert client.post(f"/api/v1/shops/me/bookings/{booking}/arrive").status_code == 401
    assert owner_post(client, theirs, booking, "dance").status_code == 422
    assert row(booking)[0] == "confirmed"


# ---- the shop cancels or rejects: the customer gets the money back ----------------------


def test_shop_cancel_needs_a_reason_and_refunds_what_was_paid(client):
    w = world()
    booking = add_booking(w, starts_in=timedelta(days=2), paid=15000, method="bkash", mode="deposit",
                          payment_status="paid")
    assert owner_post(client, w, booking, "cancel").status_code == 422
    assert owner_post(client, w, booking, "cancel", reason="  ").status_code == 422
    assert row(booking)[0] == "confirmed"

    data = owner_post(client, w, booking, "cancel", reason="Power cut").json()
    assert data["status"] == "cancelled" and data["cancelled_by"] == "shop" and data["cancel_reason"] == "Power cut"
    assert data["payment_status"] == "refunded" and data["actions"] == []
    assert row(booking) == ("cancelled", 15000, "refunded", "shop", "Power cut")
    assert run_sql("select status, amount_poisha, refunded_poisha from payments") == [("refunded", 15000, 15000)]
    assert run_sql("select amount_poisha, status, reason from refunds") == [(15000, "processed", "Power cut")]


def test_cancel_without_payment_makes_no_refund(client):
    w = world()
    booking = add_booking(w, starts_in=timedelta(days=2))
    assert owner_post(client, w, booking, "cancel", reason="Closed that day").status_code == 200
    assert row(booking)[2] == "pending" and run_sql("select 1 from refunds") == []


def test_cancel_only_for_a_confirmed_booking(client):
    w = world()
    for index, status in enumerate(("pending", "arrived", "completed", "cancelled")):
        booking = add_booking(w, status=status, starts_in=timedelta(days=3, hours=index * 2))
        response = owner_post(client, w, booking, "cancel", reason="No")
        assert response.status_code == 409, status


def test_rejecting_a_paid_request_refunds_it(client):
    w = world(modes=("deposit",), approval=True)
    booking = add_booking(w, status="pending", starts_in=timedelta(days=2), paid=15000, method="nagad",
                          mode="deposit", payment_status="paid")
    data = owner_post(client, w, booking, "reject", reason="Fully booked").json()
    assert data["status"] == "cancelled" and data["payment_status"] == "refunded"
    assert run_sql("select refunded_poisha from payments") == [(15000,)]
    assert run_sql("select amount_poisha from refunds") == [(15000,)]


# ---- staff ------------------------------------------------------------------------------


def test_staff_moves_their_own_booking(client):
    w = world()
    headers = staff_login(w)
    booking = add_booking(w)
    for action, status in (("arrive", "arrived"), ("start", "in_service"), ("complete", "completed")):
        response = client.post(f"/api/v1/staff/me/bookings/{booking}/{action}", headers=headers)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == status
    assert row(booking)[:3] == ("completed", 50000, "paid")


def test_staff_never_sees_cancel_and_cannot_use_it(client):
    w = world()
    headers = staff_login(w)
    booking = add_booking(w)
    data = client.post(f"/api/v1/staff/me/bookings/{booking}/no_show", headers=headers)
    assert data.status_code == 200
    other = add_booking(w, starts_in=timedelta(days=2))
    assert client.post(f"/api/v1/staff/me/bookings/{other}/cancel", headers=headers).status_code == 422
    arrive = client.post(f"/api/v1/staff/me/bookings/{add_booking(w)}/arrive", headers=headers)
    assert arrive.status_code == 200 and arrive.json()["actions"] == ["start"]


def test_staff_cannot_touch_a_colleagues_booking_or_the_owner_routes(client):
    w = world()
    headers = staff_login(w)
    colleague = run_sql("insert into staff (shop_id, full_name, phone) values (%s, 'Other', '01733334444') returning id",
                        (w["shop"],))[0][0]
    booking = add_booking(w)
    run_sql("update bookings set staff_id = %s where id = %s", (colleague, booking))
    response = client.post(f"/api/v1/staff/me/bookings/{booking}/arrive", headers=headers)
    assert response.status_code == 404 and response.json()["code"] == "booking_not_found"
    assert client.post(f"/api/v1/shops/me/bookings/{booking}/arrive", headers=headers).status_code == 403
    assert row(booking)[0] == "confirmed"


def test_staff_routes_need_a_linked_active_staff_login(client):
    w = world()
    booking = add_booking(w)
    _, unlinked = create_user("staff", "Nobody")
    response = client.post(f"/api/v1/staff/me/bookings/{booking}/arrive", headers=unlinked)
    assert response.status_code == 404 and response.json()["code"] == "staff_not_found"
    headers = staff_login(w)
    run_sql("update staff set is_active = false where id = %s", (w["staff"],))
    response = client.post(f"/api/v1/staff/me/bookings/{booking}/arrive", headers=headers)
    assert response.status_code == 403 and response.json()["code"] == "staff_inactive"
    _, customer = create_user("customer", "C")
    assert client.post(f"/api/v1/staff/me/bookings/{booking}/arrive", headers=customer).status_code == 403
