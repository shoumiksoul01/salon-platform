"""FR-08.1 The customer reviews a finished visit.

  POST /api/v1/me/bookings/{id}/review     customer     body { rating, comment }

Rules: the booking is the customer's own and `completed`; one review per booking (the table has a
unique `booking_id`); rating 1 to 5; the comment is trimmed and may be empty, up to 500 characters
(the same number as the dialog). The shop's `rating_average` (one decimal) and `review_count` are
recalculated from its visible reviews in the same transaction. The shop owner gets the
`review_received` notification. The answer is the booking as `MyBooking` (`has_review` is true).

Errors: 404 `booking_not_found` (also another customer's booking), 409 `invalid_status` (not
completed), 409 `already_reviewed`, 422 for a rating outside 1 to 5 or a comment that is too long.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from ..notifications import notify
from .booking_changes import _answer
from .bookings import MyBooking

router = APIRouter(tags=["customer reviews (FR-08.1)"])
CustomerOnly = Depends(require_role("customer"))

COMMENT_MAX = 500


class ReviewBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=COMMENT_MAX)


def refresh_shop_rating(conn: Connection, shop_id: uuid.UUID) -> None:
    """Recalculates the shop's average and count from the reviews the admin has not hidden."""
    conn.execute(
        """
        update shops set
          rating_average = coalesce(
            (select round(avg(rating)::numeric, 1) from reviews
              where shop_id = %(shop)s and not is_hidden), 0),
          review_count = (select count(*) from reviews where shop_id = %(shop)s and not is_hidden)
        where id = %(shop)s
        """,
        {"shop": shop_id},
    )


@router.post("/me/bookings/{booking_id}/review", response_model=MyBooking)
def submit_review(
    booking_id: uuid.UUID,
    body: ReviewBody,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> MyBooking:
    row = conn.execute(
        """
        select b.id, b.shop_id, b.status, sh.owner_id, sh.name as shop_name
        from bookings b join shops sh on sh.id = b.shop_id
        where b.id = %s and b.customer_id = %s for update of b
        """,
        (booking_id, user.id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    if row["status"] != "completed":
        raise ApiError(409, "invalid_status", "Only a finished visit can be reviewed")
    try:
        with conn.transaction():  # a savepoint: a second review must not poison the request
            conn.execute(
                "insert into reviews (shop_id, booking_id, customer_id, rating, comment) "
                "values (%s, %s, %s, %s, %s)",
                (row["shop_id"], booking_id, user.id, body.rating, body.comment),
            )
    except UniqueViolation:
        raise ApiError(409, "already_reviewed", "This visit already has a review") from None
    refresh_shop_rating(conn, row["shop_id"])
    answer = _answer(conn, booking_id, datetime.now(UTC))
    # Last step of the request (see app/notifications.py).
    notify(conn, row["owner_id"], "review_received", {"shop_name": row["shop_name"]}, booking_id=booking_id)
    return answer
