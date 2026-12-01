"""FR-04.1 View bookings: the customer's own bookings, the shop's bookings and the staff
member's day. Read only. Changing a booking is FR-04.2 to FR-04.4 (not in this file).

Response shapes = frontend/src/api/bookings.ts (`MyBooking`), api/ownerBookings.ts
(`OwnerBooking`) and api/staffBookings.ts (`StaffDay`).

  GET /api/v1/me/bookings            customer   all my bookings (paginated)
  GET /api/v1/shops/me/bookings      owner      all bookings of my shop (paginated, filters)
  GET /api/v1/staff/me/bookings      staff      my bookings today and in the next 7 days

Every booking carries the things the page may do right now (`actions`, `can_cancel`, ...),
worked out in app/booking_rules.py, so the pages hold no status rules.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..booking_rules import (
    DHAKA,
    can_request_confirmation,
    customer_flags,
    dhaka_day_bounds,
    owner_actions,
    staff_actions,
)
from ..db import get_conn
from ..errors import ApiError
from .shop import _load_shop_row

router = APIRouter(tags=["view bookings (FR-04.1)"])
CustomerOnly = Depends(require_role("customer"))
OwnerOnly = Depends(require_role("owner"))
StaffOnly = Depends(require_role("staff"))

BookingStatus = Literal[
    "pending", "confirmed", "arrived", "in_service", "completed", "cancelled", "no_show"
]
PaymentMethod = Literal["bkash", "nagad", "card", "pay_at_shop"]
PaymentStatus = Literal["pending", "paid", "failed", "refunded"]
CancelledBy = Literal["customer", "shop", "system"]

UPCOMING_DAYS = 7  # the staff page shows today and the next 7 days


# --- models --------------------------------------------------------------------


class MyBooking(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    shop_name: str
    staff_name: str | None
    service_names: list[str]
    starts_at: str
    ends_at: str
    status: BookingStatus
    total_poisha: int
    paid_poisha: int
    refunded_poisha: int
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    hold_expires_at: str | None
    confirmation_requested_at: str | None
    customer_confirmed_at: str | None
    cancelled_by: CancelledBy | None
    has_review: bool
    can_reschedule: bool
    can_cancel: bool
    can_confirm: bool
    refund_on_cancel_poisha: int
    change_deadline: str | None


class OwnerBooking(BaseModel):
    id: uuid.UUID
    customer_name: str
    customer_no_shows: int  # the customer's earlier no-shows (the warning in FR-05.4)
    staff_id: uuid.UUID | None
    staff_name: str | None
    service_names: list[str]
    starts_at: str
    ends_at: str
    status: BookingStatus
    total_poisha: int
    paid_poisha: int
    payment_method: PaymentMethod
    payment_status: PaymentStatus
    hold_expires_at: str | None
    cancelled_by: CancelledBy | None
    cancel_reason: str | None
    confirmation_requested_at: str | None
    customer_confirmed_at: str | None
    can_request_confirmation: bool
    actions: list[str]


class MyBookingPage(BaseModel):
    items: list[MyBooking]
    total: int
    limit: int
    offset: int


class OwnerBookingPage(BaseModel):
    items: list[OwnerBooking]
    total: int
    limit: int
    offset: int


class StaffDay(BaseModel):
    staff_name: str
    today: list[OwnerBooking]  # today's bookings, soonest first (cancelled ones left out)
    upcoming: list[OwnerBooking]  # pending and confirmed of the next 7 days, soonest first


# --- helpers -------------------------------------------------------------------


def _z(value: datetime | None) -> str | None:
    """ISO 8601 in UTC with Z (docs/api-conventions.md)."""
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _service_names(conn: Connection, booking_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    names: dict[uuid.UUID, list[str]] = {booking_id: [] for booking_id in booking_ids}
    if not booking_ids:
        return names
    rows = conn.execute(
        """
        select bi.booking_id, s.name
        from booking_items bi
        join services s on s.id = bi.service_id
        where bi.booking_id = any(%s)
        order by s.name, bi.id
        """,
        (booking_ids,),
    ).fetchall()
    for row in rows:
        names[row["booking_id"]].append(row["name"])
    return names


def _day_start(day: date) -> datetime:
    """Start of a Dhaka calendar day, in UTC."""
    return datetime(day.year, day.month, day.day, tzinfo=DHAKA).astimezone(UTC)


# --- customer ------------------------------------------------------------------

_MY_SELECT = """
select b.id, b.shop_id, sh.name as shop_name, sh.cancellation_window_hours as window_hours,
       st.full_name as staff_name, b.starts_at, b.ends_at, b.status,
       b.total_poisha, b.paid_poisha,
       coalesce((select sum(p.refunded_poisha) from payments p where p.booking_id = b.id), 0)::int
         as refunded_poisha,
       b.payment_method, b.payment_status, b.hold_expires_at, b.confirmation_requested_at,
       b.customer_confirmed_at, b.cancelled_by,
       exists (select 1 from reviews r where r.booking_id = b.id) as has_review
from bookings b
join shops sh on sh.id = b.shop_id
left join staff st on st.id = b.staff_id
"""


@router.get("/me/bookings", response_model=MyBookingPage)
def list_my_bookings(
    status: BookingStatus | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> MyBookingPage:
    where = "where b.customer_id = %s"
    params: list = [user.id]
    if status is not None:
        where += " and b.status = %s"
        params.append(status)

    total = conn.execute(f"select count(*) as n from bookings b {where}", params).fetchone()["n"]
    rows = conn.execute(
        f"{_MY_SELECT} {where} order by b.starts_at desc, b.id limit %s offset %s",
        [*params, limit, offset],
    ).fetchall()

    items = _my_bookings(conn, rows, datetime.now(UTC))
    return MyBookingPage(items=items, total=total, limit=limit, offset=offset)


def _my_bookings(conn: Connection, rows: list[dict], now: datetime) -> list[MyBooking]:
    """Rows of `_MY_SELECT` as the customer's bookings (also used by FR-04.3)."""
    names = _service_names(conn, [row["id"] for row in rows])
    items: list[MyBooking] = []
    for row in rows:
        flags = customer_flags(
            status=row["status"],
            starts_at=row["starts_at"],
            hold_expires_at=row["hold_expires_at"],
            confirmation_requested_at=row["confirmation_requested_at"],
            customer_confirmed_at=row["customer_confirmed_at"],
            paid_poisha=row["paid_poisha"],
            window_hours=row["window_hours"],
            now=now,
        )
        flags["change_deadline"] = _z(flags["change_deadline"])
        items.append(
            MyBooking(
                id=row["id"],
                shop_id=row["shop_id"],
                shop_name=row["shop_name"],
                staff_name=row["staff_name"],
                service_names=names[row["id"]],
                starts_at=_z(row["starts_at"]),
                ends_at=_z(row["ends_at"]),
                status=row["status"],
                total_poisha=row["total_poisha"],
                paid_poisha=row["paid_poisha"],
                refunded_poisha=row["refunded_poisha"],
                payment_method=row["payment_method"],
                payment_status=row["payment_status"],
                hold_expires_at=_z(row["hold_expires_at"]),
                confirmation_requested_at=_z(row["confirmation_requested_at"]),
                customer_confirmed_at=_z(row["customer_confirmed_at"]),
                cancelled_by=row["cancelled_by"],
                has_review=row["has_review"],
                **flags,
            )
        )
    return items


# --- owner and staff -----------------------------------------------------------

_SHOP_SELECT = """
select b.id, b.staff_id, st.full_name as staff_name, p.full_name as customer_name,
       (select count(*) from bookings nb
         where nb.customer_id = b.customer_id and nb.status = 'no_show' and nb.id <> b.id)::int
         as customer_no_shows,
       b.starts_at, b.ends_at, b.status, b.total_poisha, b.paid_poisha,
              b.payment_method, b.payment_status, b.hold_expires_at, b.cancelled_by, b.cancel_reason,
       b.confirmation_requested_at, b.customer_confirmed_at
from bookings b
join profiles p on p.id = b.customer_id
left join staff st on st.id = b.staff_id
"""


def _owner_bookings(
    conn: Connection, rows: list[dict], now: datetime, *, for_staff: bool = False
) -> list[OwnerBooking]:
    names = _service_names(conn, [row["id"] for row in rows])
    items: list[OwnerBooking] = []
    for row in rows:
        actions = owner_actions(row["status"], row["hold_expires_at"], row["starts_at"], now)
        items.append(
            OwnerBooking(
                id=row["id"],
                customer_name=row["customer_name"],
                customer_no_shows=row["customer_no_shows"],
                staff_id=row["staff_id"],
                staff_name=row["staff_name"],
                service_names=names[row["id"]],
                starts_at=_z(row["starts_at"]),
                ends_at=_z(row["ends_at"]),
                status=row["status"],
                total_poisha=row["total_poisha"],
                paid_poisha=row["paid_poisha"],
                payment_method=row["payment_method"],
                payment_status=row["payment_status"],
                hold_expires_at=_z(row["hold_expires_at"]),
                cancelled_by=row["cancelled_by"],
                cancel_reason=row["cancel_reason"],
                confirmation_requested_at=_z(row["confirmation_requested_at"]),
                customer_confirmed_at=_z(row["customer_confirmed_at"]),
                can_request_confirmation=not for_staff
                and can_request_confirmation(
                    status=row["status"],
                    starts_at=row["starts_at"],
                    confirmation_requested_at=row["confirmation_requested_at"],
                    customer_confirmed_at=row["customer_confirmed_at"],
                    now=now,
                ),
                actions=staff_actions(actions) if for_staff else actions,
            )
        )
    return items


@router.get("/shops/me/bookings", response_model=OwnerBookingPage)
def list_shop_bookings(
    status: BookingStatus | None = None,
    staff_id: uuid.UUID | None = None,
    date_from: date | None = None,  # Dhaka day, included
    date_to: date | None = None,  # Dhaka day, included
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerBookingPage:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    if date_from and date_to and date_from > date_to:
        raise ApiError(400, "invalid_range", "date_from must not be after date_to")

    where = "where b.shop_id = %s"
    params: list = [shop["id"]]
    if status is not None:
        where += " and b.status = %s"
        params.append(status)
    if staff_id is not None:
        where += " and b.staff_id = %s"
        params.append(staff_id)
    if date_from is not None:
        where += " and b.starts_at >= %s"
        params.append(_day_start(date_from))
    if date_to is not None:
        where += " and b.starts_at < %s"
        params.append(_day_start(date_to + timedelta(days=1)))

    total = conn.execute(f"select count(*) as n from bookings b {where}", params).fetchone()["n"]
    rows = conn.execute(
        f"{_SHOP_SELECT} {where} order by b.starts_at desc, b.id limit %s offset %s",
        [*params, limit, offset],
    ).fetchall()
    items = _owner_bookings(conn, rows, datetime.now(UTC))
    return OwnerBookingPage(items=items, total=total, limit=limit, offset=offset)


@router.get("/staff/me/bookings", response_model=StaffDay)
def my_staff_day(
    user: CurrentUser = StaffOnly,
    conn: Connection = Depends(get_conn),
) -> StaffDay:
    staff = conn.execute(
        "select id, full_name, is_active from staff where user_id = %s", (user.id,)
    ).fetchone()
    if staff is None:
        raise ApiError(404, "staff_not_found", "This login is not linked to a staff member")
    if not staff["is_active"]:
        raise ApiError(403, "staff_inactive", "This staff account is switched off")

    now = datetime.now(UTC)
    day_start, day_end = dhaka_day_bounds(now)
    last_end = day_end + timedelta(days=UPCOMING_DAYS)

    rows = conn.execute(
        f"""
        {_SHOP_SELECT}
        where b.staff_id = %s
          and (
            (b.starts_at >= %s and b.starts_at < %s and b.status <> 'cancelled')
            or (b.starts_at >= %s and b.starts_at < %s and b.status in ('pending', 'confirmed'))
          )
        order by b.starts_at, b.id
        """,
        (staff["id"], day_start, day_end, day_end, last_end),
    ).fetchall()

    items = _owner_bookings(conn, rows, now, for_staff=True)
    today = [item for item, row in zip(items, rows) if row["starts_at"] < day_end]
    upcoming = [item for item, row in zip(items, rows) if row["starts_at"] >= day_end]
    return StaffDay(staff_name=staff["full_name"], today=today, upcoming=upcoming)
