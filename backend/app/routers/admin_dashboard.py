"""FR-10.4 Platform analytics: the numbers on the admin's home page. Read only.

Response shape = frontend/src/api/adminDashboard.ts (`AdminDashboard`).

  GET /api/v1/admin/dashboard    admin

  total_shops           approved shops
  pending_shops         shops waiting for the admin's decision
  total_users           every registered person (customers, owners, staff and admins)
  total_bookings        all bookings except cancelled ones, all time
  total_revenue_poisha  money paid online (bKash, Nagad, card) and not refunded; pay-at-shop is cash
                        collected at the shop and is not counted
  monthly               the last 6 months (UTC, the current month last), by the month a booking starts:
                        bookings except cancelled, and the online money of those bookings after
                        refunds. An empty list when the platform has no bookings yet.
  top_shops             up to 5 shops with the most bookings (cancelled left out; ties by revenue,
                        then name), with their bookings and online revenue
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..db import get_conn

router = APIRouter(tags=["admin dashboard (FR-10.4)"])
AdminOnly = Depends(require_role("admin"))

MONTHS = 6
TOP_SHOPS = 5

# Money that went through the platform: online payments, after refunds.
ONLINE_NET = "(p.amount_poisha - p.refunded_poisha)"
ONLINE_FILTER = "p.method <> 'pay_at_shop' and p.status in ('paid', 'refunded')"


class MonthlyStat(BaseModel):
    month: str  # YYYY-MM, first day of the month in UTC
    bookings: int
    revenue_poisha: int


class TopShop(BaseModel):
    shop_id: uuid.UUID
    shop_name: str
    bookings: int
    revenue_poisha: int


class AdminDashboard(BaseModel):
    total_shops: int
    pending_shops: int
    total_users: int
    total_bookings: int
    total_revenue_poisha: int
    monthly: list[MonthlyStat]
    top_shops: list[TopShop]


def last_months(now: datetime, count: int = MONTHS) -> list[str]:
    """The last `count` months as YYYY-MM in UTC, oldest first, the month of `now` last."""
    year, month = now.astimezone(UTC).year, now.astimezone(UTC).month
    out = []
    for _ in range(count):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return list(reversed(out))


def _count(conn: Connection, sql: str) -> int:
    return conn.execute(sql).fetchone()["n"]


@router.get("/admin/dashboard", response_model=AdminDashboard)
def get_dashboard(user: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)) -> AdminDashboard:
    months = last_months(datetime.now(UTC))
    first_month = f"{months[0]}-01"

    total_bookings = _count(conn, "select count(*)::int as n from bookings where status <> 'cancelled'")
    revenue = conn.execute(
        f"select coalesce(sum({ONLINE_NET}), 0)::int as n from payments p where {ONLINE_FILTER}"
    ).fetchone()["n"]

    monthly: list[MonthlyStat] = []
    if total_bookings > 0:
        booked = {
            row["month"]: row["n"]
            for row in conn.execute(
                "select to_char(starts_at at time zone 'UTC', 'YYYY-MM') as month, count(*)::int as n "
                "from bookings where status <> 'cancelled' and starts_at >= %s::date "
                "group by 1",
                (first_month,),
            ).fetchall()
        }
        earned = {
            row["month"]: row["n"]
            for row in conn.execute(
                f"select to_char(b.starts_at at time zone 'UTC', 'YYYY-MM') as month, "
                f"coalesce(sum({ONLINE_NET}), 0)::int as n "
                f"from payments p join bookings b on b.id = p.booking_id "
                f"where {ONLINE_FILTER} and b.status <> 'cancelled' and b.starts_at >= %s::date group by 1",
                (first_month,),
            ).fetchall()
        }
        monthly = [
            MonthlyStat(month=month, bookings=booked.get(month, 0), revenue_poisha=earned.get(month, 0))
            for month in months
        ]

    top = conn.execute(
        "select s.id, s.name, count(b.id)::int as bookings, "
        f"coalesce((select sum({ONLINE_NET}) from payments p join bookings pb on pb.id = p.booking_id "
        f"where pb.shop_id = s.id and pb.status <> 'cancelled' and {ONLINE_FILTER}), 0)::int as revenue "
        "from shops s join bookings b on b.shop_id = s.id and b.status <> 'cancelled' "
        "group by s.id, s.name order by bookings desc, revenue desc, s.name, s.id limit %s",
        (TOP_SHOPS,),
    ).fetchall()

    return AdminDashboard(
        total_shops=_count(conn, "select count(*)::int as n from shops where status = 'approved'"),
        pending_shops=_count(conn, "select count(*)::int as n from shops where status = 'pending'"),
        total_users=_count(conn, "select count(*)::int as n from profiles"),
        total_bookings=total_bookings,
        total_revenue_poisha=revenue,
        monthly=monthly,
        top_shops=[
            TopShop(shop_id=row["id"], shop_name=row["name"], bookings=row["bookings"], revenue_poisha=row["revenue"])
            for row in top
        ],
    )
