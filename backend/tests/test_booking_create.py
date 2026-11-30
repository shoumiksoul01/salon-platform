from datetime import UTC, datetime, timedelta

from app.booking_create import (
    HOLD_MINUTES,
    amount_due_now,
    best_offer,
    initial_state,
    payment_method_for,
    price,
)

NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)
CUT = {"id": "cut", "price_poisha": 30000}
COLOR = {"id": "color", "price_poisha": 100000}


def offer(**overrides):
    base = {
        "id": "o1", "title": "Deal", "offer_type": "percentage", "discount_percent": 10,
        "discount_poisha": None, "starts_at": NOW - timedelta(days=1),
        "ends_at": NOW + timedelta(days=1), "is_active": True, "service_ids": ["cut", "color"],
    }
    return {**base, **overrides}


def test_percent_offer_covers_only_its_services():
    result = best_offer([offer(service_ids=["cut"])], [CUT, COLOR], NOW)
    assert result == {"id": "o1", "title": "Deal", "discount_poisha": 3000}


def test_half_rounds_up_and_discount_is_capped():
    assert best_offer([offer(discount_percent=5, service_ids=["cut"])], [CUT], NOW)["discount_poisha"] == 1500
    capped = offer(offer_type="fixed", discount_percent=None, discount_poisha=99999, service_ids=["cut"])
    assert best_offer([capped], [CUT], NOW)["discount_poisha"] == 30000


def test_inactive_or_out_of_date_offers_are_ignored():
    assert best_offer([offer(is_active=False)], [CUT], NOW) is None
    assert best_offer([offer(ends_at=NOW - timedelta(seconds=1))], [CUT], NOW) is None
    assert best_offer([offer(starts_at=NOW + timedelta(seconds=1))], [CUT], NOW) is None


def test_combo_needs_all_its_services():
    combo = offer(offer_type="combo", discount_percent=None, discount_poisha=5000)
    assert best_offer([combo], [CUT], NOW) is None
    assert best_offer([combo], [CUT, COLOR], NOW)["discount_poisha"] == 5000


def test_biggest_discount_wins():
    small = offer(id="small", discount_percent=5)
    big = offer(id="big", discount_percent=20)
    assert best_offer([small, big], [CUT, COLOR], NOW)["id"] == "big"


def test_price_adds_up():
    assert price([CUT, COLOR], None) == (130000, 0, 130000)
    assert price([CUT, COLOR], {"discount_poisha": 13000}) == (130000, 13000, 117000)


def test_amount_due_now():
    assert amount_due_now("full", 130000, 30) == 130000
    assert amount_due_now("deposit", 130000, 30) == 39000
    assert amount_due_now("deposit", 1005, 30) == 302  # 301.5 rounds up
    assert amount_due_now("pay_at_shop", 130000, 30) == 0


def test_payment_method_must_fit_the_mode():
    assert payment_method_for("pay_at_shop", "bkash") == "pay_at_shop"
    assert payment_method_for("full", "nagad") == "nagad"
    assert payment_method_for("deposit", "pay_at_shop") is None


def test_first_status_and_hold():
    assert initial_state("pay_at_shop", False, NOW) == ("confirmed", None)
    assert initial_state("pay_at_shop", True, NOW) == ("pending", None)
    status, hold = initial_state("full", False, NOW)
    assert status == "pending" and hold == NOW + timedelta(minutes=HOLD_MINUTES)
