"""FR-02.1 Nearby shops."""

from datetime import UTC, datetime, time

from app.booking_rules import DHAKA
from app.routers.shops_nearby import DHAKA_CENTER, distance_km

from .conftest import create_user, run_sql
from .test_bookings import make_service

URL = "/api/v1/shops/nearby"


def add_shop(name, lat, lng, status="approved", **extra):
    owner, _ = create_user("owner", f"Owner of {name}")
    columns = {"owner_id": owner, "name": name, "latitude": lat, "longitude": lng, "status": status, **extra}
    marks = ", ".join(["%s"] * len(columns))
    return run_sql(
        f"insert into shops ({', '.join(columns)}) values ({marks}) returning id", tuple(columns.values())
    )[0][0]


def set_hours(shop_id, opens, closes, closed=False):
    """The same hours on all seven days, so the test does not depend on the weekday."""
    for day in range(7):
        run_sql(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, %s, %s, %s)",
            (shop_id, day, opens, closes, closed),
        )


def test_the_distance_rule():
    assert distance_km(*DHAKA_CENTER, *DHAKA_CENTER) == 0
    # One degree of latitude is about 111 km.
    assert 110 < distance_km(23.0, 90.0, 24.0, 90.0) < 112


def test_it_is_public_and_empty_at_first(client):
    response = client.get(URL)
    assert response.status_code == 200 and response.json() == []


def test_closest_first_and_the_card_fields(client):
    far = add_shop("Far Salon", 23.90, 90.50)
    near = add_shop("Near Salon", 23.8110, 90.4130, description="A calm place", area="Gulshan", phone="01711111111")
    run_sql("update shops set rating_average = 4.5, review_count = 12 where id = %s", (near,))
    make_service(near, "Haircut")  # 50000
    cheap = make_service(near, "Shave")
    run_sql("update services set price_poisha = 20000 where id = %s", (cheap,))
    off = make_service(near, "Old service")
    run_sql("update services set price_poisha = 100, is_active = false where id = %s", (off,))

    data = client.get(URL).json()
    assert [shop["name"] for shop in data] == ["Near Salon", "Far Salon"]
    first = data[0]
    assert first["id"] == str(near)
    assert first["distance_km"] == 0.1 and data[1]["distance_km"] > 10
    assert first["from_price_poisha"] == 20000  # the cheapest active service
    assert data[1]["from_price_poisha"] is None
    assert first["rating_average"] == 4.5 and first["review_count"] == 12
    assert first["description"] == "A calm place" and first["area"] == "Gulshan"
    assert first["phone"] == "01711111111" and data[1]["phone"] == ""
    assert first["status"] == "approved" and first["gender_category"] == "unisex"
    assert first["allowed_payment_modes"] == ["pay_at_shop"]
    assert first["created_at"].endswith("Z")
    assert isinstance(first["latitude"], float)
    assert "owner_id" not in first  # nothing private in a public answer
    assert far  # the second shop exists


def test_only_approved_shops_with_a_place(client):
    add_shop("Visible", 23.81, 90.41)
    for status in ("draft", "pending", "rejected", "suspended"):
        add_shop(f"Hidden {status}", 23.81, 90.41, status=status)
    owner, _ = create_user("owner")
    run_sql("insert into shops (owner_id, name, status) values (%s, 'No place', 'approved')", (owner,))

    assert [shop["name"] for shop in client.get(URL).json()] == ["Visible"]


def test_limit(client):
    for number in range(4):
        add_shop(f"Shop {number}", 23.81 + number / 100, 90.41)
    assert len(client.get(URL).json()) == 4
    assert [shop["name"] for shop in client.get(URL, params={"limit": 2}).json()] == ["Shop 0", "Shop 1"]
    for bad in (0, 51, "x"):
        assert client.get(URL, params={"limit": bad}).status_code == 422


def test_distance_from_the_given_point(client):
    add_shop("Dhaka Salon", 23.81, 90.41)
    add_shop("Chattogram Salon", 22.3569, 91.7832)

    default = client.get(URL).json()
    assert [shop["name"] for shop in default] == ["Dhaka Salon", "Chattogram Salon"]
    assert default[1]["distance_km"] > 200

    there = client.get(URL, params={"lat": 22.3569, "lng": 91.7832}).json()
    assert [shop["name"] for shop in there] == ["Chattogram Salon", "Dhaka Salon"]
    assert there[0]["distance_km"] == 0


def test_the_location_must_be_complete_and_real(client):
    response = client.get(URL, params={"lat": 23.8})
    assert response.status_code == 400 and response.json()["code"] == "invalid_location"
    assert client.get(URL, params={"lng": 90.4}).json()["code"] == "invalid_location"
    for params in ({"lat": 91, "lng": 90}, {"lat": 23, "lng": 181}, {"lat": "x", "lng": 90}):
        assert client.get(URL, params=params).status_code == 422


def test_open_now(client):
    always = add_shop("Always Open", 23.811, 90.41)
    set_hours(always, time(0, 0), time(23, 59))
    closed = add_shop("Closed Today", 23.812, 90.41)
    set_hours(closed, time(10, 0), time(18, 0), closed=True)
    no_hours = add_shop("No Hours", 23.813, 90.41)

    shops = {shop["name"]: shop for shop in client.get(URL).json()}
    here = datetime.now(UTC).astimezone(DHAKA).time()
    if time(0, 0) <= here < time(23, 59):  # only the last minute of the day is outside
        assert shops["Always Open"]["is_open_now"] is True
        assert shops["Always Open"]["closes_at"] == "23:59"
    assert shops["Closed Today"]["is_open_now"] is False and shops["Closed Today"]["closes_at"] is None
    assert shops["No Hours"]["is_open_now"] is False and shops["No Hours"]["closes_at"] is None
    assert no_hours


def test_a_shop_that_has_not_opened_yet_is_closed(client):
    late = add_shop("Opens Late", 23.811, 90.41)
    here = datetime.now(UTC).astimezone(DHAKA).time()
    if here >= time(23, 0):  # the hours below would start before now
        return
    set_hours(late, time(23, 30), time(23, 59))
    assert client.get(URL).json()[0]["is_open_now"] is False
