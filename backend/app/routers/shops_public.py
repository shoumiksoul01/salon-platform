"""FR-03.1 Choose services and staff: what a customer can see before booking.
Also the public offers (BOOK-01) and the priced review of a booking (BOOK-03).

Public, no login. Only an approved shop is visible; a draft, pending, rejected or
suspended shop answers 404, the same as an unknown id, so nothing leaks.
Response shapes = frontend/src/api/bookFlow.ts (`Service`, `BookableStaff`).
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..availability import active_offers, capable_staff, free_starts_by_day
from ..booking_create import best_offer
from ..db import get_conn
from ..errors import ApiError
from ..slots import DHAKA
from ..storage import Storage, get_storage
from .offers import Offer, OfferList
from .offers import _responses as _offer_responses
from .services import ServiceList, _responses

router = APIRouter(prefix="/shops", tags=["booking options (FR-03.1)"])


class PublicShop(BaseModel):
    id: uuid.UUID
    name: str
    address: str


class BookableStaff(BaseModel):
    id: uuid.UUID
    full_name: str
    role_title: str
    service_ids: list[uuid.UUID]  # the active services this person does


class BookableStaffList(BaseModel):
    items: list[BookableStaff]
    total: int
    limit: int
    offset: int


def _approved_shop(conn: Connection, shop_id: uuid.UUID) -> dict:
    shop = conn.execute(
        "select id, name, address from shops where id = %s and status = 'approved'", (shop_id,)
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    return shop


@router.get("/{shop_id}", response_model=PublicShop)
def get_shop(shop_id: uuid.UUID, conn: Connection = Depends(get_conn)) -> dict:
    return _approved_shop(conn, shop_id)


@router.get("/{shop_id}/services", response_model=ServiceList)
def list_shop_services(
    shop_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> ServiceList:
    _approved_shop(conn, shop_id)
    count = conn.execute(
        "select count(*) as n from services where shop_id = %s and is_active", (shop_id,)
    ).fetchone()
    assert count is not None
    rows = conn.execute(
        """
        select * from services where shop_id = %s and is_active
        order by name, id limit %s offset %s
        """,
        (shop_id, limit, offset),
    ).fetchall()
    return ServiceList(
        items=_responses(conn, rows, storage), total=count["n"], limit=limit, offset=offset
    )


@router.get("/{shop_id}/staff", response_model=BookableStaffList)
def list_shop_staff(
    shop_id: uuid.UUID,
    service_ids: list[uuid.UUID] = Query(default=[]),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
) -> BookableStaffList:
    """Active staff. With `service_ids`, only people who do ALL of those services."""
    _approved_shop(conn, shop_id)
    wanted = list(set(service_ids))
    # Staff who do every wanted (active) service of this shop. With none wanted, everyone.
    matching = """
        from staff s
        where s.shop_id = %(shop)s and s.is_active
          and (
            select count(*) from staff_services ss
            join services sv on sv.id = ss.service_id
            where ss.staff_id = s.id and sv.shop_id = s.shop_id and sv.is_active
              and ss.service_id = any(%(wanted)s::uuid[])
          ) = %(n)s
    """
    params = {"shop": shop_id, "wanted": wanted, "n": len(wanted)}
    count = conn.execute(f"select count(*) as n {matching}", params).fetchone()
    assert count is not None
    rows = conn.execute(
        f"select s.id, s.full_name, s.role_title {matching} order by s.full_name, s.id "
        "limit %(limit)s offset %(offset)s",
        {**params, "limit": limit, "offset": offset},
    ).fetchall()

    links: dict[uuid.UUID, list[uuid.UUID]] = {row["id"]: [] for row in rows}
    for link in conn.execute(
        """
        select ss.staff_id, ss.service_id from staff_services ss
        join services sv on sv.id = ss.service_id
        where ss.staff_id = any(%s) and sv.is_active order by sv.name, sv.id
        """,
        (list(links),),
    ).fetchall():
        links[link["staff_id"]].append(link["service_id"])

    items = [BookableStaff(**row, service_ids=links[row["id"]]) for row in rows]
    return BookableStaffList(items=items, total=count["n"], limit=limit, offset=offset)


# --- FR-03.2 free times (shape: docs/slots.md) ----------------------------------


class SlotService(BaseModel):
    id: uuid.UUID
    name: str
    price_poisha: int
    duration_minutes: int


class SlotStaff(BaseModel):
    id: uuid.UUID
    full_name: str


class Slot(BaseModel):
    starts_at: str
    staff_ids: list[uuid.UUID]


class SlotDay(BaseModel):
    date: str
    slots: list[Slot]


class SlotOptions(BaseModel):
    shop_name: str
    services: list[SlotService]
    total_minutes: int
    total_poisha: int
    staff_name: str | None
    staff: list[SlotStaff]
    days: list[SlotDay]


@router.get("/{shop_id}/slots", response_model=SlotOptions)
def list_shop_slots(
    shop_id: uuid.UUID,
    service_ids: list[uuid.UUID] = Query(min_length=1, max_length=20),
    staff_id: uuid.UUID | None = None,
    days: int = Query(default=14, ge=1, le=31),
    conn: Connection = Depends(get_conn),
) -> SlotOptions:
    """Free start times for the next `days` Dhaka days, with who is free at each one."""
    shop = _approved_shop(conn, shop_id)
    wanted = list(dict.fromkeys(service_ids))
    services = conn.execute(
        "select id, name, price_poisha, duration_minutes from services "
        "where shop_id = %s and is_active and id = any(%s) order by name, id",
        (shop_id, wanted),
    ).fetchall()
    if len(services) != len(wanted):
        raise ApiError(400, "unknown_service", "One of the services is not offered by this shop")

    candidates = capable_staff(conn, shop_id, wanted, staff_id)
    if staff_id is not None and not candidates:
        raise ApiError(404, "staff_not_found", "This staff member cannot do these services")

    minutes = sum(s["duration_minutes"] for s in services)
    now = datetime.now(UTC)
    today = now.astimezone(DHAKA).date()
    day_list = [today + timedelta(days=i) for i in range(days)]

    # start time -> staff ids, per day
    by_day: dict = {day: {} for day in day_list}
    for staff in candidates:
        free = free_starts_by_day(
            conn, shop_id=shop_id, staff_id=staff["id"], days=day_list, duration_minutes=minutes, now=now
        )
        for day, starts in free.items():
            for start in starts:
                by_day[day].setdefault(start, []).append(staff["id"])

    def z(value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")

    return SlotOptions(
        shop_name=shop["name"],
        services=[SlotService(**s) for s in services],
        total_minutes=minutes,
        total_poisha=sum(s["price_poisha"] for s in services),
        staff_name=candidates[0]["full_name"] if staff_id is not None else None,
        staff=[SlotStaff(**c) for c in candidates],
        days=[
            SlotDay(
                date=day.isoformat(),
                slots=[Slot(starts_at=z(start), staff_ids=ids) for start, ids in sorted(by_day[day].items())],
            )
            for day in day_list
        ],
    )


@router.get("/{shop_id}/offers", response_model=OfferList)
def list_shop_offers(
    shop_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
) -> OfferList:
    """Offers that are switched on and have not ended yet (running now or coming up)."""
    _approved_shop(conn, shop_id)
    now = datetime.now(UTC)
    where = "where shop_id = %s and is_active and ends_at >= %s"
    count = conn.execute(f"select count(*) as n from offers {where}", (shop_id, now)).fetchone()
    assert count is not None
    rows = conn.execute(
        f"select * from offers {where} order by ends_at, id limit %s offset %s",
        (shop_id, now, limit, offset),
    ).fetchall()
    items: list[Offer] = _offer_responses(conn, rows) if rows else []
    return OfferList(items=items, total=count["n"], limit=limit, offset=offset)


class ReviewService(BaseModel):
    id: uuid.UUID
    name: str
    price_poisha: int
    duration_minutes: int


class AppliedOffer(BaseModel):
    id: uuid.UUID
    title: str
    discount_poisha: int


class ReviewOptions(BaseModel):
    shop_id: uuid.UUID
    shop_name: str
    shop_address: str
    requires_booking_approval: bool
    allowed_payment_modes: list[str]
    services: list[ReviewService]
    staff_name: str | None
    starts_at: str
    total_minutes: int
    subtotal_poisha: int
    offer: AppliedOffer | None
    total_poisha: int


@router.get("/{shop_id}/review", response_model=ReviewOptions)
def review_booking(
    shop_id: uuid.UUID,
    starts_at: datetime,
    service_ids: list[uuid.UUID] = Query(min_length=1, max_length=20),
    staff_id: uuid.UUID | None = None,
    conn: Connection = Depends(get_conn),
) -> ReviewOptions:
    """The booking in progress, priced by the server, for BOOK-03. Nothing is saved."""
    if starts_at.tzinfo is None:
        raise ApiError(400, "invalid_start", "starts_at needs a time zone, for example 2026-12-10T04:00:00Z")
    shop = conn.execute(
        "select id, name, address, requires_booking_approval, allowed_payment_modes "
        "from shops where id = %s and status = 'approved'",
        (shop_id,),
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")

    wanted = list(dict.fromkeys(service_ids))
    services = conn.execute(
        "select id, name, price_poisha, duration_minutes from services "
        "where shop_id = %s and is_active and id = any(%s) order by name, id",
        (shop_id, wanted),
    ).fetchall()
    if len(services) != len(wanted):
        raise ApiError(400, "unknown_service", "One of the services is not offered by this shop")

    staff_name = None
    if staff_id is not None:
        people = capable_staff(conn, shop_id, wanted, staff_id)
        if not people:
            raise ApiError(404, "staff_not_found", "This staff member cannot do these services")
        staff_name = people[0]["full_name"]

    now = datetime.now(UTC)
    offer = best_offer(active_offers(conn, shop_id, now), services, now)
    subtotal = sum(s["price_poisha"] for s in services)
    discount = offer["discount_poisha"] if offer else 0
    return ReviewOptions(
        shop_id=shop["id"],
        shop_name=shop["name"],
        shop_address=shop["address"],
        requires_booking_approval=shop["requires_booking_approval"],
        allowed_payment_modes=list(shop["allowed_payment_modes"]),
        services=[ReviewService(**s) for s in services],
        staff_name=staff_name,
        starts_at=starts_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
        total_minutes=sum(s["duration_minutes"] for s in services),
        subtotal_poisha=subtotal,
        offer=AppliedOffer(**offer) if offer else None,
        total_poisha=subtotal - discount,
    )

