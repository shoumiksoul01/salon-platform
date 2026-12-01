"""FR-09.1 Shop dashboard: the numbers and lists on the owner's home page. Read only.

Response shape = frontend/src/api/dashboard.ts (`OwnerDashboard`).

  GET /api/v1/shops/me/dashboard    owner    today, the next 7 days, popular services, the queue

"Today" is the Dhaka calendar day. The numbers follow the mock in dashboard.ts:
  today_count            bookings that start today, cancelled ones left out
  today_left_count       of those, the ones not finished (pending, confirmed, arrived, in service)
  today_earnings_poisha  total price of today's completed bookings
  waiting_count          people waiting in the live queue right now
  today_bookings         today's bookings, in time order
  upcoming_bookings      pending and confirmed bookings from tomorrow to 7 days ahead
  popular_services       most booked services of the last 30 days (cancelled and no-show not
                         counted), at most 5
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..booking_rules import dhaka_day_bounds
from ..db import get_conn
from ..errors import ApiError
from .bookings import BookingStatus, _service_names, _z
from .shop import _load_shop_row

router = APIRouter(tags=["shop dashboard (FR-09.1)"])
OwnerOnly = Depends(require_role("owner"))

UPCOMING_DAYS = 7
POPULAR_DAYS = 30
POPULAR_LIMIT = 5
NOT_FINISHED = ("pending", "confirmed", "arrived", "in_service")


class DashboardBooking(BaseModel):
    id: uuid.UUID
    starts_at: str
    ends_at: str
    customer_name: str
    staff_name: str | None
    service_names: list[str]
    status: BookingStatus
    total_poisha: int


class PopularService(BaseModel):
    service_name: str
    count: int  # how many times it was booked in the last 30 days


class OwnerDashboard(BaseModel):
    shop_name: str
    today_count: int
    today_left_count: int
    today_earnings_poisha: int
    waiting_count: int
    today_bookings: list[DashboardBooking]
    upcoming_bookings: list[DashboardBooking]
    popular_services: list[PopularService]


@router.get("/shops/me/dashboard", response_model=OwnerDashboard)
def owner_dashboard(
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerDashboard:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")

    now = datetime.now(UTC)
    day_start, day_end = dhaka_day_bounds(now)
    last_end = day_end + timedelta(days=UPCOMING_DAYS)
    popular_from, _ = dhaka_day_bounds(now - timedelta(days=POPULAR_DAYS))

    rows = conn.execute(
        """
        select b.id, b.starts_at, b.ends_at, b.status, b.total_poisha,
               p.full_name as customer_name, st.full_name as staff_name
        from bookings b
        join profiles p on p.id = b.customer_id
        left join staff st on st.id = b.staff_id
        where b.shop_id = %s
          and (
            (b.starts_at >= %s and b.starts_at < %s and b.status <> 'cancelled')
            or (b.starts_at >= %s and b.starts_at < %s and b.status in ('pending', 'confirmed'))
          )
        order by b.starts_at, b.id
        """,
        (shop["id"], day_start, day_end, day_end, last_end),
    ).fetchall()

    names = _service_names(conn, [row["id"] for row in rows])
    today: list[DashboardBooking] = []
    upcoming: list[DashboardBooking] = []
    for row in rows:
        item = DashboardBooking(
            id=row["id"],
            starts_at=_z(row["starts_at"]),
            ends_at=_z(row["ends_at"]),
            customer_name=row["customer_name"],
            staff_name=row["staff_name"],
            service_names=names[row["id"]],
            status=row["status"],
            total_poisha=row["total_poisha"],
        )
        (today if row["starts_at"] < day_end else upcoming).append(item)

    waiting = conn.execute(
        "select count(*) as n from queue_entries where shop_id = %s and status = 'waiting'",
        (shop["id"],),
    ).fetchone()["n"]

    tally = conn.execute(
        """
        select s.name as service_name, count(*)::int as n
        from booking_items bi
        join bookings b on b.id = bi.booking_id
        join services s on s.id = bi.service_id
        where b.shop_id = %s
          and b.starts_at >= %s and b.starts_at < %s
          and b.status not in ('cancelled', 'no_show')
        group by s.name
        """,
        (shop["id"], popular_from, day_end),
    ).fetchall()
    # Most booked first; the same count is ordered by name, so the answer never jumps around.
    ranked = sorted(tally, key=lambda row: (-row["n"], row["service_name"]))
    popular = [
        PopularService(service_name=row["service_name"], count=row["n"])
        for row in ranked[:POPULAR_LIMIT]
    ]

    return OwnerDashboard(
        shop_name=shop["name"],
        today_count=len(today),
        today_left_count=sum(1 for item in today if item.status in NOT_FINISHED),
        today_earnings_poisha=sum(item.total_poisha for item in today if item.status == "completed"),
        waiting_count=waiting,
        today_bookings=today,
        upcoming_bookings=upcoming,
        popular_services=popular,
    )