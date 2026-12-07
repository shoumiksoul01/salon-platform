"""Assistant: rules (pure functions). Endpoint tests are added in the next part."""

from datetime import UTC, date, datetime, time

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
