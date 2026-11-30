"""FR-04.2 Accept or reject a booking request (owner).

  POST /api/v1/shops/me/bookings/{booking_id}/accept
  POST /api/v1/shops/me/bookings/{booking_id}/reject   { "reason": "..." }

Both answer with the updated booking in the `OwnerBooking` shape (FR-04.1). What the owner may do
is decided by app/booking_rules.py `owner_actions`, the same rule that fills `actions` in the list.
Rejecting does not refund: refunds are FR-07.3.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel, field_validator

from ..auth import CurrentUser, require_role
from ..booking_rules import owner_actions
from ..db import get_conn
from ..errors import ApiError
from .bookings import _SHOP_SELECT, OwnerBooking, _owner_bookings
from .shop import _load_shop_row

class RejectBooking(BaseModel):
    reason: str  # the customer sees it

    @field_validator("reason")
    @classmethod
    def reason_needed(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > 500:
            raise ValueError("reason must be 1 to 500 characters")
        return value


router = APIRouter(tags=["accept or reject a booking (FR-04.2)"])
OwnerOnly = Depends(require_role("owner"))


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


def _answer(conn: Connection, booking_id: uuid.UUID, now: datetime) -> OwnerBooking:
    row = conn.execute(f"{_SHOP_SELECT} where b.id = %s", (booking_id,)).fetchone()
    return _owner_bookings(conn, [row], now)[0]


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
    return _answer(conn, booking_id, now)
