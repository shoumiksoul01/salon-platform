"""FR-01.3 Offers: discounts and combos on the signed-in owner's services.

Item shape = frontend/src/api/offers.ts (`OwnerOffer`) and the rules match
pages/owner/OffersPanel.tsx, so wiring is only a swap.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from .shop import _get_or_create_shop_row

router = APIRouter(prefix="/shops/me/offers", tags=["offers (FR-01.3)"])

PERCENT_MAX = 90
OfferType = Literal["percentage", "fixed", "combo"]


class OfferBody(BaseModel):
    """The whole offer form. Create and edit send the same fields."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    title: str = Field(min_length=2, max_length=80)
    offer_type: OfferType
    discount_percent: int | None = Field(default=None, ge=1, le=PERCENT_MAX)
    discount_poisha: int | None = Field(default=None, gt=0, le=2_147_483_647)
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    service_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)

    @model_validator(mode="after")
    def check_rest(self) -> "OfferBody":
        if self.ends_at <= self.starts_at:
            raise ValueError("ends_at must be after starts_at")
        if self.offer_type == "percentage":
            if self.discount_percent is None or self.discount_poisha is not None:
                raise ValueError("a percentage offer needs discount_percent only")
        elif self.discount_poisha is None or self.discount_percent is not None:
            raise ValueError("a fixed or combo offer needs discount_poisha only")
        if len(set(self.service_ids)) != len(self.service_ids):
            raise ValueError("service_ids cannot repeat")
        if self.offer_type == "combo" and len(self.service_ids) < 2:
            raise ValueError("a combo needs at least two services")
        return self


class Offer(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    title: str
    offer_type: OfferType
    discount_percent: int | None
    discount_poisha: int | None
    starts_at: str  # ISO 8601, UTC
    ends_at: str
    is_active: bool
    service_ids: list[uuid.UUID]


class OfferList(BaseModel):
    items: list[Offer]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _responses(conn: Connection, rows: list[dict]) -> list[Offer]:
    services: dict[uuid.UUID, list[uuid.UUID]] = {row["id"]: [] for row in rows}
    links = conn.execute(
        """
        select offer_id, service_id from offer_services
        where offer_id = any(%s) order by service_id
        """,
        (list(services),),
    ).fetchall()
    for link in links:
        services[link["offer_id"]].append(link["service_id"])
    return [
        Offer(
            **{
                key: row[key]
                for key in Offer.model_fields
                if key not in ("starts_at", "ends_at", "service_ids")
            },
            starts_at=_iso(row["starts_at"]),
            ends_at=_iso(row["ends_at"]),
            service_ids=services[row["id"]],
        )
        for row in rows
    ]


def _check_services(conn: Connection, shop_id: uuid.UUID, body: OfferBody) -> None:
    """The services must be this shop's, and a money discount must stay below the
    price it is taken from (the cheapest service, or the whole combo)."""
    prices = [
        row["price_poisha"]
        for row in conn.execute(
            "select price_poisha from services where shop_id = %s and id = any(%s)",
            (shop_id, body.service_ids),
        ).fetchall()
    ]
    if len(prices) != len(body.service_ids):
        raise ApiError(400, "unknown_service", "Pick services of your own shop")
    if body.discount_poisha is not None:
        limit = sum(prices) if body.offer_type == "combo" else min(prices)
        if body.discount_poisha >= limit:
            raise ApiError(400, "discount_too_big", "The discount must be below the price")


def _link_services(conn: Connection, offer_id: uuid.UUID, service_ids: list[uuid.UUID]) -> None:
    for service_id in service_ids:
        conn.execute(
            "insert into offer_services (offer_id, service_id) values (%s, %s)",
            (offer_id, service_id),
        )


def _values(body: OfferBody) -> tuple:
    return (
        body.title,
        body.offer_type,
        body.discount_percent,
        body.discount_poisha,
        body.starts_at,
        body.ends_at,
    )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

OwnerOnly = Depends(require_role("owner"))


@router.get("", response_model=OfferList)
def list_offers(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OfferList:
    shop = _get_or_create_shop_row(conn, user)
    count = conn.execute(
        "select count(*) as n from offers where shop_id = %s", (shop["id"],)
    ).fetchone()
    assert count is not None
    # Running, scheduled and ended offers; the page sorts them by state.
    rows = conn.execute(
        """
        select * from offers where shop_id = %s
        order by created_at desc, id limit %s offset %s
        """,
        (shop["id"], limit, offset),
    ).fetchall()
    return OfferList(items=_responses(conn, rows), total=count["n"], limit=limit, offset=offset)


@router.post("", response_model=Offer, status_code=201)
def create_offer(
    body: OfferBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> Offer:
    shop = _get_or_create_shop_row(conn, user)
    if body.ends_at <= datetime.now(UTC):
        raise ApiError(400, "end_in_past", "The offer must end in the future")
    _check_services(conn, shop["id"], body)
    row = conn.execute(
        """
        insert into offers (shop_id, title, offer_type, discount_percent, discount_poisha,
                            starts_at, ends_at)
        values (%s, %s, %s, %s, %s, %s, %s) returning *
        """,
        (shop["id"], *_values(body)),
    ).fetchone()
    assert row is not None
    _link_services(conn, row["id"], body.service_ids)
    conn.commit()
    return _responses(conn, [row])[0]


@router.patch("/{offer_id}", response_model=Offer)
def update_offer(
    offer_id: uuid.UUID,
    body: OfferBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> Offer:
    shop = _get_or_create_shop_row(conn, user)
    found = conn.execute(
        "select ends_at, is_active from offers where id = %s and shop_id = %s for update",
        (offer_id, shop["id"]),
    ).fetchone()
    if found is None:
        raise ApiError(404, "offer_not_found", "Offer not found")
    _check_services(conn, shop["id"], body)
    # An ended offer comes back only if the owner gives it a new end in the future.
    # Otherwise it can be corrected, but it stays ended.
    now = datetime.now(UTC)
    new_end = body.ends_at != found["ends_at"] and body.ends_at > now
    is_active = found["is_active"] or new_end
    row = conn.execute(
        """
        update offers set title = %s, offer_type = %s, discount_percent = %s,
                          discount_poisha = %s, starts_at = %s, ends_at = %s, is_active = %s
        where id = %s returning *
        """,
        (*_values(body), is_active, offer_id),
    ).fetchone()
    assert row is not None
    conn.execute("delete from offer_services where offer_id = %s", (offer_id,))
    _link_services(conn, offer_id, body.service_ids)
    conn.commit()
    return _responses(conn, [row])[0]


@router.post("/{offer_id}/end", response_model=Offer)
def end_offer(
    offer_id: uuid.UUID,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> Offer:
    shop = _get_or_create_shop_row(conn, user)
    # A running offer now ends at this moment. A scheduled one keeps its dates (the
    # end cannot be before the start) and is only switched off.
    row = conn.execute(
        """
        update offers
        set is_active = false,
            ends_at = case when starts_at < now() then least(ends_at, now()) else ends_at end
        where id = %s and shop_id = %s returning *
        """,
        (offer_id, shop["id"]),
    ).fetchone()
    if row is None:
        raise ApiError(404, "offer_not_found", "Offer not found")
    conn.commit()
    return _responses(conn, [row])[0]
