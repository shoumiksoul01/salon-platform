"""FR-04.2 Accept or reject a booking request, FR-04.4 move a booking through the visit.

  POST /api/v1/shops/me/bookings/{booking_id}/accept
  POST /api/v1/shops/me/bookings/{booking_id}/reject   { "reason": "..." }
  POST /api/v1/shops/me/bookings/{booking_id}/cancel   { "reason": "..." }   (the shop cancels)
  POST /api/v1/shops/me/bookings/{booking_id}/{arrive|start|complete|no_show}   (owner)
  POST /api/v1/staff/me/bookings/{booking_id}/{arrive|start|complete|no_show}   (staff, own bookings)

All answer with the updated booking in the `OwnerBooking` shape (FR-04.1). What may be done is decided
by app/booking_rules.py `owner_actions`, the same rule that fills `actions` in the list.

Money: rejecting or cancelling gives back everything that was paid (a processed `refunds` row per
payment and `payment_status` refunded; there is no gateway call yet, that is FR-07.1). Completing a
visit collects what is still unpaid at the shop (the whole total for pay at shop, the rest after a
deposit) as a `pay_at_shop` payment.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel, field_validator

from ..auth import CurrentUser, require_role
from ..booking_notices import notify_accepted, notify_rejected, notify_shop_cancelled
from ..booking_rules import owner_actions
from ..db import get_conn
from ..errors import ApiError
from .bookings import _SHOP_SELECT, OwnerBooking, _owner_bookings
from .shop import _load_shop_row

ProgressAction = Literal["arrive", "start", "complete", "no_show"]
PROGRESS = {  # action: (status it needs, status it gives)
    "arrive": ("confirmed", "arrived"),
    "start": ("arrived", "in_service"),
    "complete": ("in_service", "completed"),
    "no_show": ("confirmed", "no_show"),
}


class RejectBooking(BaseModel):
    reason: str  # the customer sees it

    @field_validator("reason")
    @classmethod
    def reason_needed(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 500:
            raise ValueError("reason must be 1 to 500 characters")
        return value


router = APIRouter(tags=["accept, reject and update a booking (FR-04.2, FR-04.4)"])
OwnerOnly = Depends(require_role("owner"))
StaffOnly = Depends(require_role("staff"))


def _own_booking(conn: Connection, user: CurrentUser, booking_id: uuid.UUID) -> dict:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    row = conn.execute(f"{_SHOP_SELECT} where b.id = %s and b.shop_id = %s", (booking_id, shop["id"])).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    return row


def _check_allowed(row: dict, action: str, now: datetime) -> None:
    if action not in owner_actions(row["status"], row["hold_expires_at"], row["starts_at"], now):
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")


def _answer(
    conn: Connection, booking_id: uuid.UUID, now: datetime, *, for_staff: bool = False
) -> OwnerBooking:
    row = conn.execute(f"{_SHOP_SELECT} where b.id = %s", (booking_id,)).fetchone()
    return _owner_bookings(conn, [row], now, for_staff=for_staff)[0]


def refund_everything(
    conn: Connection, booking_id: uuid.UUID, reason: str, user_id: uuid.UUID, now: datetime
) -> None:
    """Gives back all that was paid for the booking. A record only: no gateway is called yet."""
    payments = conn.execute(
        "select id, amount_poisha, refunded_poisha from payments "
        "where booking_id = %s and status = 'paid' and amount_poisha > refunded_poisha",
        (booking_id,),
    ).fetchall()
    for payment in payments:
        conn.execute(
            "update payments set refunded_poisha = amount_poisha, status = 'refunded' where id = %s",
            (payment["id"],),
        )
        conn.execute(
            "insert into refunds (payment_id, booking_id, amount_poisha, reason, status, created_by, "
            "processed_at) values (%s, %s, %s, %s, 'processed', %s, %s)",
            (payment["id"], booking_id, payment["amount_poisha"] - payment["refunded_poisha"], reason, user_id, now),
        )
    if payments:
        conn.execute("update bookings set payment_status = 'refunded' where id = %s", (booking_id,))


def _collect_the_rest(conn: Connection, row: dict, now: datetime) -> None:
    """The shop takes what is still unpaid when the visit ends."""
    rest = row["total_poisha"] - row["paid_poisha"]
    if rest <= 0:
        return
    conn.execute(
        "update bookings set paid_poisha = total_poisha, payment_status = 'paid' where id = %s", (row["id"],)
    )
    conn.execute(
        "insert into payments (booking_id, method, status, amount_poisha, paid_at) "
        "values (%s, 'pay_at_shop', 'paid', %s, %s)",
        (row["id"], rest, now),
    )


def _progress(conn: Connection, row: dict, action: str, now: datetime) -> None:
    _check_allowed(row, action, now)
    before, after = PROGRESS[action]
    changed = conn.execute(
        "update bookings set status = %s where id = %s and status = %s returning id",
        (after, row["id"], before),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")
    if action == "complete":
        _collect_the_rest(conn, row, now)


@router.post("/shops/me/bookings/{booking_id}/accept", response_model=OwnerBooking)
def accept_booking(
    booking_id: uuid.UUID, user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)
) -> OwnerBooking:
    now = datetime.now(UTC)
    row = _own_booking(conn, user, booking_id)
    _check_allowed(row, "accept", now)
    # The status in the where clause stops two answers (or a payment) from racing each other.
    changed = conn.execute(
        "update bookings set status = 'confirmed' "
        "where id = %s and status = 'pending' and hold_expires_at is null returning id",
        (booking_id,),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")
    notify_accepted(conn, booking_id)
    return _answer(conn, booking_id, now)


@router.post("/shops/me/bookings/{booking_id}/reject", response_model=OwnerBooking)
def reject_booking(
    booking_id: uuid.UUID,
    body: RejectBooking,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerBooking:
    now = datetime.now(UTC)
    row = _own_booking(conn, user, booking_id)
    _check_allowed(row, "reject", now)
    changed = conn.execute(
        "update bookings set status = 'cancelled', cancelled_by = 'shop', cancel_reason = %s "
        "where id = %s and status = 'pending' and hold_expires_at is null returning id",
        (body.reason, booking_id),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")
    refund_everything(conn, booking_id, body.reason, user.id, now)
    notify_rejected(conn, booking_id)
    return _answer(conn, booking_id, now)


@router.post("/shops/me/bookings/{booking_id}/cancel", response_model=OwnerBooking)
def cancel_booking(
    booking_id: uuid.UUID,
    body: RejectBooking,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerBooking:
    """The shop cancels a confirmed booking. The customer gets back everything they paid."""
    now = datetime.now(UTC)
    row = _own_booking(conn, user, booking_id)
    _check_allowed(row, "cancel", now)
    changed = conn.execute(
        "update bookings set status = 'cancelled', cancelled_by = 'shop', cancel_reason = %s "
        "where id = %s and status = 'confirmed' returning id",
        (body.reason, booking_id),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be changed this way now")
    refund_everything(conn, booking_id, body.reason, user.id, now)
    notify_shop_cancelled(conn, booking_id)
    return _answer(conn, booking_id, now)


@router.post("/shops/me/bookings/{booking_id}/{action}", response_model=OwnerBooking)
def progress_booking(
    booking_id: uuid.UUID,
    action: ProgressAction,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerBooking:
    now = datetime.now(UTC)
    _progress(conn, _own_booking(conn, user, booking_id), action, now)
    return _answer(conn, booking_id, now)


@router.post("/staff/me/bookings/{booking_id}/{action}", response_model=OwnerBooking)
def staff_progress_booking(
    booking_id: uuid.UUID,
    action: ProgressAction,
    user: CurrentUser = StaffOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerBooking:
    """A staff member moves one of their own bookings through the visit."""
    staff = conn.execute("select id, is_active from staff where user_id = %s", (user.id,)).fetchone()
    if staff is None:
        raise ApiError(404, "staff_not_found", "This login is not linked to a staff member")
    if not staff["is_active"]:
        raise ApiError(403, "staff_inactive", "This staff account is switched off")
    row = conn.execute(
        f"{_SHOP_SELECT} where b.id = %s and b.staff_id = %s", (booking_id, staff["id"])
    ).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    now = datetime.now(UTC)
    _progress(conn, row, action, now)
    return _answer(conn, booking_id, now, for_staff=True)

