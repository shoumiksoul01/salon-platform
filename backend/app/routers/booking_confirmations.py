"""FR-05.1 The shop asks the customer: "are you coming?"

  POST /api/v1/shops/me/bookings/{booking_id}/request_confirmation   (owner)

Allowed for a `confirmed` booking that starts within the next 24 hours, has not been asked yet and
is not confirmed by the customer (booking_rules.py `can_request_confirmation`). It sets
`confirmation_requested_at`, tells the customer with a `confirm_request` notification (in-app,
email and SMS) and answers with the updated booking (`OwnerBooking`). Releasing a slot nobody
confirmed is FR-05.3.

FR-05.2 The customer answers "I am coming":

  POST /api/v1/me/bookings/{booking_id}/confirm   (customer)

Allowed when the shop has asked and the customer has not answered yet (`can_confirm` in
booking_rules.py `customer_flags`). It sets `customer_confirmed_at` and answers with `MyBooking`.
Anything else: 409 `invalid_status`; not the customer's booking: 404 `booking_not_found`. The owner
is not sent a notification (there is no notification type for it); the owner's booking list shows
`customer_confirmed_at`.

`request_due_confirmations` does the same for every booking that is inside its shop's
`confirmation_lead_hours`. Nothing calls it yet: the scheduled job of FR-05.3 will.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from psycopg import Connection

from ..auth import CurrentUser, require_role
from ..booking_rules import can_request_confirmation
from ..db import get_conn
from ..errors import ApiError
from ..notifications import notify
from .booking_actions import _answer, _own_booking
from .booking_changes import _answer as _my_answer
from .bookings import MyBooking, OwnerBooking, _service_names

router = APIRouter(tags=["ask the customer to confirm (FR-05.1)"])
OwnerOnly = Depends(require_role("owner"))
CustomerOnly = Depends(require_role("customer"))


def _mark_asked(conn: Connection, booking_id: uuid.UUID, now: datetime) -> dict | None:
    """Sets confirmation_requested_at. None when the booking could not be asked (the where clause
    also stops two requests at the same moment from both going through)."""
    return conn.execute(
        "update bookings set confirmation_requested_at = %s "
        "where id = %s and status = 'confirmed' and confirmation_requested_at is null "
        "and customer_confirmed_at is null returning customer_id, shop_id",
        (now, booking_id),
    ).fetchone()


def _tell_customer(conn: Connection, booking_id: uuid.UUID, asked: dict) -> None:
    """The notification. Call it as the last step of a request (see app/notifications.py)."""
    shop = conn.execute("select name from shops where id = %s", (asked["shop_id"],)).fetchone()
    names = _service_names(conn, [booking_id])[booking_id]
    notify(
        conn, asked["customer_id"], "confirm_request",
        {"shop_name": shop["name"], "service_name": ", ".join(names)}, booking_id=booking_id,
    )


@router.post("/shops/me/bookings/{booking_id}/request_confirmation", response_model=OwnerBooking)
def request_confirmation(
    booking_id: uuid.UUID, user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)
) -> OwnerBooking:
    now = datetime.now(UTC)
    row = _own_booking(conn, user, booking_id)
    allowed = can_request_confirmation(
        status=row["status"],
        starts_at=row["starts_at"],
        confirmation_requested_at=row["confirmation_requested_at"],
        customer_confirmed_at=row["customer_confirmed_at"],
        now=now,
    )
    asked = _mark_asked(conn, booking_id, now) if allowed else None
    if asked is None:
        raise ApiError(409, "invalid_status", "This booking cannot be asked to confirm now")
    answer = _answer(conn, booking_id, now)
    _tell_customer(conn, booking_id, asked)
    return answer


@router.post("/me/bookings/{booking_id}/confirm", response_model=MyBooking)
def confirm_arrival(
    booking_id: uuid.UUID, user: CurrentUser = CustomerOnly, conn: Connection = Depends(get_conn)
) -> MyBooking:
    """FR-05.2: the customer says they are coming."""
    now = datetime.now(UTC)
    row = conn.execute(
        "select id from bookings where id = %s and customer_id = %s for update", (booking_id, user.id)
    ).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    # The where clause is the rule (the same as `can_confirm`), and it stops two answers at the same
    # moment from both going through.
    changed = conn.execute(
        "update bookings set customer_confirmed_at = %s "
        "where id = %s and status = 'confirmed' and confirmation_requested_at is not null "
        "and customer_confirmed_at is null returning id",
        (now, booking_id),
    ).fetchone()
    if changed is None:
        raise ApiError(409, "invalid_status", "This booking cannot be confirmed now")
    return _my_answer(conn, booking_id, now)


def request_due_confirmations(conn: Connection, now: datetime) -> int:
    """Asks every confirmed booking that starts within its shop's confirmation_lead_hours.
    Returns how many customers were asked."""
    rows = conn.execute(
        "select b.id from bookings b join shops s on s.id = b.shop_id "
        "where b.status = 'confirmed' and b.confirmation_requested_at is null "
        "and b.customer_confirmed_at is null and b.starts_at > %s::timestamptz "
        "and b.starts_at <= %s::timestamptz + s.confirmation_lead_hours * interval '1 hour' "
        "order by b.starts_at, b.id",
        (now, now),
    ).fetchall()
    count = 0
    for row in rows:
        asked = _mark_asked(conn, row["id"], now)
        if asked is not None:
            _tell_customer(conn, row["id"], asked)
            count += 1
    return count