from datetime import UTC, datetime, timedelta

from app.slots import DHAKA, day_of_week

from .conftest import create_user, run_sql
from .test_checkout import add_staff, iso, slot, world

DAY_INDEX = 10  # slot() is ten Dhaka days from today


def get(client, w, **params):
    query = {"service_ids": [str(w["service"])], **params}
    return client.get(f"/api/v1/shops/{w['shop']}/slots", params=query)


def starts_of(data, index=DAY_INDEX):
    return [s["starts_at"] for s in data["days"][index]["slots"]]


def test_lists_days_from_today_with_half_hour_starts(client):
    w = world()
    data = get(client, w).json()
    assert len(data["days"]) == 14
    assert data["days"][0]["date"] == datetime.now(DHAKA).date().isoformat()
    assert data["shop_name"] == "Glow Salon" and data["staff_name"] is None
    assert data["total_minutes"] == 30 and data["total_poisha"] == 50000
    assert data["services"][0]["name"] == "Haircut"
    assert [s["full_name"] for s in data["staff"]] == ["Rina Akter"]
    starts = starts_of(data)
    assert len(starts) == 18 and starts[0] == iso(slot(9)) and starts[-1] == iso(slot(17, 30))
    assert data["days"][DAY_INDEX]["slots"][0]["staff_ids"] == [str(w["staff"])]


def test_days_parameter_and_today_respects_the_4_hour_lead(client):
    w = world()
    assert len(get(client, w, days=3).json()["days"]) == 3
    earliest = datetime.now(UTC) + timedelta(hours=4)
    for start in starts_of(get(client, w).json(), 0):
        assert datetime.fromisoformat(start.replace("Z", "+00:00")) > earliest


def test_closed_day_is_empty(client):
    w = world()
    dow = day_of_week((datetime.now(DHAKA) + timedelta(days=DAY_INDEX)).date())
    run_sql("update shop_working_hours set is_closed = true where shop_id = %s and day_of_week = %s", (w["shop"], dow))
    assert starts_of(get(client, w).json()) == []


def test_staff_without_hours_that_day_is_unavailable(client):
    w = world()
    dow = day_of_week((datetime.now(DHAKA) + timedelta(days=DAY_INDEX)).date())
    run_sql("delete from staff_hours where staff_id = %s and day_of_week = %s", (w["staff"], dow))
    assert starts_of(get(client, w).json()) == []


def test_break_time_off_and_bookings_remove_times(client):
    w = world()
    run_sql(
        "insert into staff_breaks (staff_id, starts_at, ends_at, label) values (%s, '13:00', '14:00', 'Lunch')",
        (w["staff"],),
    )
    run_sql(
        "insert into staff_time_off (staff_id, starts_at, ends_at, reason) values (%s, %s, %s, 'Holiday')",
        (w["staff"], slot(15), slot(16)),
    )
    customer, _ = create_user("customer")
    run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, payment_method) values (%s, %s, %s, %s, %s, 'confirmed', 50000, 50000, 'pay_at_shop')",
        (w["shop"], customer, w["staff"], slot(11), slot(11, 30)),
    )
    starts = starts_of(get(client, w).json())
    for removed in (slot(13), slot(13, 30), slot(15), slot(15, 30), slot(11)):
        assert iso(removed) not in starts
    assert iso(slot(10)) in starts and iso(slot(14)) in starts and iso(slot(16)) in starts


def test_unpaid_hold_blocks_but_an_expired_one_does_not(client):
    w = world()
    customer, _ = create_user("customer")
    run_sql(
        "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, subtotal_poisha, "
        "total_poisha, payment_method, hold_expires_at) values (%s, %s, %s, %s, %s, 'pending', 50000, 50000, "
        "'bkash', now() + interval '10 minutes')",
        (w["shop"], customer, w["staff"], slot(11), slot(11, 30)),
    )
    assert iso(slot(11)) not in starts_of(get(client, w).json())
    run_sql("update bookings set hold_expires_at = now() - interval '1 minute'")
    assert iso(slot(11)) in starts_of(get(client, w).json())


def test_longer_services_need_the_whole_length(client):
    w = world()
    run_sql("update services set duration_minutes = 90 where id = %s", (w["service"],))
    starts = starts_of(get(client, w).json())
    assert starts[-1] == iso(slot(16, 30)) and get(client, w).json()["total_minutes"] == 90


def test_staff_filter_and_anyone(client):
    w = world()
    other = add_staff(w["shop"], "Tania Islam", "01788888888", services=[w["service"]])
    anyone = get(client, w).json()
    assert [s["full_name"] for s in anyone["staff"]] == ["Rina Akter", "Tania Islam"]
    assert anyone["days"][DAY_INDEX]["slots"][0]["staff_ids"] == [str(w["staff"]), str(other)]
    one = get(client, w, staff_id=str(other)).json()
    assert one["staff_name"] == "Tania Islam" and [s["id"] for s in one["staff"]] == [str(other)]
    assert one["days"][DAY_INDEX]["slots"][0]["staff_ids"] == [str(other)]


def test_errors(client):
    w = world()
    other = world()
    assert get(client, w, service_ids=[str(other["service"])]).json()["code"] == "unknown_service"
    wrong = get(client, w, staff_id=str(other["staff"]))
    assert wrong.status_code == 404 and wrong.json()["code"] == "staff_not_found"
    assert client.get(f"/api/v1/shops/{w['shop']}/slots").status_code == 422
    assert get(client, w, days=40).status_code == 422
    run_sql("update shops set status = 'suspended' where id = %s", (w["shop"],))
    assert get(client, w).json()["code"] == "shop_not_found"
