from datetime import UTC, datetime, time, timedelta

from app.slots import DHAKA

from .conftest import create_user, run_sql

URL = "/api/v1/bookings"


def slot(hour=10, minute=0, days=10) -> datetime:
    day = (datetime.now(DHAKA) + timedelta(days=days)).date()
    return datetime.combine(day, time(hour, minute), tzinfo=DHAKA).astimezone(UTC)


def iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def add_staff(shop_id, name="Rina Akter", phone="01712345678", services=()):
    staff_id = run_sql(
        "insert into staff (shop_id, full_name, phone) values (%s, %s, %s) returning id",
        (shop_id, name, phone),
    )[0][0]
    for day in range(7):
        run_sql(
            "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at) values (%s, %s, '09:00', '18:00')",
            (staff_id, day),
        )
    for service_id in services:
        run_sql("insert into staff_services (staff_id, service_id) values (%s, %s)", (staff_id, service_id))
    return staff_id


def world(modes=("pay_at_shop",), approval=False, status="approved"):
    """An open shop with one service (500 taka, 30 min) and one staff member who does it."""
    owner_id, owner_headers = create_user("owner", "Owner")
    shop_id = run_sql(
        "insert into shops (owner_id, name, address, phone, status, allowed_payment_modes, "
        "requires_booking_approval) values (%s, 'Glow Salon', 'Dhanmondi', '01711111111', %s, %s, %s) "
        "returning id",
        (owner_id, status, list(modes), approval),
    )[0][0]
    for day in range(7):
        run_sql(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at) values (%s, %s, '09:00', '18:00')",
            (shop_id, day),
        )
    service_id = run_sql(
        "insert into services (shop_id, name, price_poisha, duration_minutes) "
        "values (%s, 'Haircut', 50000, 30) returning id",
        (shop_id,),
    )[0][0]
    staff_id = add_staff(shop_id, services=[service_id])
    return {"shop": shop_id, "service": service_id, "staff": staff_id, "owner": owner_headers}


def body(w, **overrides):
    data = {
        "shop_id": str(w["shop"]),
        "service_ids": [str(w["service"])],
        "staff_id": str(w["staff"]),
        "starts_at": iso(slot()),
        "payment_mode": "pay_at_shop",
        "payment_method": "pay_at_shop",
    }
    return {**data, **overrides}


def book(client, w, headers, **overrides):
    return client.post(URL, json=body(w, **overrides), headers=headers)


def test_pay_at_shop_booking_is_confirmed(client):
    w = world()
    _, headers = create_user("customer", "Mina", "01799999999")
    response = book(client, w, headers)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["status"] == "confirmed" and data["hold_expires_at"] is None
    assert data["total_poisha"] == 50000 and data["paid_poisha"] == 0
    assert data["due_at_shop_poisha"] == 50000 and data["amount_due_now_poisha"] == 0
    assert data["staff_name"] == "Rina Akter" and data["customer_name"] == "Mina"
    assert data["customer_phone"] == "01799999999" and data["shop_name"] == "Glow Salon"
    assert data["starts_at"] == iso(slot()) and data["total_minutes"] == 30
    rows = run_sql("select status, payment_method from bookings")
    assert rows == [("confirmed", "pay_at_shop")]
    assert run_sql("select price_poisha, duration_minutes from booking_items") == [(50000, 30)]


def test_shop_that_approves_bookings_keeps_them_pending(client):
    w = world(approval=True)
    _, headers = create_user("customer")
    data = book(client, w, headers).json()
    assert data["status"] == "pending" and data["hold_expires_at"] is None


def test_online_payment_waits_in_a_hold(client):
    w = world(modes=("pay_at_shop", "deposit", "full"))
    _, headers = create_user("customer")
    data = book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()
    assert data["status"] == "pending" and data["payment_status"] == "pending"
    assert data["amount_due_now_poisha"] == 15000 and data["due_at_shop_poisha"] == 35000
    assert data["payment_method"] == "bkash"
    hold = datetime.fromisoformat(data["hold_expires_at"].replace("Z", "+00:00"))
    assert timedelta(minutes=14) < hold - datetime.now(UTC) <= timedelta(minutes=15)
    full = book(client, w, headers, payment_mode="full", payment_method="card", starts_at=iso(slot(12)))
    assert full.json()["amount_due_now_poisha"] == 50000


def test_best_offer_is_applied(client):
    w = world()
    now = datetime.now(UTC)
    offer_id = run_sql(
        "insert into offers (shop_id, title, offer_type, discount_percent, starts_at, ends_at) "
        "values (%s, 'Winter 10', 'percentage', 10, %s, %s) returning id",
        (w["shop"], now - timedelta(days=1), now + timedelta(days=30)),
    )[0][0]
    run_sql("insert into offer_services (offer_id, service_id) values (%s, %s)", (offer_id, w["service"]))
    _, headers = create_user("customer")
    data = book(client, w, headers).json()
    assert (data["subtotal_poisha"], data["discount_poisha"], data["total_poisha"]) == (50000, 5000, 45000)
    assert data["offer_title"] == "Winter 10"
    assert run_sql("select offer_id from bookings") == [(offer_id,)]


def test_second_booking_of_the_same_time_is_slot_taken(client):
    w = world()
    _, first = create_user("customer")
    _, second = create_user("customer")
    assert book(client, w, first).status_code == 201
    response = book(client, w, second)
    assert response.status_code == 409 and response.json()["code"] == "slot_taken"
    assert book(client, w, second, starts_at=iso(slot(10, 30))).status_code == 201


def test_unpaid_hold_blocks_until_it_expires(client):
    w = world(modes=("pay_at_shop", "full"))
    _, headers = create_user("customer")
    held = book(client, w, headers, payment_mode="full", payment_method="nagad")
    assert held.status_code == 201
    assert book(client, w, headers).status_code == 409

    run_sql("update bookings set hold_expires_at = now() - interval '1 minute'")
    assert book(client, w, headers).status_code == 201
    assert sorted(r[0] for r in run_sql("select status from bookings")) == ["cancelled", "confirmed"]


def test_times_outside_the_rules_are_slot_taken(client):
    w = world()
    _, headers = create_user("customer")
    for start in (slot(8), slot(17, 45), slot(10, 15), datetime.now(UTC) + timedelta(hours=1)):
        response = book(client, w, headers, starts_at=iso(start))
        assert response.status_code == 409, start
    assert run_sql("select count(*) from bookings") == [(0,)]


def test_break_and_time_off_block_the_time(client):
    w = world()
    _, headers = create_user("customer")
    run_sql(
        "insert into staff_breaks (staff_id, starts_at, ends_at, label) values (%s, '13:00', '14:00', 'Lunch')",
        (w["staff"],),
    )
    run_sql(
        "insert into staff_time_off (staff_id, starts_at, ends_at, reason) values (%s, %s, %s, 'Holiday')",
        (w["staff"], slot(15), slot(16)),
    )
    assert book(client, w, headers, starts_at=iso(slot(13))).status_code == 409
    assert book(client, w, headers, starts_at=iso(slot(15))).status_code == 409
    assert book(client, w, headers, starts_at=iso(slot(14))).status_code == 201


def test_anyone_available_picks_a_free_person(client):
    w = world()
    second = add_staff(w["shop"], "Tania Islam", "01788888888", services=[w["service"]])
    _, headers = create_user("customer")
    first = book(client, w, headers, staff_id=None).json()
    assert first["staff_name"] == "Rina Akter"
    other = book(client, w, headers, staff_id=None).json()
    assert other["staff_name"] == "Tania Islam"
    assert run_sql("select staff_id from bookings where staff_id = %s", (second,)) == [(second,)]
    response = book(client, w, headers, staff_id=None)
    assert response.status_code == 409


def test_bad_requests(client):
    w = world()
    _, headers = create_user("customer")
    other = world()
    assert book(client, w, headers, service_ids=[str(other["service"])]).json()["code"] == "unknown_service"
    assert book(client, w, headers, payment_mode="deposit", payment_method="bkash").json()["code"] == (
        "payment_mode_not_allowed"
    )
    assert book(client, w, headers, starts_at="2026-12-20T10:00:00").json()["code"] == "invalid_start"
    assert book(client, w, headers, staff_id=str(other["staff"])).json()["code"] == "staff_not_found"
    run_sql("update shops set allowed_payment_modes = array['full'] where id = %s", (w["shop"],))
    assert book(client, w, headers, payment_mode="full").json()["code"] == "invalid_payment_method"


def test_unapproved_shop_is_not_found(client):
    w = world(status="pending")
    _, headers = create_user("customer")
    response = book(client, w, headers)
    assert response.status_code == 404 and response.json()["code"] == "shop_not_found"


def test_only_a_logged_in_customer_can_book(client):
    w = world()
    assert client.post(URL, json=body(w)).status_code == 401
    _, owner = create_user("owner")
    assert book(client, w, owner).status_code == 403
