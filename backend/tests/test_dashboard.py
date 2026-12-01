"""FR-09.1 Shop dashboard."""

from datetime import UTC, datetime, timedelta

from app.booking_rules import dhaka_day_bounds

from .conftest import create_user, run_sql
from .test_bookings import (
    add_item,
    make_booking,
    make_service,
    make_shop,
    make_staff,
    setup_shop,
)

URL = "/api/v1/shops/me/dashboard"


def day_start():
    """Start of today in Dhaka, in UTC. Bookings are placed from here, so the tests do not
    depend on the time of day they run."""
    return dhaka_day_bounds(datetime.now(UTC))[0]


def add_walk_in(shop_id, status="waiting"):
    run_sql(
        "insert into queue_entries (shop_id, customer_name, status, is_walk_in) "
        "values (%s, 'Walk In', %s, true)",
        (shop_id, status),
    )


def test_owner_only(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403


def test_owner_without_a_shop(client):
    _, headers = create_user("owner")
    response = client.get(URL, headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == "shop_not_found"


def test_an_empty_shop(client):
    headers, _, _ = setup_shop()
    assert client.get(URL, headers=headers).json() == {
        "shop_name": "Glow Salon",
        "today_count": 0,
        "today_left_count": 0,
        "today_earnings_poisha": 0,
        "waiting_count": 0,
        "today_bookings": [],
        "upcoming_bookings": [],
        "popular_services": [],
    }


def test_today_numbers(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer", "Mina")
    haircut = make_service(shop_id, "Haircut")
    start = day_start()

    done = make_booking(
        shop_id, customer, staff_id, start + timedelta(hours=1),
        status="completed", total=60000,
    )
    add_item(done, haircut)
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=3), status="completed", total=40000)
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=5), status="in_service")
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=7), status="confirmed")
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=9), status="no_show")
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=11), status="cancelled")

    data = client.get(URL, headers=headers).json()
    assert data["today_count"] == 5  # cancelled left out, no-show counted like the mock
    assert data["today_left_count"] == 2  # in service and confirmed
    assert data["today_earnings_poisha"] == 100000  # the two completed ones
    rows = data["today_bookings"]
    assert [row["status"] for row in rows] == [
        "completed", "completed", "in_service", "confirmed", "no_show",
    ]
    assert rows[0]["customer_name"] == "Mina"
    assert rows[0]["staff_name"] == "Rina Akter"
    assert rows[0]["service_names"] == ["Haircut"]
    assert rows[0]["total_poisha"] == 60000
    assert rows[0]["starts_at"].endswith("Z")


def test_the_day_is_the_dhaka_day(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    start = day_start()
    make_booking(shop_id, customer, staff_id, start - timedelta(minutes=30), status="completed")
    make_booking(shop_id, customer, staff_id, start + timedelta(minutes=5), status="confirmed")
    make_booking(shop_id, customer, staff_id, start + timedelta(days=1) - timedelta(minutes=35))
    make_booking(shop_id, customer, staff_id, start + timedelta(days=1), status="confirmed")

    data = client.get(URL, headers=headers).json()
    assert data["today_count"] == 2  # five minutes after midnight and 35 minutes before the end
    assert len(data["upcoming_bookings"]) == 1  # the one that starts at midnight tomorrow


def test_upcoming_is_pending_and_confirmed_for_seven_days(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    tomorrow = day_start() + timedelta(days=1)

    later = make_booking(shop_id, customer, staff_id, tomorrow + timedelta(days=6, hours=10), status="pending")
    first = make_booking(shop_id, customer, staff_id, tomorrow + timedelta(hours=10), status="confirmed")
    make_booking(shop_id, customer, staff_id, tomorrow + timedelta(hours=12), status="cancelled")
    make_booking(shop_id, customer, staff_id, tomorrow + timedelta(hours=14), status="arrived")
    make_booking(shop_id, customer, staff_id, tomorrow + timedelta(days=7, hours=1))  # day 8: too far

    data = client.get(URL, headers=headers).json()
    assert [row["id"] for row in data["upcoming_bookings"]] == [str(first), str(later)]
    assert data["today_count"] == 0  # upcoming bookings are not today's


def test_waiting_count_is_this_shops_waiting_people_only(client):
    headers, shop_id, _ = setup_shop()
    add_walk_in(shop_id)
    add_walk_in(shop_id)
    add_walk_in(shop_id, status="in_service")
    add_walk_in(shop_id, status="completed")
    other_owner, _ = create_user("owner")
    add_walk_in(make_shop(other_owner, "Other Salon"))

    assert client.get(URL, headers=headers).json()["waiting_count"] == 2


def test_popular_services(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    haircut = make_service(shop_id, "Haircut")
    facial = make_service(shop_id, "Facial")
    shave = make_service(shop_id, "Shave")
    start = day_start()

    def book(service, days_ago, status="completed", times=1):
        for _ in range(times):
            booking = make_booking(
                shop_id, customer, staff_id,
                start - timedelta(days=days_ago) + timedelta(hours=10), status=status,
            )
            add_item(booking, service)

    book(haircut, 1, times=3)
    book(facial, 2, times=2)
    book(shave, 3, times=2)  # the same count as the facial: ordered by name
    book(haircut, 4, status="cancelled", times=5)  # not counted
    book(haircut, 5, status="no_show", times=5)  # not counted
    book(facial, 40, times=9)  # older than 30 days
    book(shave, 0, status="confirmed")  # later today counts

    popular = client.get(URL, headers=headers).json()["popular_services"]
    assert popular == [
        {"service_name": "Haircut", "count": 3},
        {"service_name": "Shave", "count": 3},
        {"service_name": "Facial", "count": 2},
    ]


def test_popular_services_stop_at_five(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    start = day_start()
    for number in range(7):
        booking = make_booking(
            shop_id, customer, staff_id, start - timedelta(days=1, hours=-10), status="completed"
        )
        add_item(booking, make_service(shop_id, f"Service {number}"))

    assert len(client.get(URL, headers=headers).json()["popular_services"]) == 5


def test_other_shops_are_not_mixed_in(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    start = day_start()
    make_booking(shop_id, customer, staff_id, start + timedelta(hours=10))

    other_owner, _ = create_user("owner")
    other_shop = make_shop(other_owner, "Other Salon")
    other_staff = make_staff(other_shop, "Sumi")
    other_booking = make_booking(other_shop, customer, other_staff, start + timedelta(hours=11), total=99999)
    add_item(other_booking, make_service(other_shop, "Other Cut"))

    data = client.get(URL, headers=headers).json()
    assert data["today_count"] == 1
    assert data["popular_services"] == []