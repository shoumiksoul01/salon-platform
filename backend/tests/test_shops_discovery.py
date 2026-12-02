import uuid
from datetime import UTC, datetime, timedelta

from .conftest import create_user, run_sql
from .test_bookings import make_booking, make_staff

SHOPS = "/api/v1/shops"
DHAKA_LAT, DHAKA_LNG = 23.8103, 90.4125


def shop(name="Glow Salon", status="approved", lat=DHAKA_LAT, lng=DHAKA_LNG, **cols):
    owner_id, _ = create_user("owner")
    cols = {"area": "Gulshan", "gender_category": "unisex", **cols}
    names = ["owner_id", "name", "status", "latitude", "longitude", *cols]
    values = [owner_id, name, status, lat, lng, *cols.values()]
    return run_sql(
        f"insert into shops ({', '.join(names)}) values ({', '.join(['%s'] * len(names))}) "
        "returning id",
        tuple(values),
    )[0][0]


def service(shop_id, name="Haircut", price=30000, active=True):
    return run_sql(
        "insert into services (shop_id, name, price_poisha, duration_minutes, is_active) "
        "values (%s, %s, %s, 30, %s) returning id",
        (shop_id, name, price, active),
    )[0][0]


def offer(shop_id, service_id, *, hours_from=-1, hours_to=24, active=True):
    now = datetime.now(UTC)
    offer_id = run_sql(
        "insert into offers (shop_id, title, offer_type, discount_percent, starts_at, ends_at, is_active) "
        "values (%s, 'Sale', 'percentage', 10, %s, %s, %s) returning id",
        (shop_id, now + timedelta(hours=hours_from), now + timedelta(hours=hours_to), active),
    )[0][0]
    run_sql("insert into offer_services (offer_id, service_id) values (%s, %s)", (offer_id, service_id))
    return offer_id


def names(client, **params):
    response = client.get(SHOPS, params=params)
    assert response.status_code == 200
    return [item["name"] for item in response.json()]


def test_only_approved_shops_are_listed(client):
    shop("Visible")
    for status in ("draft", "pending", "rejected", "suspended"):
        shop(f"Hidden {status}", status=status)
    assert names(client) == ["Visible"]


def test_card_has_no_private_ids_and_computed_fields(client):
    shop_id = shop("Glow")
    service(shop_id, "Cut", 25000)
    service(shop_id, "Facial", 90000)
    service(shop_id, "Old", 100, active=False)  # inactive price must not count
    card = client.get(SHOPS).json()[0]
    assert card["from_price_poisha"] == 25000
    assert card["has_offer"] is False
    assert card["distance_km"] == 0
    assert "owner_id" not in card and "commission_plan_id" not in card


def test_search_matches_name_area_and_service(client):
    a = shop("Glow Salon", area="Gulshan")
    b = shop("Royal Cuts", area="Dhanmondi")
    service(a, "Bridal makeup")
    service(b, "Beard trim")
    assert names(client, q="glow") == ["Glow Salon"]
    assert names(client, q="dhanmondi") == ["Royal Cuts"]
    assert names(client, q="beard") == ["Royal Cuts"]
    assert names(client, q="nothing like this") == []


def test_gender_filter_keeps_unisex(client):
    shop("Women only", gender_category="women")
    shop("Men only", gender_category="men")
    shop("Everyone", gender_category="unisex")
    assert sorted(names(client, gender="women")) == ["Everyone", "Women only"]
    assert sorted(names(client, gender="men")) == ["Everyone", "Men only"]


def test_rating_price_distance_filters(client):
    shop("Top", rating_average=4.8, review_count=10)
    low = shop("Cheap", rating_average=3.0, review_count=2)
    far = shop("Far", lat=24.3636, lng=88.6241)  # Rajshahi, far from Dhaka
    service(low, "Cut", 10000)
    service(far, "Cut", 90000)
    assert names(client, min_rating=4) == ["Top"]
    assert names(client, max_from_price_poisha=20000) == ["Cheap"]
    assert "Far" not in names(client, max_distance_km=50)
    assert "Far" in names(client)


def test_offer_filter_uses_only_running_offers(client):
    on = shop("On")
    ended = shop("Ended")
    off = shop("Off")
    offer(on, service(on))
    offer(ended, service(ended), hours_from=-48, hours_to=-24)
    offer(off, service(off), active=False)
    assert names(client, has_offer="true") == ["On"]


def test_open_now_filter(client):
    open_shop = shop("Open")
    shut = shop("Shut")
    for day in range(7):
        run_sql(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at) "
            "values (%s, %s, '00:00', '23:59')",
            (open_shop, day),
        )
        run_sql(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, '10:00', '20:00', true)",
            (shut, day),
        )
    assert names(client, open_now="true") == ["Open"]
    card = [c for c in client.get(SHOPS).json() if c["name"] == "Open"][0]
    assert card["is_open_now"] is True and card["closes_at"] == "23:59"


def test_sort_orders(client):
    near = shop("Near", rating_average=3.0, review_count=1)
    mid = shop("Mid", lat=23.9, lng=90.5, rating_average=5.0, review_count=1)
    service(near, "Cut", 90000)
    service(mid, "Cut", 10000)
    assert names(client, sort="distance") == ["Near", "Mid"]
    assert names(client, sort="rating") == ["Mid", "Near"]
    assert names(client, sort="price") == ["Mid", "Near"]


def test_bad_filters_are_422(client):
    assert client.get(SHOPS, params={"gender": "robots"}).status_code == 422
    assert client.get(SHOPS, params={"sort": "magic"}).status_code == 422
    assert client.get(SHOPS, params={"min_rating": 9}).status_code == 422


def test_featured_offers(client):
    a = shop("Alpha")
    b = shop("Beta", status="pending")
    offer(a, service(a), hours_to=48)
    offer(b, service(b))
    items = client.get("/api/v1/offers/featured").json()
    assert [i["shop_name"] for i in items] == ["Alpha"]
    assert len(items[0]["service_ids"]) == 1


def test_details_bundle(client):
    shop_id = shop("Glow")
    cut = service(shop_id, "Cut")
    service(shop_id, "Hidden", active=False)
    offer(shop_id, cut)
    run_sql(
        "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at) "
        "values (%s, 1, '10:00', '20:00')",
        (shop_id,),
    )
    me, _ = create_user("customer", full_name="Nusrat Jahan")
    staff_id = make_staff(shop_id)
    shown = make_booking(shop_id, me, staff_id, datetime.now(UTC) - timedelta(days=3), status="completed")
    hidden = make_booking(shop_id, me, staff_id, datetime.now(UTC) - timedelta(days=2), status="completed")
    run_sql(
        "insert into reviews (shop_id, booking_id, customer_id, rating, comment) "
        "values (%s, %s, %s, 5, 'Lovely')",
        (shop_id, shown, me),
    )
    run_sql(
        "insert into reviews (shop_id, booking_id, customer_id, rating, is_hidden) "
        "values (%s, %s, %s, 1, true)",
        (shop_id, hidden, me),
    )
    body = client.get(f"{SHOPS}/{shop_id}/details").json()
    assert body["shop"]["name"] == "Glow"
    assert [s["name"] for s in body["services"]] == ["Cut"]
    assert len(body["offers"]) == 1 and body["offers"][0]["service_ids"] == [str(cut)]
    assert body["working_hours"][0]["opens_at"] == "10:00"
    assert [r["comment"] for r in body["reviews"]] == ["Lovely"]
    review = body["reviews"][0]
    assert review["customer_name"] == "Nusrat Jahan"
    assert "customer_id" not in review and "booking_id" not in review


def test_details_of_hidden_or_unknown_shop_is_404(client):
    for status in ("draft", "pending", "rejected", "suspended"):
        response = client.get(f"{SHOPS}/{shop(status=status)}/details")
        assert response.status_code == 404
        assert response.json()["code"] == "shop_not_found"
    assert client.get(f"{SHOPS}/{uuid.uuid4()}/details").status_code == 404


def test_other_shop_routes_still_work(client):
    assert client.get(f"{SHOPS}/me").status_code == 401
    assert client.get(f"{SHOPS}/{shop('Glow')}").status_code == 200
