"""Rule-based booking assistant: rank shops for a customer's answers. Public, read only.

No language model, no external call: ordinary filters, the free-time rules of the
booking system (app/availability.py) and the score in app/assistant_rules.py.
Nothing private is sent: no owner, customer or booking ids. See docs/assistant.md.
"""

import uuid
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel, StringConstraints

from ..assistant_rules import (
    FREE_START_CAP,
    gender_accepts,
    gender_fit,
    in_part_of_day,
    normalize,
    score_shop,
    service_matches,
    service_terms,
    sort_key,
)
from ..availability import capable_staff, free_starts_by_day
from ..booking_create import best_offer
from ..db import get_conn
from ..errors import ApiError
from ..slots import DHAKA
from .shops_discovery import DEFAULT_LAT, DEFAULT_LNG, _approved_rows, _cards
from .shops_nearby import distance_km

router = APIRouter(prefix="/assistant", tags=["assistant"])

MAX_CANDIDATES = 15  # shops that get the (slower) free-time step
MAX_DAYS_AHEAD = 7
SLOTS_PER_SHOP = 4

Gender = Literal["men", "women", "unisex"]
PartOfDay = Literal["any", "morning", "afternoon", "evening"]
Reason = Literal["no_service_match", "no_shop_in_area", "over_budget", "no_free_slot"]
Wanted = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class SuggestedShop(BaseModel):
    id: uuid.UUID
    name: str
    area: str
    address: str
    distance_km: float
    cover_image_url: str | None
    is_open_now: bool
    closes_at: str | None
    gender_category: Gender
    requires_booking_approval: bool
    allowed_payment_modes: list[str]
    rating_average: float
    review_count: int


class SuggestedService(BaseModel):
    id: uuid.UUID
    name: str
    price_poisha: int
    duration_minutes: int


class SuggestedSlot(BaseModel):
    starts_at: str
    staff_ids: list[uuid.UUID]


class Suggestion(BaseModel):
    shop: SuggestedShop
    services: list[SuggestedService]
    total_poisha: int
    total_minutes: int
    has_offer: bool
    slots: list[SuggestedSlot]


class Suggestions(BaseModel):
    items: list[Suggestion]
    reason: Reason | None


def empty_reason(*, service_shops: int, area_shops: int, budget_shops: int) -> Reason:
    """Why nothing was found: the first step of the filter that left no shop."""
    if service_shops == 0:
        return "no_service_match"
    if area_shops == 0:
        return "no_shop_in_area"
    if budget_shops == 0:
        return "over_budget"
    return "no_free_slot"


def _z(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _pick_services(shop_services: list[dict], wanted: list[frozenset[str]], gender: str | None) -> list[dict] | None:
    """For each wanted thing, the cheapest active service that fits; None if one is missing."""
    chosen: dict[uuid.UUID, dict] = {}
    for terms in wanted:
        fits = [
            s
            for s in shop_services
            if service_matches(s["name"], terms) and gender_accepts(gender, s["gender_category"])
        ]
        if not fits:
            return None
        best = min(fits, key=lambda s: (s["price_poisha"], s["name"].casefold(), str(s["id"])))
        chosen[best["id"]] = best  # the same service asked for twice counts once
    return list(chosen.values())


def _offers_by_shop(conn: Connection, shop_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, list[dict]]:
    """Active offers of many shops in one query (same rule as availability.active_offers)."""
    rows = conn.execute(
        """
        select o.shop_id, o.id, o.title, o.offer_type, o.discount_percent, o.discount_poisha,
               o.starts_at, o.ends_at, o.is_active,
               array(select os.service_id from offer_services os where os.offer_id = o.id) as service_ids
        from offers o
        where o.shop_id = any(%s) and o.is_active and o.starts_at <= %s and o.ends_at >= %s
        """,
        (shop_ids, now, now),
    ).fetchall()
    grouped: dict[uuid.UUID, list[dict]] = defaultdict(list)
    for row in rows:
        grouped[row["shop_id"]].append(row)
    return grouped


@router.get("/suggestions", response_model=Suggestions)
def suggestions(
    service: list[Wanted] = Query(min_length=1, max_length=3),
    gender: Gender | None = None,
    area: Annotated[str | None, StringConstraints(strip_whitespace=True, max_length=40)] = None,
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    max_total_poisha: int = Query(default=0, ge=0),
    day: date | None = Query(default=None, alias="date"),
    part_of_day: PartOfDay = "any",
    limit: int = Query(default=3, ge=1, le=5),
    conn: Connection = Depends(get_conn),
) -> Suggestions:
    """Up to `limit` approved shops that offer everything asked for, best first."""
    if (lat is None) != (lng is None):
        raise ApiError(422, "invalid_location", "Send lat and lng together")
    now = datetime.now(UTC)
    today = now.astimezone(DHAKA).date()
    if day is None:
        day = today
    if not today <= day <= today + timedelta(days=MAX_DAYS_AHEAD):
        raise ApiError(400, "invalid_date", f"date must be from today to {MAX_DAYS_AHEAD} days ahead")

    wanted = list(dict.fromkeys(service_terms(w) for w in service))
    area_key = normalize(area) if area else ""
    origin_lat = lat if lat is not None else DEFAULT_LAT
    origin_lng = lng if lng is not None else DEFAULT_LNG
    use_distance = lat is not None or bool(area_key)  # no place given: distance does not count

    # 1. Cheap filters: shop gender, wanted services, area, budget.
    rows = [r for r in _approved_rows(conn) if gender_accepts(gender, r["gender_category"])]
    services_by_shop: dict[uuid.UUID, list[dict]] = defaultdict(list)
    if rows:
        for s in conn.execute(
            "select id, shop_id, name, price_poisha, duration_minutes, gender_category "
            "from services where shop_id = any(%s) and is_active",
            ([r["id"] for r in rows],),
        ).fetchall():
            services_by_shop[s["shop_id"]].append(s)

    matched = []  # (row, picked services)
    for row in rows:
        picked = _pick_services(services_by_shop.get(row["id"], []), wanted, gender)
        if picked is not None:
            matched.append((row, picked))
    in_area = [m for m in matched if not area_key or normalize(m[0]["area"]) == area_key]

    offers = _offers_by_shop(conn, [m[0]["id"] for m in in_area], now) if in_area else {}
    priced = []  # (row, picked, total, has_offer)
    for row, picked in in_area:
        offer = best_offer(offers.get(row["id"], []), picked, now)
        total = sum(s["price_poisha"] for s in picked) - (offer["discount_poisha"] if offer else 0)
        if max_total_poisha == 0 or total <= max_total_poisha:
            priced.append((row, picked, total, offer is not None))

    def reason() -> Reason:
        return empty_reason(service_shops=len(matched), area_shops=len(in_area), budget_shops=len(priced))

    if not priced:
        return Suggestions(items=[], reason=reason())

    # 2. The best MAX_CANDIDATES by the cheap score go on to the free-time step.
    cheapest = min(p[2] for p in priced)
    scored = []
    for row, picked, total, has_offer in priced:
        km = distance_km(origin_lat, origin_lng, float(row["latitude"]), float(row["longitude"]))
        fit = gender_fit(gender, row["gender_category"])
        cheap = score_shop(
            distance_km=km if use_distance else None,
            total_poisha=total, cheapest_poisha=cheapest, free_starts=FREE_START_CAP, gender=fit,
        )
        scored.append((cheap, row, picked, total, has_offer, km, fit))
    scored.sort(key=lambda s: sort_key(s[0], s[1]["name"], s[1]["id"]))

    # 3. Free starts on the chosen day, in the part of the day, from the booking system's own rules.
    ranked = []
    for _cheap, row, picked, total, has_offer, km, fit in scored[:MAX_CANDIDATES]:
        ids = [s["id"] for s in picked]
        minutes = sum(s["duration_minutes"] for s in picked)
        by_start: dict[datetime, list[uuid.UUID]] = defaultdict(list)
        for person in capable_staff(conn, row["id"], ids):
            free = free_starts_by_day(
                conn, shop_id=row["id"], staff_id=person["id"], days=[day], duration_minutes=minutes, now=now
            )
            for start in free[day]:
                if in_part_of_day(start, part_of_day):
                    by_start[start].append(person["id"])
        if not by_start:
            continue
        final = score_shop(
            distance_km=km if use_distance else None,
            total_poisha=total, cheapest_poisha=cheapest, free_starts=len(by_start), gender=fit,
        )
        ranked.append((final, row, picked, total, minutes, has_offer, sorted(by_start.items())))
    if not ranked:
        return Suggestions(items=[], reason="no_free_slot")
    ranked.sort(key=lambda r: sort_key(r[0], r[1]["name"], r[1]["id"]))
    top = ranked[:limit]

    # 4. Shop details for the answer only (opening hours, rounded distance).
    cards = {c.id: c for c in _cards(conn, [r[1] for r in top], origin_lat, origin_lng, now)}
    items = []
    for _score, row, picked, total, minutes, has_offer, starts in top:
        card = cards[row["id"]]
        items.append(
            Suggestion(
                shop=SuggestedShop(**card.model_dump(include=set(SuggestedShop.model_fields))),
                services=[SuggestedService(**{k: s[k] for k in SuggestedService.model_fields}) for s in picked],
                total_poisha=total,
                total_minutes=minutes,
                has_offer=has_offer,
                slots=[SuggestedSlot(starts_at=_z(t), staff_ids=ids) for t, ids in starts[:SLOTS_PER_SHOP]],
            )
        )
    return Suggestions(items=items, reason=None)
