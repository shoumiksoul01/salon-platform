"""Assistant: the rules (pure functions) and GET /api/v1/assistant/suggestions."""

import time as clock
from datetime import UTC, date, datetime, time, timedelta

import pytest

from app.assistant_rules import (
    PARTS_OF_DAY,
    gender_accepts,
    gender_fit,
    in_part_of_day,
    normalize,
    score_shop,
    service_matches,
    service_terms,
    sort_key,
)
from app.slots import DHAKA

from .conftest import create_user, run_sql
from .test_bookings import make_booking

DAY = date(2026, 12, 10)


def at(hour: int, minute: int = 0, second: int = 0) -> datetime:
    """A Dhaka local time on DAY, as UTC (what the API returns)."""
    return datetime.combine(DAY, time(hour, minute, second), tzinfo=DHAKA).astimezone(UTC)


def matches(name: str, wanted: str) -> bool:
    return service_matches(name, service_terms(wanted))


# ---- text and synonyms ----------------------------------------------------

def test_normalize_keeps_bengali_vowel_signs_and_drops_punctuation():
    assert normalize("  Men's   Haircut! ") == "men s haircut"
    assert normalize("চুল কাটা") == "চুল কাটা"
    assert normalize("দাড়ি, ট্রিম.") == "দাড়ি ট্রিম"


def test_empty_wanted_gives_no_terms():
    assert service_terms("   ") == frozenset()
    assert not service_matches("Haircut", frozenset())


@pytest.mark.parametrize("wanted", ["haircut", "Hair Cut", "cut", "চুল কাটা", "HAIRCUT"])
def test_haircut_synonyms_find_haircut_services(wanted):
    assert matches("Haircut", wanted)
    assert matches("Men's Haircut", wanted)
    assert matches("Women's Haircut", wanted)


@pytest.mark.parametrize("wanted", ["beard", "beard trim", "দাড়ি"])
def test_beard_synonyms(wanted):
    assert matches("Beard Trim", wanted)
    assert not matches("Haircut", wanted)


@pytest.mark.parametrize(
    ("wanted", "name"),
    [
        ("facial", "Facial"), ("ফেসিয়াল", "Facial"),
        ("manicure", "Manicure"), ("pedicure", "Pedicure"),
        ("hair spa", "Hair Spa"), ("spa", "Hair Spa"),
        ("hair colour", "Hair Colour"), ("hair color", "Hair Colour"), ("color", "Hair Colour"),
        ("shave", "Shave"), ("shaving", "Shave"),
        ("wash", "Hair Wash and Style"), ("shampoo", "Hair Wash and Style"),
    ],
)
def test_other_synonyms(wanted, name):
    assert matches(name, wanted)


def test_short_word_must_be_a_whole_word():
    assert not matches("Cuticle Care", "cut")      # "cut" is not a word of that name
    assert matches("Quick Cut", "cut")


def test_services_do_not_match_each_other():
    assert not matches("Facial", "haircut")
    assert not matches("Pedicure", "manicure")
    assert not matches("Hair Spa", "haircut")


def test_unknown_word_is_searched_as_typed():
    assert service_terms("Keratin") == frozenset({"keratin"})
    assert matches("Keratin Treatment", "keratin")
    assert not matches("Haircut", "keratin")


def test_every_alias_of_a_group_gives_the_same_terms():
    assert service_terms("hair cut") == service_terms("চুল কাটা") == service_terms("cut")


# ---- gender ----------------------------------------------------------------

@pytest.mark.parametrize(
    ("wanted", "category", "ok"),
    [
        ("men", "men", True), ("men", "unisex", True), ("men", "women", False),
        ("women", "women", True), ("women", "unisex", True), ("women", "men", False),
        ("unisex", "men", True), ("unisex", "women", True), (None, "women", True),
    ],
)
def test_gender_accepts(wanted, category, ok):
    assert gender_accepts(wanted, category) is ok


def test_gender_fit_exact_beats_unisex():
    assert gender_fit("men", "men") == 1.0
    assert gender_fit("men", "unisex") == 0.5
    assert gender_fit("men", "women") == 0.0
    assert gender_fit(None, "women") == 1.0
    assert gender_fit("unisex", "men") == 1.0


# ---- part of the day -------------------------------------------------------

@pytest.mark.parametrize(
    ("hour", "minute", "part"),
    [
        (9, 0, "morning"), (11, 59, "morning"),
        (12, 0, "afternoon"), (16, 59, "afternoon"),
        (17, 0, "evening"), (21, 0, "evening"),
    ],
)
def test_part_of_day_edges_in_dhaka_time(hour, minute, part):
    for other in ("morning", "afternoon", "evening"):
        assert in_part_of_day(at(hour, minute), other) is (other == part)


def test_seconds_do_not_move_a_start_over_an_edge():
    assert in_part_of_day(at(11, 59, 59), "morning")
    assert not in_part_of_day(at(11, 59, 59), "afternoon")


def test_outside_every_window():
    assert not any(in_part_of_day(at(8, 30), p) for p in ("morning", "afternoon", "evening"))
    assert not any(in_part_of_day(at(21, 30), p) for p in ("morning", "afternoon", "evening"))


def test_any_accepts_every_time_and_uses_dhaka_not_utc():
    assert in_part_of_day(at(3), "any")
    # 05:30 UTC is 11:30 in Dhaka: morning, even though the UTC hour is 5
    utc_time = datetime(2026, 12, 10, 5, 30, tzinfo=UTC)
    assert in_part_of_day(utc_time, "morning")
    assert not in_part_of_day(utc_time, "afternoon")


def test_all_parts_are_known():
    assert set(PARTS_OF_DAY) == {"any", "morning", "afternoon", "evening"}


# ---- score -----------------------------------------------------------------

def score(**overrides):
    args = dict(distance_km=0.0, total_poisha=500, cheapest_poisha=500, free_starts=4, gender=1.0)
    return score_shop(**{**args, **overrides})


def test_perfect_shop_scores_one():
    assert score() == 1.0


def test_closer_is_better():
    assert score(distance_km=1.0) > score(distance_km=8.0)


def test_cheaper_is_better():
    assert score(total_poisha=500) > score(total_poisha=900)


def test_more_free_starts_are_better_but_capped_at_four():
    assert score(free_starts=4) > score(free_starts=1)
    assert score(free_starts=4) == score(free_starts=12)


def test_exact_gender_beats_unisex():
    assert score(gender=1.0) > score(gender=0.5)


def test_weights_are_40_30_20_10():
    # lose all of one part, keep the others perfect
    assert score(distance_km=1e12) == pytest.approx(0.6, abs=1e-4)
    assert score(total_poisha=10**12) == pytest.approx(0.7, abs=1e-4)
    assert score(free_starts=0) == pytest.approx(0.8)
    assert score(gender=0.0) == pytest.approx(0.9)


def test_without_distance_the_other_weights_scale_up():
    assert score(distance_km=None) == 1.0
    # price part is 0.3 of the 0.6 that is left, so a bad price costs half
    assert score(distance_km=None, total_poisha=10**12) == pytest.approx(0.5, abs=1e-4)
    # distance no longer matters at all
    assert score(distance_km=None) == score(distance_km=None, free_starts=4)


def test_ratings_are_not_an_input():
    import inspect

    assert not any("rating" in name or "review" in name for name in inspect.signature(score_shop).parameters)


def test_free_price_is_not_a_division_error():
    assert score(total_poisha=0, cheapest_poisha=0) == 1.0


# ---- order -----------------------------------------------------------------

def test_higher_score_first():
    ranked = sorted([(0.5, "A", 1), (0.9, "B", 2)], key=lambda r: sort_key(*r))
    assert [r[1] for r in ranked] == ["B", "A"]


def test_equal_scores_break_by_name_then_id():
    rows = [(0.7, "zeta", 1), (0.7, "Alpha", 9), (0.7, "alpha", 3), (0.7, "Beta", 2)]
    ranked = sorted(rows, key=lambda r: sort_key(*r))
    assert [(r[1], r[2]) for r in ranked] == [("alpha", 3), ("Alpha", 9), ("Beta", 2), ("zeta", 1)]


def test_order_does_not_depend_on_input_order():
    rows = [(0.7, "A", 1), (0.7, "B", 2), (0.8, "C", 3)]
    forward = sorted(rows, key=lambda r: sort_key(*r))
    backward = sorted(reversed(rows), key=lambda r: sort_key(*r))
    assert forward == backward


# ===========================================================================
# GET /api/v1/assistant/suggestions
# ===========================================================================

URL = "/api/v1/assistant/suggestions"
CENTER = (23.8103, 90.4125)  # the default point of /shops
FAR = (23.9103, 90.4125)     # about 11 km north of it
TARGET = datetime.now(DHAKA).date() + timedelta(days=3)  # far enough from "now" for any lead rule


def mk(
    name="Glow",
    *,
    area="Mirpur",
    gender="unisex",
    pos=CENTER,
    status="approved",
    hours=("10:00", "21:00"),
    services=(("Haircut", 30000, "unisex"),),
    rating=0,
    reviews=0,
):
    """An approved shop with hours every day, the given services and one staff member who does them all."""
    owner_id, _ = create_user("owner")
    shop_id = run_sql(
        "insert into shops (owner_id, name, address, area, status, gender_category, latitude, longitude, "
        "rating_average, review_count) values (%s, %s, 'Road 1', %s, %s, %s, %s, %s, %s, %s) returning id",
        (owner_id, name, area, status, gender, pos[0], pos[1], rating, reviews),
    )[0][0]
    staff_id = run_sql(
        "insert into staff (shop_id, full_name, phone) values (%s, 'Rina', '01712345678') returning id",
        (shop_id,),
    )[0][0]
    for day in range(7):
        run_sql(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at) values (%s, %s, %s, %s)",
            (shop_id, day, hours[0], hours[1]),
        )
        run_sql(
            "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at) values (%s, %s, %s, %s)",
            (staff_id, day, hours[0], hours[1]),
        )
    ids = {}
    for service_name, price, service_gender in services:
        ids[service_name] = run_sql(
            "insert into services (shop_id, name, price_poisha, duration_minutes, gender_category) "
            "values (%s, %s, %s, 30, %s) returning id",
            (shop_id, service_name, price, service_gender),
        )[0][0]
        run_sql("insert into staff_services (staff_id, service_id) values (%s, %s)", (staff_id, ids[service_name]))
    return {"id": shop_id, "staff": staff_id, "services": ids}


def ask(client, service="haircut", **params):
    wanted = [service] if isinstance(service, str) else list(service)
    query = [("service", w) for w in wanted] + [("date", TARGET.isoformat())]
    query += [(k, v) for k, v in params.items() if v is not None]
    return client.get(URL, params=query)


def names(response):
    return [item["shop"]["name"] for item in response.json()["items"]]


def dhaka_start(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), tzinfo=DHAKA).astimezone(UTC)


def test_no_login_needed_and_shape(client):
    mk()
    response = ask(client)
    assert response.status_code == 200
    body = response.json()
    assert body["reason"] is None
    item = body["items"][0]
    assert set(item) == {"shop", "services", "total_poisha", "total_minutes", "has_offer", "slots"}
    assert item["total_poisha"] == 30000 and item["total_minutes"] == 30 and item["has_offer"] is False
    assert item["services"][0]["name"] == "Haircut"
    assert 1 <= len(item["slots"]) <= 4
    assert set(item["slots"][0]) == {"starts_at", "staff_ids"}
    assert item["slots"][0]["starts_at"].endswith("Z")


def test_response_has_no_private_fields(client):
    mk()
    item = ask(client).json()["items"][0]
    assert set(item["shop"]) == {
        "id", "name", "area", "address", "distance_km", "cover_image_url", "is_open_now", "closes_at",
        "gender_category", "requires_booking_approval", "allowed_payment_modes", "rating_average", "review_count",
    }
    assert set(item["services"][0]) == {"id", "name", "price_poisha", "duration_minutes"}
    text = str(item)
    for secret in ("owner", "customer", "phone", "email"):
        assert secret not in text


@pytest.mark.parametrize("status", ["draft", "pending", "rejected", "suspended"])
def test_only_approved_shops_appear(client, status):
    mk("Hidden", status=status)
    shown = mk("Shown")
    response = ask(client)
    assert names(response) == ["Shown"]
    assert response.json()["items"][0]["shop"]["id"] == str(shown["id"])


def test_shop_must_offer_every_wanted_service(client):
    mk("Only cut")
    mk("Both", services=(("Haircut", 30000, "unisex"), ("Beard Trim", 10000, "unisex")))
    response = ask(client, service=["haircut", "beard"])
    assert names(response) == ["Both"]
    item = response.json()["items"][0]
    assert [s["name"] for s in item["services"]] == ["Haircut", "Beard Trim"]
    assert item["total_poisha"] == 40000 and item["total_minutes"] == 60


def test_bengali_and_synonyms_find_the_service(client):
    mk()
    for word in ("চুল কাটা", "Hair Cut", "CUT"):
        assert names(ask(client, service=word)) == ["Glow"]


def test_inactive_service_is_not_matched(client):
    shop = mk()
    run_sql("update services set is_active = false where id = %s", (shop["services"]["Haircut"],))
    response = ask(client)
    assert response.json() == {"items": [], "reason": "no_service_match"}


def test_gender_filter_keeps_unisex_and_drops_the_other_gender(client):
    mk("Men", gender="men")
    mk("Women", gender="women")
    mk("Both")
    assert sorted(names(ask(client, gender="men"))) == ["Both", "Men"]
    assert sorted(names(ask(client, gender="women"))) == ["Both", "Women"]
    assert sorted(names(ask(client, gender="unisex"))) == ["Both", "Men", "Women"]
    assert sorted(names(ask(client))) == ["Both", "Men", "Women"]


def test_service_gender_must_fit(client):
    mk("Mixed", services=(("Men's Haircut", 20000, "men"), ("Women's Haircut", 40000, "women")))
    men = ask(client, gender="men").json()["items"][0]
    assert [s["name"] for s in men["services"]] == ["Men's Haircut"]
    women = ask(client, gender="women").json()["items"][0]
    assert [s["name"] for s in women["services"]] == ["Women's Haircut"]
    both = ask(client).json()["items"][0]
    assert [s["name"] for s in both["services"]] == ["Men's Haircut"]  # cheapest of the fitting ones


def test_woman_does_not_get_a_men_only_service(client):
    mk("Barber", services=(("Men's Haircut", 20000, "men"),))
    assert ask(client, gender="women").json() == {"items": [], "reason": "no_service_match"}


def test_area_filter_ignores_case(client):
    mk("In Mirpur", area="Mirpur")
    mk("In Gulshan", area="Gulshan")
    assert names(ask(client, area="gulshan")) == ["In Gulshan"]
    assert names(ask(client, area=" MIRPUR ")) == ["In Mirpur"]


def test_budget_filter_uses_the_total_of_all_services(client):
    mk("Cheap", services=(("Haircut", 20000, "unisex"), ("Beard Trim", 10000, "unisex")))
    mk("Dear", services=(("Haircut", 40000, "unisex"), ("Beard Trim", 20000, "unisex")))
    both = ["haircut", "beard"]
    assert names(ask(client, service=both, max_total_poisha=30000)) == ["Cheap"]
    assert sorted(names(ask(client, service=both, max_total_poisha=60000))) == ["Cheap", "Dear"]
    assert sorted(names(ask(client, service=both, max_total_poisha=0))) == ["Cheap", "Dear"]


def test_budget_counts_the_best_offer_like_review_does(client):
    shop = mk(services=(("Haircut", 50000, "unisex"),))
    now = datetime.now(UTC)
    offer_id = run_sql(
        "insert into offers (shop_id, title, offer_type, discount_percent, starts_at, ends_at, is_active) "
        "values (%s, 'Sale', 'percentage', 20, %s, %s, true) returning id",
        (shop["id"], now - timedelta(hours=1), now + timedelta(days=30)),
    )[0][0]
    run_sql("insert into offer_services (offer_id, service_id) values (%s, %s)", (offer_id, shop["services"]["Haircut"]))
    response = ask(client, max_total_poisha=40000)  # list price 500 taka, 400 taka with the offer
    item = response.json()["items"][0]
    assert item["total_poisha"] == 40000 and item["has_offer"] is True
    assert item["services"][0]["price_poisha"] == 50000  # list price of the service itself


def test_part_of_day_filter_in_dhaka_time(client):
    mk()
    windows = {"morning": (9 * 60, 11 * 60 + 59), "afternoon": (12 * 60, 16 * 60 + 59), "evening": (17 * 60, 21 * 60)}
    for part, (low, high) in windows.items():
        slots = ask(client, part_of_day=part).json()["items"][0]["slots"]
        assert slots
        for slot in slots:
            local = datetime.fromisoformat(slot["starts_at"].replace("Z", "+00:00")).astimezone(DHAKA)
            assert low <= local.hour * 60 + local.minute <= high
            assert local.date() == TARGET


def test_any_part_returns_the_earliest_four_starts(client):
    mk()
    slots = ask(client).json()["items"][0]["slots"]
    starts = [s["starts_at"] for s in slots]
    assert len(starts) == 4 and starts == sorted(starts)
    assert starts[0] == dhaka_start(TARGET, 10).isoformat().replace("+00:00", "Z")


def test_shop_with_no_free_time_in_the_window_is_dropped(client):
    mk("Morning only", hours=("10:00", "12:00"))
    mk("All day")
    assert names(ask(client, part_of_day="evening")) == ["All day"]
    only = ask(client, part_of_day="afternoon")
    assert names(only) == ["All day"]


def test_a_booked_slot_is_not_offered(client):
    shop = mk()
    customer_id, _ = create_user("customer")
    make_booking(shop["id"], customer_id, shop["staff"], dhaka_start(TARGET, 10), minutes=30)
    slots = ask(client).json()["items"][0]["slots"]
    assert dhaka_start(TARGET, 10).isoformat().replace("+00:00", "Z") not in [s["starts_at"] for s in slots]
    assert slots[0]["starts_at"] == dhaka_start(TARGET, 10, 30).isoformat().replace("+00:00", "Z")


def test_fully_booked_shop_gives_no_free_slot(client):
    shop = mk(hours=("10:00", "11:00"))
    customer_id, _ = create_user("customer")
    make_booking(shop["id"], customer_id, shop["staff"], dhaka_start(TARGET, 10), minutes=60)
    assert ask(client).json() == {"items": [], "reason": "no_free_slot"}


def test_four_hour_lead_rule_still_holds_for_today(client):
    mk(hours=("00:00", "23:30"))
    response = client.get(URL, params=[("service", "haircut"), ("date", datetime.now(DHAKA).date().isoformat())])
    assert response.status_code == 200
    limit = datetime.now(UTC) + timedelta(hours=4)
    for item in response.json()["items"]:
        for slot in item["slots"]:
            assert datetime.fromisoformat(slot["starts_at"].replace("Z", "+00:00")) > limit


def test_default_date_is_today(client):
    mk(hours=("00:00", "23:30"))
    response = client.get(URL, params=[("service", "haircut")])
    assert response.status_code == 200


def test_date_in_the_past_or_too_far_is_400(client):
    mk()
    today = datetime.now(DHAKA).date()
    for bad in (today - timedelta(days=1), today + timedelta(days=8)):
        response = client.get(URL, params=[("service", "haircut"), ("date", bad.isoformat())])
        assert response.status_code == 400
        assert response.json()["code"] == "invalid_date"
    for good in (today, today + timedelta(days=7)):
        assert client.get(URL, params=[("service", "haircut"), ("date", good.isoformat())]).status_code == 200


@pytest.mark.parametrize(
    "params",
    [
        [],                                                   # no service at all
        [("service", "")],                                    # empty service
        [("service", "   ")],                                 # blank service
        [("service", "x" * 61)],                              # too long
        [("service", "a"), ("service", "b"), ("service", "c"), ("service", "d")],  # four services
        [("service", "haircut"), ("gender", "kids")],
        [("service", "haircut"), ("part_of_day", "night")],
        [("service", "haircut"), ("limit", "0")],
        [("service", "haircut"), ("limit", "6")],
        [("service", "haircut"), ("max_total_poisha", "-1")],
        [("service", "haircut"), ("max_total_poisha", "abc")],
        [("service", "haircut"), ("area", "x" * 41)],
        [("service", "haircut"), ("lat", "23.8")],            # lat without lng
        [("service", "haircut"), ("lng", "90.4")],            # lng without lat
        [("service", "haircut"), ("lat", "91"), ("lng", "90")],
        [("service", "haircut"), ("lat", "23"), ("lng", "181")],
        [("service", "haircut"), ("date", "10-12-2026")],
    ],
)
def test_bad_parameters_give_422(client, params):
    assert client.get(URL, params=params).status_code == 422


# ---- reasons ---------------------------------------------------------------

def test_reason_none_when_there_are_items(client):
    mk()
    assert ask(client).json()["reason"] is None


def test_reason_no_service_match(client):
    mk()
    assert ask(client, service="facial").json() == {"items": [], "reason": "no_service_match"}


def test_reason_no_service_match_when_there_are_no_shops(client):
    assert ask(client).json() == {"items": [], "reason": "no_service_match"}


def test_reason_no_shop_in_area(client):
    mk(area="Mirpur")
    assert ask(client, area="Banani").json() == {"items": [], "reason": "no_shop_in_area"}


def test_reason_over_budget(client):
    mk(services=(("Haircut", 50000, "unisex"),))
    assert ask(client, max_total_poisha=10000).json() == {"items": [], "reason": "over_budget"}


def test_reason_no_free_slot(client):
    mk(hours=("10:00", "12:00"))
    assert ask(client, part_of_day="evening").json() == {"items": [], "reason": "no_free_slot"}


def test_reason_order_is_service_then_area_then_budget_then_slot(client):
    mk("A", area="Mirpur", services=(("Haircut", 50000, "unisex"),), hours=("10:00", "12:00"))
    # service wins over everything else
    assert ask(client, service="facial", area="Banani", max_total_poisha=1, part_of_day="evening").json()["reason"] == "no_service_match"
    # then area
    assert ask(client, area="Banani", max_total_poisha=1, part_of_day="evening").json()["reason"] == "no_shop_in_area"
    # then budget
    assert ask(client, max_total_poisha=1, part_of_day="evening").json()["reason"] == "over_budget"
    # then slots
    assert ask(client, part_of_day="evening").json()["reason"] == "no_free_slot"


# ---- ranking ---------------------------------------------------------------

def test_with_a_position_the_nearer_shop_comes_first(client):
    mk("Far", pos=FAR)
    mk("Near", pos=CENTER)
    response = ask(client, lat=CENTER[0], lng=CENTER[1])
    assert names(response) == ["Near", "Far"]
    distances = [i["shop"]["distance_km"] for i in response.json()["items"]]
    assert distances[0] < 1 and 10 < distances[1] < 12


def test_with_an_area_distance_counts_from_the_default_point(client):
    mk("Far", pos=FAR)
    mk("Near", pos=CENTER)
    assert names(ask(client, area="Mirpur")) == ["Near", "Far"]


def test_without_a_place_distance_does_not_count_cheaper_wins(client):
    mk("Near but dear", pos=CENTER, services=(("Haircut", 60000, "unisex"),))
    mk("Far but cheap", pos=FAR, services=(("Haircut", 20000, "unisex"),))
    assert names(ask(client)) == ["Far but cheap", "Near but dear"]


def test_distance_can_win_over_price_with_a_position(client):
    mk("Near", pos=CENTER, services=(("Haircut", 33000, "unisex"),))
    mk("Far", pos=FAR, services=(("Haircut", 30000, "unisex"),))
    assert names(ask(client, lat=CENTER[0], lng=CENTER[1])) == ["Near", "Far"]


def test_more_free_times_rank_higher(client):
    mk("Short day", hours=("10:00", "11:30"))   # three free starts
    mk("Long day", hours=("10:00", "21:00"))
    assert names(ask(client)) == ["Long day", "Short day"]


def test_exact_gender_shop_beats_unisex_shop(client):
    mk("Unisex", gender="unisex")
    mk("Men only", gender="men")
    assert names(ask(client, gender="men")) == ["Men only", "Unisex"]


def test_equal_scores_are_ordered_by_name_and_stay_that_way(client):
    for name in ("Zeta", "Alpha", "Mid"):
        mk(name)
    first = names(ask(client))
    assert first == ["Alpha", "Mid", "Zeta"]
    assert names(ask(client)) == first


def test_ratings_do_not_change_the_order(client):
    mk("Alpha", rating=0, reviews=0)
    mk("Zeta", rating=5, reviews=200)
    assert names(ask(client)) == ["Alpha", "Zeta"]
    card = ask(client).json()["items"][1]["shop"]
    assert card["rating_average"] == 5 and card["review_count"] == 200  # shown, not used


def test_limit(client):
    for name in "ABCDEF":
        mk(name)
    assert len(ask(client).json()["items"]) == 3            # default
    assert len(ask(client, limit=1).json()["items"]) == 1
    assert len(ask(client, limit=5).json()["items"]) == 5
    assert names(ask(client, limit=2)) == ["A", "B"]


def test_more_than_fifteen_shops_still_answer(client):
    for i in range(17):
        mk(f"Shop {i:02d}")
    response = ask(client, limit=5)
    assert response.status_code == 200 and len(response.json()["items"]) == 5


def test_staff_ids_of_a_slot_are_the_free_staff(client):
    shop = mk()
    slot = ask(client).json()["items"][0]["slots"][0]
    assert slot["staff_ids"] == [str(shop["staff"])]


def test_is_open_now_and_distance_come_from_the_shop_card(client):
    mk(pos=FAR)
    shop = ask(client, lat=CENTER[0], lng=CENTER[1]).json()["items"][0]["shop"]
    assert isinstance(shop["is_open_now"], bool)
    assert shop["closes_at"] is None or len(shop["closes_at"]) == 5
    assert shop["gender_category"] == "unisex" and shop["area"] == "Mirpur"


def test_it_is_read_only(client):
    mk()
    before = run_sql("select (select count(*) from bookings), (select count(*) from shops)")[0]
    ask(client)
    assert run_sql("select (select count(*) from bookings), (select count(*) from shops)")[0] == before


def test_fast_with_25_shops(client):
    for i in range(25):
        mk(f"Shop {i:02d}", area=("Mirpur", "Dhanmondi", "Gulshan", "Banani")[i % 4])
    ask(client)  # warm up
    started = clock.perf_counter()
    response = ask(client, lat=CENTER[0], lng=CENTER[1])
    elapsed = clock.perf_counter() - started
    assert response.status_code == 200 and len(response.json()["items"]) == 3
    assert elapsed < 2.0, f"took {elapsed:.2f}s"  # about 0.3 s on a laptop; the limit is loose for slow CI
    print(f"assistant with 25 shops: {elapsed:.3f}s")
