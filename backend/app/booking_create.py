"""FR-03.3 Booking maths. Pure functions, no database, so the rules are easy to test.

Same rules as the frontend mock (api/bookFlow.ts `bestOffer`, api/checkout.ts).
"""

from datetime import datetime, timedelta

HOLD_MINUTES = 15  # how long an unpaid online booking keeps its time
ONLINE_MODES = ("deposit", "full")
ONLINE_METHODS = ("bkash", "nagad", "card")


def best_offer(offers: list[dict], services: list[dict], now: datetime) -> dict | None:
    """The active, in-date offer that gives the biggest discount (one offer per booking).

    A combo offer needs all of its services in the booking. The discount never goes above
    the price of the services the offer covers.
    """
    chosen_ids = {service["id"] for service in services}
    best: dict | None = None
    for offer in offers:
        if not offer["is_active"] or not offer["starts_at"] <= now <= offer["ends_at"]:
            continue
        covered = [s for s in services if s["id"] in offer["service_ids"]]
        if not covered:
            continue
        if offer["offer_type"] == "combo" and not all(i in chosen_ids for i in offer["service_ids"]):
            continue
        covered_poisha = sum(s["price_poisha"] for s in covered)
        discount = 0
        if offer["discount_percent"] is not None:
            discount = (covered_poisha * offer["discount_percent"] + 50) // 100  # half rounds up
        elif offer["discount_poisha"] is not None:
            discount = offer["discount_poisha"]
        discount = min(discount, covered_poisha)
        if discount > 0 and (best is None or discount > best["discount_poisha"]):
            best = {"id": offer["id"], "title": offer["title"], "discount_poisha": discount}
    return best


def price(services: list[dict], offer: dict | None) -> tuple[int, int, int]:
    """(subtotal, discount, total) in poisha."""
    subtotal = sum(s["price_poisha"] for s in services)
    discount = offer["discount_poisha"] if offer else 0
    return subtotal, discount, subtotal - discount


def amount_due_now(mode: str, total_poisha: int, deposit_percent: int) -> int:
    """What the customer pays online now: all, the deposit share, or nothing (pay at shop)."""
    if mode == "full":
        return total_poisha
    if mode == "deposit":
        return (total_poisha * deposit_percent + 50) // 100
    return 0


def payment_method_for(mode: str, method: str) -> str | None:
    """The method to store, or None when the mode and method do not fit."""
    if mode == "pay_at_shop":
        return "pay_at_shop"
    return method if method in ONLINE_METHODS else None


def initial_state(mode: str, requires_approval: bool, now: datetime) -> tuple[str, datetime | None]:
    """(status, hold_expires_at) of a new booking."""
    if mode in ONLINE_MODES:
        return "pending", now + timedelta(minutes=HOLD_MINUTES)
    return ("pending" if requires_approval else "confirmed"), None
