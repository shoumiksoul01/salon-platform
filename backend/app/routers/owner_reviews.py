"""FR-08.2 The owner reads the reviews of the shop and answers them.

Response shape = frontend/src/api/ownerReviews.ts (`OwnerReview`).

  GET /api/v1/shops/me/reviews                owner    reviews of my shop, newest first (paginated)
  PUT /api/v1/shops/me/reviews/{id}/reply     owner    add or change my reply, body { reply }

One reply per review: a second PUT replaces the first. The reply is trimmed and must be 1 to 500
characters. Reviews hidden by the admin (FR-10.2) are not listed and cannot be answered.
Errors: 400 `reply_empty`, 400 `reply_too_long`, 404 `shop_not_found`, 404 `review_not_found`
(also for another shop's review). The customer gets no notification.
"""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from .bookings import _z
from .shop import _load_shop_row

router = APIRouter(tags=["owner reviews (FR-08.2)"])
OwnerOnly = Depends(require_role("owner"))

REPLY_MAX = 500  # the same number as REPLY_MAX in frontend/src/api/ownerReviews.ts


class OwnerReview(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    booking_id: uuid.UUID
    customer_id: uuid.UUID
    customer_name: str
    rating: int
    comment: str
    owner_reply: str | None
    owner_replied_at: str | None
    created_at: str


class OwnerReviewPage(BaseModel):
    items: list[OwnerReview]
    total: int
    limit: int
    offset: int


class ReplyBody(BaseModel):
    reply: str


_SELECT = """
select r.id, r.shop_id, r.booking_id, r.customer_id, p.full_name as customer_name,
       r.rating, r.comment, r.owner_reply, r.owner_replied_at, r.created_at
from reviews r
join profiles p on p.id = r.customer_id
"""


def _review(row: dict) -> OwnerReview:
    return OwnerReview(
        id=row["id"],
        shop_id=row["shop_id"],
        booking_id=row["booking_id"],
        customer_id=row["customer_id"],
        customer_name=row["customer_name"],
        rating=row["rating"],
        comment=row["comment"],
        owner_reply=row["owner_reply"],
        owner_replied_at=_z(row["owner_replied_at"]),
        created_at=_z(row["created_at"]),
    )


def _my_shop(conn: Connection, user: CurrentUser) -> dict:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    return shop


@router.get("/shops/me/reviews", response_model=OwnerReviewPage)
def list_reviews(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerReviewPage:
    shop = _my_shop(conn, user)
    where = "where r.shop_id = %s and not r.is_hidden"
    total = conn.execute(
        f"select count(*) as n from reviews r {where}", (shop["id"],)
    ).fetchone()["n"]
    rows = conn.execute(
        f"{_SELECT} {where} order by r.created_at desc, r.id limit %s offset %s",
        (shop["id"], limit, offset),
    ).fetchall()
    return OwnerReviewPage(items=[_review(row) for row in rows], total=total, limit=limit, offset=offset)


@router.put("/shops/me/reviews/{review_id}/reply", response_model=OwnerReview)
def save_reply(
    review_id: uuid.UUID,
    body: ReplyBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerReview:
    shop = _my_shop(conn, user)
    text = body.reply.strip()
    if not text:
        raise ApiError(400, "reply_empty", "Write a reply first")
    if len(text) > REPLY_MAX:
        raise ApiError(400, "reply_too_long", f"A reply has at most {REPLY_MAX} characters")

    updated = conn.execute(
        """
        update reviews
        set owner_reply = %s, owner_replied_at = %s
        where id = %s and shop_id = %s and not is_hidden
        returning id
        """,
        (text, datetime.now(UTC), review_id, shop["id"]),
    ).fetchone()
    if updated is None:
        raise ApiError(404, "review_not_found", "This review does not exist")

    row = conn.execute(f"{_SELECT} where r.id = %s", (review_id,)).fetchone()
    return _review(row)
