"""Public offers and the priced review of a booking (FR-03.1, BOOK-01 and BOOK-03)."""

from datetime import UTC, datetime, timedelta

from .conftest import create_user, run_sql
from .test_checkout import add_staff, book, iso, slot, world


def shop_url(w, tail):
    return f"/api/v1/shops/{w['shop']}/{tail}"


def make_offer(w, title="Ten percent", percent=10, days_from=-1, days_to=5, active=True):
    now = datetime.now(UTC)
    offer_id = run_sql(
        "insert into offers (shop_id, title, offer_type, discount_percent, starts_at, ends_at, is_active) "
        "values (%s, %s, 'percentage', %s, %s, %s, %s) returning id",
        (w["shop"], title, percent, now + timedelta(days=days_from), now + timedelta(days=days_to), active),
    )[0][0]
    run_sql("insert into offer_services (offer_id, service_id) values (%s, %s)", (offer_id, w["service"]))
    return offer_id


# ---- public offers --------------------------------------------------------------------


def test_public_offers_list_running_and_coming_offers_only(client):
    w = world()
    running = make_offer(w, "Running", days_from=-1, days_to=5)
    coming = make_offer(w, "Coming", days_from=2, days_to=9)
    make_offer(w, "Ended", days_from=-9, days_to=-1)
    make_offer(w, "Switched off", active=False)
    response = client.get(shop_url(w, "offers"))
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 2
    assert [o["id"] for o in data["items"]] == [str(running), str(coming)]
    first = data["items"][0]
    assert first["service_ids"] == [str(w["service"])] and first["discount_percent"] == 10


def test_public_offers_hide_shops_that_are_not_approved(client):
    w = world(status="pending")
    assert client.get(shop_url(w, "offers")).status_code == 404


# ---- priced review (BOOK-03) ----------------------------------------------------------


def review(client, w, **params):
    query = {"service_ids": str(w["service"]), "starts_at": iso(slot()), **params}
    return client.get(shop_url(w, "review"), params=query)


def test_review_prices_the_booking_with_the_best_offer(client):
    w = world(modes=("pay_at_shop", "deposit"), approval=True)
    make_offer(w, "Ten percent", percent=10)
    make_offer(w, "Twenty percent", percent=20)
    response = review(client, w, staff_id=str(w["staff"]))
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["shop_name"] == "Glow Salon" and data["requires_booking_approval"] is True
    assert sorted(data["allowed_payment_modes"]) == ["deposit", "pay_at_shop"]
    assert data["staff_name"] == "Rina Akter" and data["total_minutes"] == 30
    assert data["subtotal_poisha"] == 50000 and data["total_poisha"] == 40000
    assert data["offer"]["title"] == "Twenty percent" and data["offer"]["discount_poisha"] == 10000
    assert data["starts_at"] == iso(slot())


def test_review_without_staff_or_offer(client):
    w = world()
    data = review(client, w).json()
    assert data["staff_name"] is None and data["offer"] is None and data["total_poisha"] == 50000


def test_review_matches_what_the_booking_then_charges(client):
    w = world()
    make_offer(w, percent=10)
    _, headers = create_user("customer", "Mina")
    shown = review(client, w, staff_id=str(w["staff"])).json()
    booked = book(client, w, headers).json()
    assert booked["total_poisha"] == shown["total_poisha"] == 45000
    assert booked["discount_poisha"] == shown["offer"]["discount_poisha"]


def test_review_errors(client):
    w = world()
    unknown = "00000000-0000-0000-0000-000000000000"
    assert review(client, w, service_ids=unknown).json()["code"] == "unknown_service"
    other = add_staff(w["shop"], name="Nobody", phone="01711112222")
    assert review(client, w, staff_id=str(other)).json()["code"] == "staff_not_found"
    naive = slot().replace(tzinfo=None).isoformat()
    assert review(client, w, starts_at=naive).json()["code"] == "invalid_start"
    assert client.get(shop_url(w, "review")).status_code == 422
    hidden = world(status="suspended")
    assert review(client, hidden).json()["code"] == "shop_not_found"
