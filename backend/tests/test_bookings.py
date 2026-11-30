import uuid
from datetime import UTC, datetime, timedelta

from app.booking_rules import (
    DHAKA,
    customer_flags,
    dhaka_day_bounds,
    owner_actions,
    staff_actions,
)

from .conftest import create_user, run_sql

MINE = "/api/v1/me/bookings"
SHOP = "/api/v1/shops/me/bookings"
STAFF = "/api/v1/staff/me/bookings"


# --- helpers -----------------------------------------------------------------------


def now():
    return datetime.now(UTC)


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def make_shop(owner_id, name="Glow Salon"):
    return run_sql(
        "insert into shops (owner_id, name, phone) values (%s, %s, '01711111111') returning id",
        (owner_id, name),
    )[0][0]


def make_staff(shop_id, name="Rina Akter", user_id=None, active=True, phone="01712345678"):
    return run_sql(
        "insert into staff (shop_id, user_id, full_name, phone, is_active) "
        "values (%s, %s, %s, %s, %s) returning id",
        (shop_id, user_id, name, phone, active),
    )[0][0]


def make_service(shop_id, name="Haircut"):
    return run_sql(
        "insert into services (shop_id, name, price_poisha, duration_minutes) "
        "values (%s, %s, 50000, 30) returning id",
        (shop_id, name),
    )[0][0]


def make_booking(
    shop_id,
    customer_id,
    staff_id,
    starts_at,
    *,
    minutes=30,
    status="confirmed",
    total=50000,
    paid=0,
    method="pay_at_shop",
    payment_status="pending",
    **extra,
):
    columns = {
        "shop_id": shop_id,
        "customer_id": customer_id,
        "staff_id": staff_id,
        "starts_at": starts_at,
        "ends_at": starts_at + timedelta(minutes=minutes),
        "status": status,
        "subtotal_poisha": total,
        "total_poisha": total,
        "paid_poisha": paid,
        "payment_method": method,
        "payment_status": payment_status,
        **extra,
    }
    names = ", ".join(columns)
    marks = ", ".join(["%s"] * len(columns))
    return run_sql(
        f"insert into bookings ({names}) values ({marks}) returning id", tuple(columns.values())
    )[0][0]


def add_item(booking_id, service_id):
    run_sql(
        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) "
        "values (%s, %s, 50000, 30)",
        (booking_id, service_id),
    )


def setup_shop():
    """An owner with a shop and one staff member. Returns (owner headers, shop id, staff id)."""
    owner_id, headers = create_user("owner")
    shop_id = make_shop(owner_id)
    return headers, shop_id, make_staff(shop_id)


# --- the rules without the database ------------------------------------------------

# 2026-12-01, 10:00 in Dhaka.
RULE_NOW = datetime(2026, 12, 1, 10, 0, tzinfo=DHAKA)


def test_dhaka_day_bounds():
    start, end = dhaka_day_bounds(datetime(2026, 12, 1, 20, 0, tzinfo=UTC))  # 02:00 on the 2nd
    assert start == datetime(2026, 12, 1, 18, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 2, 18, 0, tzinfo=UTC)


def test_owner_actions_by_status():
    def actions(status, starts_at, hold=None):
        return owner_actions(status, hold, starts_at, RULE_NOW)

    later = datetime(2026, 12, 1, 15, 0, tzinfo=DHAKA)
    assert actions("pending", later) == ["accept", "reject"]
    assert actions("pending", later, hold=RULE_NOW + timedelta(minutes=10)) == []
    assert actions("arrived", later) == ["start"]
    assert actions("in_service", later) == ["complete"]
    for status in ("completed", "cancelled", "no_show"):
        assert actions(status, later) == []


def test_owner_actions_for_a_confirmed_booking():
    def actions(starts_at):
        return owner_actions("confirmed", None, starts_at, RULE_NOW)

    # Later today: the customer may arrive, but it is too early for a no-show.
    assert actions(datetime(2026, 12, 1, 15, 0, tzinfo=DHAKA)) == ["arrive", "cancel"]
    assert actions(datetime(2026, 12, 1, 23, 30, tzinfo=DHAKA)) == ["arrive", "cancel"]
    # Already started: a no-show can be marked.
    assert actions(datetime(2026, 12, 1, 9, 0, tzinfo=DHAKA)) == ["arrive", "no_show", "cancel"]
    # Tomorrow, even 30 minutes after midnight: only cancel.
    assert actions(datetime(2026, 12, 2, 0, 30, tzinfo=DHAKA)) == ["cancel"]


def test_staff_actions_drop_the_owners_only_actions():
    all_actions = ["accept", "reject", "arrive", "start", "complete", "no_show", "cancel"]
    assert staff_actions(all_actions) == ["arrive", "start", "complete", "no_show"]


def test_customer_flags():
    def flags(start_in_hours, **overrides):
        values = {
            "status": "confirmed",
            "starts_at": RULE_NOW + timedelta(hours=start_in_hours),
            "hold_expires_at": None,
            "confirmation_requested_at": None,
            "customer_confirmed_at": None,
            "paid_poisha": 20000,
            "window_hours": 4,
            "now": RULE_NOW,
            **overrides,
        }
        return customer_flags(**values)

    free = flags(10)
    assert free["can_cancel"] and free["can_reschedule"]
    assert free["refund_on_cancel_poisha"] == 20000
    assert free["change_deadline"] == RULE_NOW + timedelta(hours=6)

    late = flags(3)  # inside the 4 hours
    assert not late["can_cancel"] and not late["can_reschedule"]
    assert late["refund_on_cancel_poisha"] == 0 and late["change_deadline"] is None

    # A booking that waits for its online payment can be cancelled but not moved.
    held = flags(10, status="pending", hold_expires_at=RULE_NOW + timedelta(minutes=10))
    assert held["can_cancel"] and not held["can_reschedule"]

    assert not flags(10, status="completed")["can_cancel"]
    assert not flags(10, status="cancelled")["can_cancel"]

    asked = flags(10, confirmation_requested_at=RULE_NOW)
    assert asked["can_confirm"]
    assert not flags(10, confirmation_requested_at=RULE_NOW, customer_confirmed_at=RULE_NOW)[
        "can_confirm"
    ]
    assert not flags(10)["can_confirm"]  # nobody asked yet


# --- customer: GET /me/bookings ----------------------------------------------------


def test_customer_only(client):
    assert client.get(MINE).status_code == 401
    for role in ("owner", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(MINE, headers=headers).status_code == 403


def test_customer_with_no_bookings(client):
    _, headers = create_user("customer")
    assert client.get(MINE, headers=headers).json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }


def test_customer_sees_only_own_bookings_with_details(client):
    _, shop_id, staff_id = setup_shop()
    haircut = make_service(shop_id, "Haircut")
    facial = make_service(shop_id, "Facial")
    me, headers = create_user("customer", full_name="Nusrat Jahan")
    other, _ = create_user("customer", full_name="Someone Else")

    upcoming = make_booking(
        shop_id, me, staff_id, now() + timedelta(days=2),
        total=50000, paid=20000, method="bkash", payment_status="paid",
    )  # fmt: skip
    add_item(upcoming, haircut)
    add_item(upcoming, facial)
    run_sql(
        "insert into payments (booking_id, method, status, amount_poisha, refunded_poisha) "
        "values (%s, 'bkash', 'paid', 20000, 5000)",
        (upcoming,),
    )
    past = make_booking(shop_id, me, staff_id, now() - timedelta(days=3), status="completed")
    run_sql(
        "insert into reviews (shop_id, booking_id, customer_id, rating) values (%s, %s, %s, 5)",
        (shop_id, past, me),
    )
    make_booking(shop_id, other, staff_id, now() + timedelta(days=4))  # not mine

    body = client.get(MINE, headers=headers).json()
    assert body["total"] == 2
    first, second = body["items"]
    assert [first["id"], second["id"]] == [str(upcoming), str(past)]  # newest start first

    assert first["shop_name"] == "Glow Salon"
    assert first["staff_name"] == "Rina Akter"
    assert first["service_names"] == ["Facial", "Haircut"]
    assert first["payment_method"] == "bkash" and first["payment_status"] == "paid"
    assert first["total_poisha"] == 50000 and first["paid_poisha"] == 20000
    assert first["refunded_poisha"] == 5000
    assert first["starts_at"].endswith("Z") and first["ends_at"].endswith("Z")
    assert first["has_review"] is False
    assert first["can_cancel"] and first["can_reschedule"] and not first["can_confirm"]
    assert first["refund_on_cancel_poisha"] == 20000
    assert parse(first["change_deadline"]) - parse(first["starts_at"]) == -timedelta(hours=4)

    assert second["has_review"] is True
    assert second["service_names"] == []
    assert not second["can_cancel"] and second["refund_on_cancel_poisha"] == 0
    assert second["change_deadline"] is None


def test_customer_flags_follow_the_shop_window(client):
    _, shop_id, staff_id = setup_shop()
    me, headers = create_user("customer")
    near = make_booking(shop_id, me, staff_id, now() + timedelta(hours=2))
    ten_hours = make_booking(shop_id, me, staff_id, now() + timedelta(hours=10))

    def by_id():
        items = client.get(MINE, headers=headers).json()["items"]
        return {item["id"]: item for item in items}

    shown = by_id()
    assert shown[str(near)]["can_cancel"] is False  # inside the default 4 hours
    assert shown[str(ten_hours)]["can_cancel"] is True

    run_sql("update shops set cancellation_window_hours = 24 where id = %s", (shop_id,))
    assert by_id()[str(ten_hours)]["can_cancel"] is False  # this shop wants 24 hours


def test_customer_booking_on_hold_and_confirmation_request(client):
    _, shop_id, staff_id = setup_shop()
    me, headers = create_user("customer")
    held = make_booking(
        shop_id, me, staff_id, now() + timedelta(days=2),
        status="pending", method="bkash", hold_expires_at=now() + timedelta(minutes=10),
    )  # fmt: skip
    asked = make_booking(
        shop_id, me, staff_id, now() + timedelta(days=3),
        confirmation_requested_at=now(),
    )  # fmt: skip

    items = {i["id"]: i for i in client.get(MINE, headers=headers).json()["items"]}
    assert items[str(held)]["can_cancel"] is True
    assert items[str(held)]["can_reschedule"] is False
    assert items[str(held)]["hold_expires_at"].endswith("Z")
    assert items[str(asked)]["can_confirm"] is True

    run_sql("update bookings set customer_confirmed_at = now() where id = %s", (asked,))
    items = {i["id"]: i for i in client.get(MINE, headers=headers).json()["items"]}
    assert items[str(asked)]["can_confirm"] is False


def test_customer_cancelled_booking_shows_who_cancelled(client):
    _, shop_id, staff_id = setup_shop()
    me, headers = create_user("customer")
    make_booking(
        shop_id, me, staff_id, now() + timedelta(days=2),
        status="cancelled", cancelled_by="shop", cancel_reason="Staff is ill",
    )  # fmt: skip
    item = client.get(MINE, headers=headers).json()["items"][0]
    assert item["status"] == "cancelled" and item["cancelled_by"] == "shop"
    assert item["can_cancel"] is False and item["can_confirm"] is False


def test_customer_pagination_and_status_filter(client):
    _, shop_id, staff_id = setup_shop()
    me, headers = create_user("customer")
    ids = [
        make_booking(shop_id, me, staff_id, now() + timedelta(days=day), status=status)
        for day, status in ((1, "confirmed"), (2, "completed"), (3, "confirmed"))
    ]

    page = client.get(MINE, headers=headers, params={"limit": 2}).json()
    assert page["total"] == 3 and page["limit"] == 2 and page["offset"] == 0
    assert [i["id"] for i in page["items"]] == [str(ids[2]), str(ids[1])]
    rest = client.get(MINE, headers=headers, params={"limit": 2, "offset": 2}).json()
    assert [i["id"] for i in rest["items"]] == [str(ids[0])]

    done = client.get(MINE, headers=headers, params={"status": "completed"}).json()
    assert done["total"] == 1 and done["items"][0]["id"] == str(ids[1])

    assert client.get(MINE, headers=headers, params={"status": "bogus"}).status_code == 422
    assert client.get(MINE, headers=headers, params={"limit": 101}).status_code == 422
    assert client.get(MINE, headers=headers, params={"limit": 0}).status_code == 422
    assert client.get(MINE, headers=headers, params={"offset": -1}).status_code == 422


# --- owner: GET /shops/me/bookings -------------------------------------------------


def test_owner_only(client):
    assert client.get(SHOP).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(SHOP, headers=headers).status_code == 403


def test_owner_without_shop_gets_404(client):
    _, headers = create_user("owner")
    response = client.get(SHOP, headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == "shop_not_found"


def test_owner_sees_only_own_shop_with_customer_and_no_show_count(client):
    headers, shop_id, staff_id = setup_shop()
    haircut = make_service(shop_id)
    other_owner, _ = create_user("owner")
    other_shop = make_shop(other_owner, "Other Salon")
    other_staff = make_staff(other_shop, "Other Staff", phone="01799999999")

    nusrat, _ = create_user("customer", full_name="Nusrat Jahan")
    mine = make_booking(
        shop_id, nusrat, staff_id, now() + timedelta(days=2),
        method="bkash", payment_status="paid", paid=50000,
    )  # fmt: skip
    add_item(mine, haircut)
    # Nusrat missed one booking at another shop, and one here (which does not count for itself).
    make_booking(other_shop, nusrat, other_staff, now() - timedelta(days=5), status="no_show")
    own_no_show = make_booking(
        shop_id, nusrat, staff_id, now() - timedelta(days=4), status="no_show"
    )
    stranger, _ = create_user("customer")
    make_booking(other_shop, stranger, other_staff, now() + timedelta(days=2))  # other shop

    body = client.get(SHOP, headers=headers).json()
    assert body["total"] == 2
    by_id = {item["id"]: item for item in body["items"]}
    assert set(by_id) == {str(mine), str(own_no_show)}

    item = by_id[str(mine)]
    assert item["customer_name"] == "Nusrat Jahan"
    assert item["customer_no_shows"] == 2
    assert item["staff_id"] == str(staff_id) and item["staff_name"] == "Rina Akter"
    assert item["service_names"] == ["Haircut"]
    assert item["payment_method"] == "bkash" and item["paid_poisha"] == 50000
    assert item["starts_at"].endswith("Z")
    assert by_id[str(own_no_show)]["customer_no_shows"] == 1  # the one at the other shop
    assert body["items"][0]["id"] == str(mine)  # newest start first


def test_owner_actions_follow_the_status(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    soon = now() + timedelta(minutes=5)  # keeps the future bookings apart in time

    def booking(days, **kwargs):
        return str(
            make_booking(shop_id, customer, staff_id, soon + timedelta(days=days), **kwargs)
        )

    pending = booking(1, status="pending")
    on_hold = booking(2, status="pending", method="bkash", hold_expires_at=now() + timedelta(hours=1))
    future_confirmed = booking(3)
    past_confirmed = booking(-3)
    arrived = booking(4, status="arrived")
    serving = booking(5, status="in_service")
    done = booking(6, status="completed")
    cancelled = booking(7, status="cancelled", cancelled_by="customer")

    items = {i["id"]: i for i in client.get(SHOP, headers=headers, params={"limit": 100}).json()["items"]}
    assert items[pending]["actions"] == ["accept", "reject"]
    assert items[on_hold]["actions"] == []
    assert items[future_confirmed]["actions"] == ["cancel"]
    assert items[past_confirmed]["actions"] == ["arrive", "no_show", "cancel"]
    assert items[arrived]["actions"] == ["start"]
    assert items[serving]["actions"] == ["complete"]
    assert items[done]["actions"] == []
    assert items[cancelled]["actions"] == []
    assert items[cancelled]["cancelled_by"] == "customer"


def test_owner_filters(client):
    headers, shop_id, staff_id = setup_shop()
    second_staff = make_staff(shop_id, "Mim Akter", phone="01788888888")
    customer, _ = create_user("customer")

    jan10_late = make_booking(
        shop_id, customer, staff_id, datetime(2030, 1, 10, 23, 30, tzinfo=DHAKA), status="completed"
    )
    jan11_early = make_booking(
        shop_id, customer, staff_id, datetime(2030, 1, 11, 0, 30, tzinfo=DHAKA), status="pending"
    )
    jan12 = make_booking(shop_id, customer, second_staff, datetime(2030, 1, 12, 10, 0, tzinfo=DHAKA))

    def ids(**params):
        response = client.get(SHOP, headers=headers, params=params)
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    assert ids(status="pending") == {str(jan11_early)}
    assert ids(staff_id=str(second_staff)) == {str(jan12)}
    # Days are Dhaka days: 23:30 on the 10th is still the 10th, 00:30 on the 11th is not.
    assert ids(date_from="2030-01-10", date_to="2030-01-10") == {str(jan10_late)}
    assert ids(date_from="2030-01-11") == {str(jan11_early), str(jan12)}
    assert ids(date_to="2030-01-11") == {str(jan10_late), str(jan11_early)}
    assert ids(staff_id=str(staff_id), date_from="2030-01-11") == {str(jan11_early)}
    assert ids(status="cancelled") == set()

    bad = client.get(SHOP, headers=headers, params={"date_from": "2030-02-01", "date_to": "2030-01-01"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_range"
    assert client.get(SHOP, headers=headers, params={"date_from": "01/02/2030"}).status_code == 422
    assert client.get(SHOP, headers=headers, params={"staff_id": "nope"}).status_code == 422


def test_owner_pagination(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    ids = [
        make_booking(shop_id, customer, staff_id, now() + timedelta(days=day)) for day in (1, 2, 3)
    ]
    first = client.get(SHOP, headers=headers, params={"limit": 2}).json()
    assert first["total"] == 3 and len(first["items"]) == 2
    rest = client.get(SHOP, headers=headers, params={"limit": 2, "offset": 2}).json()
    assert [i["id"] for i in first["items"] + rest["items"]] == [str(i) for i in reversed(ids)]
    assert client.get(SHOP, headers=headers, params={"limit": 101}).status_code == 422


# --- staff: GET /staff/me/bookings -------------------------------------------------


def staff_login(shop_id, name="Rina Akter", active=True):
    user_id, headers = create_user("staff", full_name=name)
    staff_id = make_staff(shop_id, name, user_id=user_id, active=active)
    return staff_id, headers


def test_staff_only(client):
    assert client.get(STAFF).status_code == 401
    for role in ("customer", "owner", "admin"):
        _, headers = create_user(role)
        assert client.get(STAFF, headers=headers).status_code == 403


def test_staff_login_without_staff_row_gets_404(client):
    _, headers = create_user("staff")
    response = client.get(STAFF, headers=headers)
    assert response.status_code == 404 and response.json()["code"] == "staff_not_found"


def test_inactive_staff_gets_403(client):
    owner_id, _ = create_user("owner")
    shop_id = make_shop(owner_id)
    _, headers = staff_login(shop_id, active=False)
    response = client.get(STAFF, headers=headers)
    assert response.status_code == 403 and response.json()["code"] == "staff_inactive"


def test_staff_day_today_and_upcoming(client):
    owner_id, _ = create_user("owner")
    shop_id = make_shop(owner_id)
    me, headers = staff_login(shop_id)
    colleague = make_staff(shop_id, "Mim Akter", phone="01788888888")
    customer, _ = create_user("customer", full_name="Nusrat Jahan")
    haircut = make_service(shop_id)

    noon = datetime.now(DHAKA).replace(hour=12, minute=0, second=0, microsecond=0)

    def booking(who, starts_at, **kwargs):
        return str(make_booking(shop_id, customer, who, starts_at, **kwargs))

    today_noon = booking(me, noon)
    today_pending = booking(me, noon + timedelta(hours=2), status="pending")
    booking(me, noon + timedelta(hours=1), status="cancelled", cancelled_by="shop")  # left out
    booking(colleague, noon)  # someone else's
    tomorrow = booking(me, noon + timedelta(days=1))
    booking(me, noon + timedelta(days=1, hours=2), status="completed")  # not pending or confirmed
    in_a_week = booking(me, noon + timedelta(days=7))
    booking(me, noon + timedelta(days=8), status="pending")  # too far
    add_item(uuid.UUID(today_noon), haircut)

    body = client.get(STAFF, headers=headers).json()
    assert body["staff_name"] == "Rina Akter"
    assert [b["id"] for b in body["today"]] == [today_noon, today_pending]
    assert [b["id"] for b in body["upcoming"]] == [tomorrow, in_a_week]

    first = body["today"][0]
    assert first["customer_name"] == "Nusrat Jahan"
    assert first["service_names"] == ["Haircut"]
    assert first["staff_id"] == str(me)
    # Only the staff's own actions: never accept, reject or cancel.
    assert "arrive" in first["actions"]
    assert not {"accept", "reject", "cancel"} & set(first["actions"])
    assert body["today"][1]["actions"] == []  # a pending booking waits for the owner
    assert body["upcoming"][0]["actions"] == []  # tomorrow: only cancel, which is the owner's


def test_staff_day_when_nothing_is_booked(client):
    owner_id, _ = create_user("owner")
    shop_id = make_shop(owner_id)
    _, headers = staff_login(shop_id)
    assert client.get(STAFF, headers=headers).json() == {
        "staff_name": "Rina Akter",
        "today": [],
        "upcoming": [],
    }
