"""FR-04.3 The customer cancels or reschedules a booking.

  GET  /api/v1/me/bookings/{id}/reschedule-options   days in the next 14 with free times
  POST /api/v1/me/bookings/{id}/reschedule           { "starts_at": "2026-12-10T04:00:00Z" }
  POST /api/v1/me/bookings/{id}/cancel               { "reason": "plans" }   (reason is optional)

The two POSTs answer with the updated booking in the `MyBooking` shape (FR-04.1), the same one the
pages already use. What may be done is decided by `customer_flags` in app/booking_rules.py, the rule
that fills `can_cancel` and `can_reschedule` in the list.

  * Changes are free until the shop's `cancellation_window_hours` before the start. After that:
    409 `change_window_closed`. A booking in another state: 409 `invalid_status`.
  * Rescheduling keeps the services, the price and the staff member, and uses the same slot rules
    as `/slots` (docs/slots.md). The booking's own time does not block its new time. The database
    exclusion constraint is the final judge: 409 `slot_taken`. A moved booking needs a new
    "I am coming" confirmation, so both confirmation columns are cleared.
  * Cancelling gives back everything that was paid (a processed `refunds` row per payment; there is
    no gateway call yet, that is FR-07.1), the same as when the shop cancels.
  * The shop owner is told with `notify()` (`booking_cancelled`, `booking_rescheduled`); a customer
    who got money back is told `refund_issued`.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.errors import ExclusionViolation
from pydantic import BaseModel, field_validator

from ..auth import CurrentUser, require_role
from ..availability import free_starts_by_day, staff_can_start
from ..booking_rules import DHAKA, customer_flags
from ..db import get_conn
from ..errors import ApiError
from ..notifications import notify
from .booking_actions import refund_everything
from .bookings import _MY_SELECT, MyBooking, _my_bookings, _service_names, _z

router = APIRouter(tags=["cancel or reschedule a booking (FR-04.3)"])
CustomerOnly = Depends(require_role("customer"))

RESCHEDULE_DAYS = 14  # the same as the mock in frontend/src/api/bookings.ts


class CancelBooking(BaseModel):
    reason: str = ""  # a code such as "plans", "time", "sick", "other", or free text; may be empty

    @field_validator("reason")
    @classmethod
    def reason_short(cls, value: str) -> str:
        value = value.strip()
        if len(value) > 500:
            raise ValueError("reason must be at most 500 characters")
        return value


class RescheduleBooking(BaseModel):
    starts_at: str  # ISO 8601 with a time zone


class RescheduleOption(BaseModel):
    date: str  # YYYY-MM-DD in Dhaka
    slots: list[str]  # start times, ISO UTC


# --- helpers -------------------------------------------------------------------

_CHANGE_SELECT = """
select b.id, b.shop_id, b.staff_id, b.starts_at, b.ends_at, b.status, b.hold_expires_at,
       b.confirmation_requested_at, b.customer_confirmed_at, b.paid_poisha,
       sh.cancellation_window_hours as window_hours, sh.owner_id, sh.name as shop_name
from bookings b
join shops sh on sh.id = b.shop_id
where b.id = %s and b.customer_id = %s
"""


def _load(conn: Connection, user: CurrentUser, booking_id: uuid.UUID, *, lock: bool) -> dict:
    sql = _CHANGE_SELECT + (" for update of b" if lock else "")
    row = conn.execute(sql, (booking_id, user.id)).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    return row


def _check_allowed(row: dict, flag: str, now: datetime) -> None:
    """`flag` is "can_cancel" or "can_reschedule" (from customer_flags)."""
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
    if flags[flag]:
        return
    deadline = row["starts_at"] - timedelta(hours=row["window_hours"])
    if row["status"] in ("pending", "confirmed") and now >= deadline:
        raise ApiError(
            409, "change_window_closed",
            f"Bookings can only be changed up to {row['window_hours']} hours before the start",
        )
    raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")


def _answer(conn: Connection, booking_id: uuid.UUID, now: datetime) -> MyBooking:
    row = conn.execute(f"{_MY_SELECT} where b.id = %s", (booking_id,)).fetchone()
    return _my_bookings(conn, [row], now)[0]


def _taka(poisha: int) -> str:
    """The amount as the notification texts show it, without the sign (10, or 10.5)."""
    return str(poisha // 100) if poisha % 100 == 0 else f"{poisha / 100:.2f}"


def _minutes(row: dict) -> int:
    return int((row["ends_at"] - row["starts_at"]).total_seconds() // 60)


# --- endpoints -----------------------------------------------------------------


@router.get("/me/bookings/{booking_id}/reschedule-options", response_model=list[RescheduleOption])
def reschedule_options(
    booking_id: uuid.UUID, user: CurrentUser = CustomerOnly, conn: Connection = Depends(get_conn)
) -> list[RescheduleOption]:
    """Days in the next two weeks that have free times for this booking (same staff member)."""
    now = datetime.now(UTC)
    row = _load(conn, user, booking_id, lock=False)
    _check_allowed(row, "can_reschedule", now)

    today = now.astimezone(DHAKA).date()
    days = [today + timedelta(days=offset) for offset in range(RESCHEDULE_DAYS)]
    free = free_starts_by_day(
        conn, shop_id=row["shop_id"], staff_id=row["staff_id"], days=days,
        duration_minutes=_minutes(row), now=now, ignore_booking_id=booking_id,
    )
    options: list[RescheduleOption] = []
    for day in days:
        # The time the booking already has is not a new time.
        slots = [_z(start) for start in free[day] if start != row["starts_at"]]
        if slots:
            options.append(RescheduleOption(date=day.isoformat(), slots=slots))
    return options


@router.post("/me/bookings/{booking_id}/reschedule", response_model=MyBooking)
def reschedule_booking(
    booking_id: uuid.UUID,
    body: RescheduleBooking,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> MyBooking:
    now = datetime.now(UTC)
    try:
        starts_at = datetime.fromisoformat(body.starts_at.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "invalid_start", "starts_at must be like 2026-12-10T04:00:00Z") from None
    if starts_at.tzinfo is None:
        raise ApiError(400, "invalid_start", "starts_at needs a time zone, for example 2026-12-10T04:00:00Z")
    starts_at = starts_at.astimezone(UTC)

    row = _load(conn, user, booking_id, lock=True)
    _check_allowed(row, "can_reschedule", now)
    if starts_at == row["starts_at"]:
        raise ApiError(400, "same_time", "The booking is already at this time")

    minutes = _minutes(row)
    if not staff_can_start(
        conn, shop_id=row["shop_id"], staff_id=row["staff_id"], starts_at=starts_at,
        duration_minutes=minutes, now=now, ignore_booking_id=booking_id,
    ):
        raise ApiError(409, "slot_taken", "This slot is no longer available")
    try:
        # A savepoint: the database has the last word on a double booking.
        with conn.transaction():
            changed = conn.execute(
                "update bookings set starts_at = %s, ends_at = %s, "
                "confirmation_requested_at = null, customer_confirmed_at = null "
                "where id = %s and status in ('pending', 'confirmed') returning id",
                (starts_at, starts_at + timedelta(minutes=minutes), booking_id),
            ).fetchone()
    except ExclusionViolation:
        raise ApiError(409, "slot_taken", "This slot is no longer available") from None
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")

    answer = _answer(conn, booking_id, now)
    names = _service_names(conn, [booking_id])[booking_id]
    # Last step of the request (see app/notifications.py).
    notify(
        conn, row["owner_id"], "booking_rescheduled",
        {"shop_name": row["shop_name"], "service_name": ", ".join(names)}, booking_id=booking_id,
    )
    return answer


@router.post("/me/bookings/{booking_id}/cancel", response_model=MyBooking)
def cancel_booking(
    booking_id: uuid.UUID,
    body: CancelBooking | None = None,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> MyBooking:
    """The customer cancels. Everything they paid is given back (inside the change window)."""
    now = datetime.now(UTC)
    reason = body.reason if body else ""
    row = _load(conn, user, booking_id, lock=True)
    _check_allowed(row, "can_cancel", now)

    changed = conn.execute(
        "update bookings set status = 'cancelled', cancelled_by = 'customer', cancel_reason = %s, "
        "hold_expires_at = null where id = %s and status in ('pending', 'confirmed') returning id",
        (reason or None, booking_id),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")
    refund_everything(conn, booking_id, reason or "Cancelled by the customer", user.id, now)
    refunded = conn.execute(
        "select coalesce(sum(refunded_poisha), 0)::int as total from payments where booking_id = %s",
        (booking_id,),
    ).fetchone()["total"]

    answer = _answer(conn, booking_id, now)
    names = _service_names(conn, [booking_id])[booking_id]
    params = {"shop_name": row["shop_name"], "service_name": ", ".join(names)}
    # Last steps of the request (see app/notifications.py).
    notify(conn, row["owner_id"], "booking_cancelled", params, booking_id=booking_id)
    if refunded > 0:
        notify(conn, user.id, "refund_issued", {**params, "amount": _taka(refunded)}, booking_id=booking_id)
    return answer
