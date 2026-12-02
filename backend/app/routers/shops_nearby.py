"""FR-02.1 Nearby shops: the shops closest to a point, for the home page and the map.

Public, no login. Only approved shops that have a location are listed.
Response shape = frontend/src/api/shops.ts (`NearbyShop`).

  GET /api/v1/shops/nearby?limit=6&lat=23.81&lng=90.41    closest first

`lat` and `lng` go together; without them the distance is measured from central Dhaka, like the
mock. `distance_km` is the straight-line distance in kilometres, rounded to 0.1. The answer is a
plain list, not a page: `limit` is 1 to 50 (default 6).

This router must be included before `shops_public`, because `/shops/{shop_id}` there would take
"nearby" for an id.
"""

import math
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..booking_rules import DHAKA
from ..db import get_conn
from ..errors import ApiError

router = APIRouter(prefix="/shops", tags=["nearby shops (FR-02.1)"])

DHAKA_CENTER = (23.8103, 90.4125)
EARTH_RADIUS_KM = 6371


class NearbyShop(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    address: str
    area: str
    city: str
    latitude: float
    longitude: float
    phone: str
    gender_category: str
    status: str
    requires_booking_approval: bool
    allowed_payment_modes: list[str]
    cover_image_url: str | None
    rating_average: float
    review_count: int
    created_at: str
    distance_km: float
    from_price_poisha: int | None  # the cheapest active service, null when there is none
    is_open_now: bool
    closes_at: str | None  # "HH:MM" today, only when the shop is open now


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Straight-line distance over the earth (haversine), in kilometres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat, d_lon = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lon / 2) ** 2
    return EARTH_RADIUS_KM * 2 * math.asin(math.sqrt(a))


def _z(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _closes_at_today(conn: Connection, shop_ids: list[uuid.UUID], now: datetime) -> dict[uuid.UUID, str]:
    """For the shops that are open right now: today's closing time, 'HH:MM'."""
    local = now.astimezone(DHAKA)
    weekday = (local.weekday() + 1) % 7  # the database counts 0 = Sunday
    rows = conn.execute(
        """
        select shop_id, opens_at, closes_at
        from shop_working_hours
        where day_of_week = %s and not is_closed and shop_id = any(%s)
        """,
        (weekday, shop_ids),
    ).fetchall()
    here = local.time().replace(second=0, microsecond=0)
    return {
        row["shop_id"]: row["closes_at"].strftime("%H:%M")
        for row in rows
        if row["opens_at"] <= here < row["closes_at"]
    }


@router.get("/nearby", response_model=list[NearbyShop])
def nearby_shops(
    limit: int = Query(default=6, ge=1, le=50),
    lat: float | None = Query(default=None, ge=-90, le=90),
    lng: float | None = Query(default=None, ge=-180, le=180),
    conn: Connection = Depends(get_conn),
) -> list[NearbyShop]:
    if (lat is None) != (lng is None):
        raise ApiError(400, "invalid_location", "Send lat and lng together")
    here_lat, here_lng = (lat, lng) if lat is not None and lng is not None else DHAKA_CENTER

    rows = conn.execute(
        """
        select sh.id, sh.name, sh.description, sh.address, sh.area, sh.city,
               sh.latitude, sh.longitude, coalesce(sh.phone, '') as phone, sh.gender_category,
               sh.status, sh.requires_booking_approval, sh.allowed_payment_modes,
               sh.cover_image_url, sh.rating_average, sh.review_count, sh.created_at,
               (select min(s.price_poisha) from services s
                 where s.shop_id = sh.id and s.is_active) as from_price_poisha
        from shops sh
        where sh.status = 'approved' and sh.latitude is not null and sh.longitude is not null
        """
    ).fetchall()

    shops = []
    for row in rows:
        km = distance_km(here_lat, here_lng, float(row["latitude"]), float(row["longitude"]))
        shops.append((round(km, 1), row["name"], row))
    shops.sort(key=lambda item: (item[0], item[1]))
    shops = shops[:limit]

    closes = _closes_at_today(conn, [row["id"] for _, _, row in shops], datetime.now(UTC))
    return [
        NearbyShop(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            address=row["address"],
            area=row["area"],
            city=row["city"],
            latitude=float(row["latitude"]),
            longitude=float(row["longitude"]),
            phone=row["phone"],
            gender_category=row["gender_category"],
            status=row["status"],
            requires_booking_approval=row["requires_booking_approval"],
            allowed_payment_modes=row["allowed_payment_modes"],
            cover_image_url=row["cover_image_url"],
            rating_average=float(row["rating_average"]),
            review_count=row["review_count"],
            created_at=_z(row["created_at"]),
            distance_km=km,
            from_price_poisha=row["from_price_poisha"],
            is_open_now=row["id"] in closes,
            closes_at=closes.get(row["id"]),
        )
        for km, _, row in shops
    ]
