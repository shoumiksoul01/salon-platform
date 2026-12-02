"""FR-09.2 Booking and earnings report."""

from datetime import UTC, date, datetime, timedelta

from app.booking_rules import DHAKA, dhaka_day_bounds
from app.routers.reports import MAX_RANGE_DAYS

from .conftest import create_user, run_sql
from .test_bookings import make_booking, make_service, make_shop, make_staff, setup_shop

URL = "/api/v1/shops/me/reports"
FILE = URL + "/file"


def today() -> date:
    return datetime.now(UTC).astimezone(DHAKA).date()


def at(day: date, hour: int = 10) -> datetime:
    """`hour` o'clock Dhaka time on `day`, in UTC. Two bookings of one staff member must not overlap."""
    return datetime(day.year, day.month, day.day, hour, tzinfo=DHAKA).astimezone(UTC)


def ask(client, headers, start: date, end: date, url=URL):
    return client.get(url, params={"from": start.isoformat(), "to": end.isoformat()}, headers=headers)


def add_priced_item(booking_id, service_id, price):
    run_sql(
        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) "
        "values (%s, %s, %s, 30)",
        (booking_id, service_id, price),
    )


# --- who may ask, and the period ---------------------------------------------------


def test_owner_only(client):
    assert client.get(URL).status_code == 401
    assert client.get(FILE).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert ask(client, headers, today(), today()).status_code == 403
        assert ask(client, headers, today(), today(), FILE).status_code == 403


def test_owner_without_a_shop(client):
    _, headers = create_user("owner")
    response = ask(client, headers, today(), today())
    assert response.status_code == 404
    assert response.json()["code"] == "shop_not_found"


def test_the_period_is_checked(client):
    headers, _, _ = setup_shop()
    day = today()

    def code(params, url=URL):
        response = client.get(url, params=params, headers=headers)
        assert response.status_code == 400
        return response.json()["code"]

    for url in (URL, FILE):
        assert code({"to": day.isoformat()}, url) == "invalid_range"  # no from
        assert code({"from": day.isoformat()}, url) == "invalid_range"  # no to
        assert code({"from": "1 Dec", "to": day.isoformat()}, url) == "invalid_range"
        assert code({"from": "2026-02-30", "to": day.isoformat()}, url) == "invalid_range"
        assert code({"from": day.isoformat(), "to": (day - timedelta(days=1)).isoformat()}, url) == "invalid_range"
        too_long = day - timedelta(days=MAX_RANGE_DAYS)  # 93 days, both ends counted
        assert code({"from": too_long.isoformat(), "to": day.isoformat()}, url) == "too_long"
        assert code({"from": day.isoformat(), "to": (day + timedelta(days=1)).isoformat()}, url) == "future"

    longest = day - timedelta(days=MAX_RANGE_DAYS - 1)  # exactly 92 days
    assert ask(client, headers, longest, day).status_code == 200


def test_an_empty_period(client):
    headers, _, _ = setup_shop()
    day = today()
    data = ask(client, headers, day - timedelta(days=6), day).json()
    assert data == {
        "shop_name": "Glow Salon",
        "from": (day - timedelta(days=6)).isoformat(),
        "to": day.isoformat(),
        "generated_at": data["generated_at"],
        "total_count": 0,
        "completed_count": 0,
        "cancelled_count": 0,
        "no_show_count": 0,
        "open_count": 0,
        "earnings_poisha": 0,
        "discount_poisha": 0,
        "days": [],
        "services": [],
    }
    assert data["generated_at"].endswith("Z")


# --- the numbers -------------------------------------------------------------------


def build_two_days(shop_id, staff_id):
    """Yesterday and the day before: 6 bookings of every kind. Returns the two days."""
    customer, _ = create_user("customer", "Mina")
    haircut = make_service(shop_id, "Haircut")
    facial = make_service(shop_id, "Facial")
    older, newer = today() - timedelta(days=2), today() - timedelta(days=1)

    # The older day: a completed booking with an offer (60000 - 6000), and a cancelled one.
    first = make_booking(
        shop_id, customer, staff_id, at(older, 10), status="completed",
        total=54000, subtotal_poisha=60000, discount_poisha=6000,
    )
    add_priced_item(first, haircut, 20000)
    add_priced_item(first, facial, 40000)
    make_booking(shop_id, customer, staff_id, at(older, 12), status="cancelled", total=30000)

    # The newer day: completed, completed, no-show and one still open.
    second = make_booking(shop_id, customer, staff_id, at(newer, 10), status="completed", total=20000)
    add_priced_item(second, haircut, 20000)
    third = make_booking(shop_id, customer, staff_id, at(newer, 12), status="completed", total=25000)
    add_priced_item(third, haircut, 25000)
    make_booking(shop_id, customer, staff_id, at(newer, 14), status="no_show", total=10000)
    make_booking(shop_id, customer, staff_id, at(newer, 16), status="confirmed", total=10000)
    return older, newer


def test_the_report_numbers(client):
    headers, shop_id, staff_id = setup_shop()
    older, newer = build_two_days(shop_id, staff_id)

    data = ask(client, headers, older - timedelta(days=3), today()).json()
    assert data["total_count"] == 6
    assert data["completed_count"] == 3
    assert data["cancelled_count"] == 1
    assert data["no_show_count"] == 1
    assert data["open_count"] == 1
    assert data["earnings_poisha"] == 54000 + 20000 + 25000  # completed bookings, after offers
    assert data["discount_poisha"] == 6000
    assert data["days"] == [
        {
            "day": older.isoformat(), "bookings": 2, "completed": 1, "cancelled": 1,
            "no_show": 0, "earnings_poisha": 54000,
        },
        {
            "day": newer.isoformat(), "bookings": 4, "completed": 2, "cancelled": 0,
            "no_show": 1, "earnings_poisha": 45000,
        },
    ]
    # Only completed bookings; the amount is before offers, biggest amount first.
    assert data["services"] == [
        {"service_name": "Haircut", "count": 3, "amount_poisha": 65000},
        {"service_name": "Facial", "count": 1, "amount_poisha": 40000},
    ]


def test_only_the_asked_days_count(client):
    headers, shop_id, staff_id = setup_shop()
    older, newer = build_two_days(shop_id, staff_id)

    data = ask(client, headers, newer, newer).json()
    assert data["total_count"] == 4
    assert [day["day"] for day in data["days"]] == [newer.isoformat()]
    assert data["earnings_poisha"] == 45000


def test_the_day_is_the_dhaka_day(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    day = today() - timedelta(days=3)
    start = at(day, 0)  # midnight in Dhaka
    make_booking(shop_id, customer, staff_id, start - timedelta(minutes=30), status="completed")
    make_booking(shop_id, customer, staff_id, start + timedelta(minutes=5), status="completed")
    make_booking(shop_id, customer, staff_id, start + timedelta(days=1) - timedelta(minutes=35), status="completed")
    make_booking(shop_id, customer, staff_id, start + timedelta(days=1), status="completed")

    data = ask(client, headers, day, day).json()
    assert data["total_count"] == 2  # five minutes after midnight and 35 minutes before the end


def test_other_shops_are_not_mixed_in(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    day = today() - timedelta(days=1)
    make_booking(shop_id, customer, staff_id, at(day), status="completed", total=10000)

    other_owner, _ = create_user("owner")
    other_shop = make_shop(other_owner, "Other Salon")
    make_booking(other_shop, customer, make_staff(other_shop, "Sumi"), at(day), status="completed", total=99999)

    data = ask(client, headers, day, day).json()
    assert data["total_count"] == 1
    assert data["earnings_poisha"] == 10000


# --- the CSV file ------------------------------------------------------------------


def test_the_file(client):
    headers, shop_id, staff_id = setup_shop()
    older, newer = build_two_days(shop_id, staff_id)

    response = ask(client, headers, older, newer, FILE)
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == (
        f'attachment; filename="report-{older.isoformat()}-to-{newer.isoformat()}.csv"'
    )
    assert response.content.startswith(b"\xef\xbb\xbf")  # the byte order mark, for Excel

    lines = response.content.decode("utf-8-sig").split("\r\n")
    assert lines[:2] == ["Booking and earnings report", "Shop,Glow Salon"]
    assert lines[2:4] == [f"From,{older.isoformat()}", f"To,{newer.isoformat()}"]
    assert lines[4].startswith("Created at (UTC),")
    assert lines[6:15] == [
        "Summary", "Bookings,6", "Completed,3", "Cancelled,1", "No-shows,1", "Still open,1",
        "Earnings (BDT),990.00", "Offer discounts on finished bookings (BDT),60.00", "",
    ]
    assert lines[15:20] == [
        "By day",
        "Date,Bookings,Completed,Cancelled,No-shows,Earnings (BDT)",
        f"{older.isoformat()},2,1,1,0,540.00",
        f"{newer.isoformat()},4,2,0,1,450.00",
        "",
    ]
    assert lines[20:] == [
        "By service (finished bookings)",
        "Service,Bookings,Amount before offers (BDT)",
        "Haircut,3,650.00",
        "Facial,1,400.00",
    ]


def test_the_file_cannot_run_as_a_formula(client):
    headers, shop_id, staff_id = setup_shop()
    customer, _ = create_user("customer")
    day = today() - timedelta(days=1)
    booking = make_booking(shop_id, customer, staff_id, at(day), status="completed", total=10000)
    add_priced_item(booking, make_service(shop_id, "=HYPERLINK(1)"), 10000)
    booking = make_booking(shop_id, customer, staff_id, at(day, 12), status="completed", total=10000)
    add_priced_item(booking, make_service(shop_id, 'Wax, "full"'), 10000)

    text = ask(client, headers, day, day, FILE).content.decode("utf-8-sig")
    assert "\r\n'=HYPERLINK(1),1,100.00" in text  # an apostrophe in front
    assert '\r\n"Wax, ""full""",1,100.00' in text  # quotes doubled


def test_an_empty_file_still_has_its_headings(client):
    headers, _, _ = setup_shop()
    text = ask(client, headers, today(), today(), FILE).content.decode("utf-8-sig")
    assert "Bookings,0" in text and "Earnings (BDT),0.00" in text
    assert text.endswith("Service,Bookings,Amount before offers (BDT)")
