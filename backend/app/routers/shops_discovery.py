"""FR-02 Discovery: find shops (list, search, filters), the home page lists and the
shop details page.

Public, no login. Only approved shops are listed; any other id answers 404.
Shapes = frontend/src/api/shops.ts (`ShopResult`, `NearbyShop`, `FeaturedOffer`,
`ShopDetails`). Owner, customer and booking ids are never sent.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..availability import active_offers
from ..db import get_conn
from ..errors import ApiError
from .shops_nearby import distance_km
from ..slots import DHAKA
from ..storage import Storage, get_storage
from .services import Service, _responses as _service_responses

router = APIRouter(tags=["discovery (FR-02)"])

# "Nearby" is measured from central Dhaka until the browser sends its own position.
DEFAULT_LAT = 23.8103
DEFAULT_LNG = 90.4125

GenderCategory = Literal["men", "women", "unisex"]
Sort = Literal["distance", "rating", "price"]


class ShopCard(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    address: str
    area: str
    city: str
    latitude: float
    longitude: float
    phone: str
    gender_category: GenderCategory
    status: str
    requires_booking_approval: bool
    allowed_payment_modes: list[str]
    cover_image_url: str | None
    rating_average: float
    review_count: int
    created_at: str
    distance_km: float
    from_price_poisha: int | None
    has_offer: bool
    is_open_now: bool
    closes_at: str | None  # "HH:MM" today, only while the shop is open


class WorkingHours(BaseModel):
    shop_id: uuid.UUID
    day_of_week: int
    opens_at: str
    closes_at: str
    is_closed: bool


class ShopOffer(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    title: str
    offer_type: str
    discount_percent: int | None
    discount_poisha: int | None
    starts_at: str
    ends_at: str
    is_active: bool
    service_ids: list[uuid.UUID]


class FeaturedOffer(ShopOffer):
    shop_name: str


class PublicReview(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    customer_name: str
    rating: int
    comment: str
    owner_reply: str | None
    owner_replied_at: str | None
    created_at: str


class ShopDetails(BaseModel):
    shop: ShopCard
    working_hours: list[WorkingHours]
    services: list[Service]
    offers: list[ShopOffer]
    reviews: list[PublicReview]


def _z(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _hhmm(value) -> str:
    return value.strftime("%H:%M")


def _cards(
    conn: Connection, rows: list[dict], lat: float, lng: float, now: datetime
) -> list[ShopCard]:
    """Adds price, offer, opening and distance to approved shop rows."""
    if not rows:
        return []
    ids = [row["id"] for row in rows]
    prices = {
        r["shop_id"]: r["low"]
        for r in conn.execute(
            """
            select shop_id, min(price_poisha) as low from services
            where shop_id = any(%s) and is_active group by shop_id
            """,
            (ids,),
        ).fetchall()
    }
    with_offer = {
        r["shop_id"]
        for r in conn.execute(
            """
            select distinct shop_id from offers
            where shop_id = any(%s) and is_active and starts_at <= %s and ends_at >= %s
            """,
            (ids, now, now),
        ).fetchall()
    }
    local = now.astimezone(DHAKA)
    day = (local.weekday() + 1) % 7  # 0 = Sunday, like shop_working_hours
    hours = {
        r["shop_id"]: r
        for r in conn.execute(
            """
            select shop_id, opens_at, closes_at from shop_working_hours
            where shop_id = any(%s) and day_of_week = %s and not is_closed
            """,
            (ids, day),
        ).fetchall()
    }
    clock = local.time().replace(tzinfo=None)

    cards = []
    for row in rows:
        today = hours.get(row["id"])
        open_now = today is not None and today["opens_at"] <= clock < today["closes_at"]
        cards.append(
            ShopCard(
                id=row["id"],
                name=row["name"],
                description=row["description"],
                address=row["address"],
                area=row["area"],
                city=row["city"],
                latitude=float(row["latitude"]),
                longitude=float(row["longitude"]),
                phone=row["phone"] or "",
                gender_category=row["gender_category"],
                status=row["status"],
                requires_booking_approval=row["requires_booking_approval"],
                allowed_payment_modes=list(row["allowed_payment_modes"]),
                cover_image_url=row["cover_image_url"],
                rating_average=float(row["rating_average"]),
                review_count=row["review_count"],
                created_at=_z(row["created_at"]),
                distance_km=round(
                    distance_km(lat, lng, float(row["latitude"]), float(row["longitude"])), 1
                ),
                from_price_poisha=prices.get(row["id"]),
                has_offer=row["id"] in with_offer,
                is_open_now=open_now,
                closes_at=_hhmm(today["closes_at"]) if open_now else None,
            )
        )
    return cards


def _approved_rows(conn: Connection) -> list[dict]:
    # A shop without a map pin cannot be placed, so it is not listed (submit needs a pin anyway).
    return conn.execute(
        "select * from shops where status = 'approved' and latitude is not null "
        "and longitude is not null"
    ).fetchall()


def _sort(cards: list[ShopCard], sort: Sort) -> list[ShopCard]:
    if sort == "rating":
        return sorted(cards, key=lambda c: (-c.rating_average, c.distance_km, c.name))
    if sort == "price":
        return sorted(
            cards,
            key=lambda c: (c.from_price_poisha is None, c.from_price_poisha or 0, c.distance_km),
        )
    return sorted(cards, key=lambda c: (c.distance_km, c.name))


@router.get("/shops", response_model=list[ShopCard])
def search_shops(
    q: str = Query(default="", max_length=80),
    gender: GenderCategory | None = None,
    min_rating: float = Query(default=0, ge=0, le=5),
    max_distance_km: float = Query(default=0, ge=0, le=500),
    max_from_price_poisha: int = Query(default=0, ge=0),
    has_offer: bool = False,
    open_now: bool = False,
    sort: Sort = "distance",
    lat: float = Query(default=DEFAULT_LAT, ge=-90, le=90),
    lng: float = Query(default=DEFAULT_LNG, ge=-180, le=180),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
) -> list[ShopCard]:
    """FR-02.1 / 02.2. A 0 or empty filter means "no filter"."""
    now = datetime.now(UTC)
    rows = _approved_rows(conn)
    needle = q.strip().lower()
    if needle:
        service_names: dict[uuid.UUID, list[str]] = {}
        for r in conn.execute(
            "select shop_id, name from services where is_active and shop_id = any(%s)",
            ([row["id"] for row in rows],),
        ).fetchall():
            service_names.setdefault(r["shop_id"], []).append(r["name"])
        rows = [
            row
            for row in rows
            if any(
                needle in text.lower()
                for text in [row["name"], row["area"], row["city"], *service_names.get(row["id"], [])]
            )
        ]
    if gender:  # "women" also keeps unisex shops, and the same for "men"
        rows = [row for row in rows if row["gender_category"] in (gender, "unisex")]
    if min_rating:
        rows = [row for row in rows if float(row["rating_average"]) >= min_rating]

    cards = _cards(conn, rows, lat, lng, now)
    if max_distance_km:
        cards = [c for c in cards if c.distance_km <= max_distance_km]
    if max_from_price_poisha:
        cards = [
            c
            for c in cards
            if c.from_price_poisha is not None and c.from_price_poisha <= max_from_price_poisha
        ]
    if has_offer:
        cards = [c for c in cards if c.has_offer]
    if open_now:
        cards = [c for c in cards if c.is_open_now]
    return _sort(cards, sort)[offset : offset + limit]


@router.get("/offers/featured", response_model=list[FeaturedOffer])
def featured_offers(
    limit: int = Query(default=4, ge=1, le=20),
    conn: Connection = Depends(get_conn),
) -> list[FeaturedOffer]:
    """Offers running now at approved shops, soonest to end first."""
    now = datetime.now(UTC)
    rows = conn.execute(
        """
        select o.id, o.shop_id, o.title, o.offer_type, o.discount_percent, o.discount_poisha,
               o.starts_at, o.ends_at, o.is_active, s.name as shop_name,
               array(select os.service_id from offer_services os where os.offer_id = o.id)
                 as service_ids
        from offers o join shops s on s.id = o.shop_id
        where s.status = 'approved' and o.is_active and o.starts_at <= %s and o.ends_at >= %s
        order by o.ends_at, o.id limit %s
        """,
        (now, now, limit),
    ).fetchall()
    return [
        FeaturedOffer(
            **{k: row[k] for k in row if k not in ("starts_at", "ends_at")},
            starts_at=_z(row["starts_at"]),
            ends_at=_z(row["ends_at"]),
        )
        for row in rows
    ]


@router.get("/shops/{shop_id}/details", response_model=ShopDetails)
def shop_details(
    shop_id: uuid.UUID,
    lat: float = Query(default=DEFAULT_LAT, ge=-90, le=90),
    lng: float = Query(default=DEFAULT_LNG, ge=-180, le=180),
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> ShopDetails:
    """FR-02.3 Everything the shop details page needs in one call."""
    now = datetime.now(UTC)
    row = conn.execute(
        "select * from shops where id = %s and status = 'approved' and latitude is not null "
        "and longitude is not null",
        (shop_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    (card,) = _cards(conn, [row], lat, lng, now)

    hours = conn.execute(
        "select * from shop_working_hours where shop_id = %s order by day_of_week", (shop_id,)
    ).fetchall()
    service_rows = conn.execute(
        "select * from services where shop_id = %s and is_active order by name, id", (shop_id,)
    ).fetchall()
    offers = [
        ShopOffer(
            id=o["id"],
            shop_id=shop_id,
            title=o["title"],
            offer_type=o["offer_type"],
            discount_percent=o["discount_percent"],
            discount_poisha=o["discount_poisha"],
            starts_at=_z(o["starts_at"]),
            ends_at=_z(o["ends_at"]),
            is_active=o["is_active"],
            service_ids=list(o["service_ids"]),
        )
        for o in active_offers(conn, shop_id, now)
    ]
    reviews = conn.execute(
        """
        select r.id, r.shop_id, p.full_name as customer_name, r.rating, r.comment,
               r.owner_reply, r.owner_replied_at, r.created_at
        from reviews r join profiles p on p.id = r.customer_id
        where r.shop_id = %s and not r.is_hidden
        order by r.created_at desc, r.id limit 50
        """,
        (shop_id,),
    ).fetchall()
    return ShopDetails(
        shop=card,
        working_hours=[
            WorkingHours(
                shop_id=shop_id,
                day_of_week=h["day_of_week"],
                opens_at=_hhmm(h["opens_at"]),
                closes_at=_hhmm(h["closes_at"]),
                is_closed=h["is_closed"],
            )
            for h in hours
        ],
        services=_service_responses(conn, service_rows, storage),
        offers=offers,
        reviews=[
            PublicReview(
                **{k: r[k] for k in r if k not in ("owner_replied_at", "created_at")},
                owner_replied_at=_z(r["owner_replied_at"]) if r["owner_replied_at"] else None,
                created_at=_z(r["created_at"]),
            )
            for r in reviews
        ],
    )
