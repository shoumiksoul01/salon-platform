"""FR-03.3 Create a booking. See docs/bookings.md.

  POST /api/v1/bookings   customer   price it, check the slot, insert (201 BookingReceipt)

Response shape = frontend/src/api/checkout.ts (`BookingReceipt`). Payment itself is FR-07.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.errors import ExclusionViolation
from pydantic import BaseModel, Field

from ..auth import CurrentUser, require_role
from ..availability import staff_can_start
from ..booking_create import amount_due_now, best_offer, initial_state, payment_method_for, price
from ..db import get_conn
from ..errors import ApiError

router = APIRouter(tags=["create booking (FR-03.3)"])
CustomerOnly = Depends(require_role("customer"))

PaymentMode = Literal["deposit", "full", "pay_at_shop"]
PaymentMethod = Literal["bkash", "nagad", "card", "pay_at_shop"]


class CreateBooking(BaseModel):
    shop_id: uuid.UUID
    service_ids: list[uuid.UUID] = Field(min_length=1, max_length=20)
    staff_id: uuid.UUID | None = None  # null = anyone free
    starts_at: datetime
    payment_mode: PaymentMode = "pay_at_shop"
    payment_method: PaymentMethod = "pay_at_shop"


class ReceiptService(BaseModel):
    id: uuid.UUID
    name: str
    price_poisha: int


class BookingReceipt(BaseModel):
    booking_id: uuid.UUID
    shop_id: uuid.UUID
    shop_name: str
    shop_address: str
    customer_name: str
    customer_phone: str
    services: list[ReceiptService]
    staff_name: str | None
    starts_at: str
    total_minutes: int
    subtotal_poisha: int
    discount_poisha: int
    offer_title: str | None
    total_poisha: int
    paid_poisha: int
    due_at_shop_poisha: int
    amount_due_now_poisha: int
    payment_mode: PaymentMode
    payment_method: PaymentMethod
    payment_status: Literal["pending", "paid", "failed", "refunded"]
    status: str
    hold_expires_at: str | None
    created_at: str


def _z(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat().replace("+00:00", "Z")


@router.post("/bookings", response_model=BookingReceipt, status_code=201)
def create_booking(
    body: CreateBooking,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> BookingReceipt:
    now = datetime.now(UTC)
    if body.starts_at.tzinfo is None:
        raise ApiError(400, "invalid_start", "starts_at needs a time zone, for example 2026-12-10T04:00:00Z")
    starts_at = body.starts_at.astimezone(UTC)

    shop = conn.execute(
        "select id, name, address, requires_booking_approval, allowed_payment_modes, deposit_percent "
        "from shops where id = %s and status = 'approved'",
        (body.shop_id,),
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")

    wanted = list(dict.fromkeys(body.service_ids))
    services = conn.execute(
        "select id, name, price_poisha, duration_minutes from services "
        "where shop_id = %s and is_active and id = any(%s) order by name, id",
        (shop["id"], wanted),
    ).fetchall()
    if len(services) != len(wanted):
        raise ApiError(400, "unknown_service", "One of the services is not offered by this shop")

    if body.payment_mode not in shop["allowed_payment_modes"]:
        raise ApiError(400, "payment_mode_not_allowed", "This shop does not take this kind of payment")
    method = payment_method_for(body.payment_mode, body.payment_method)
    if method is None:
        raise ApiError(400, "invalid_payment_method", "Choose bKash, Nagad or card for an online payment")

    candidates = conn.execute(
        """
        select s.id, s.full_name from staff s
        where s.shop_id = %(shop)s and s.is_active
          and (select count(*) from staff_services ss
               where ss.staff_id = s.id and ss.service_id = any(%(wanted)s)) = %(n)s
          and (%(staff)s::uuid is null or s.id = %(staff)s)
        order by s.full_name, s.id
        """,
        {"shop": shop["id"], "wanted": wanted, "n": len(wanted), "staff": body.staff_id},
    ).fetchall()
    if body.staff_id is not None and not candidates:
        raise ApiError(404, "staff_not_found", "This staff member cannot do these services")

    offers = conn.execute(
        """
        select o.id, o.title, o.offer_type, o.discount_percent, o.discount_poisha,
               o.starts_at, o.ends_at, o.is_active,
               array(select os.service_id from offer_services os where os.offer_id = o.id) as service_ids
        from offers o where o.shop_id = %s and o.is_active and o.starts_at <= %s and o.ends_at >= %s
        """,
        (shop["id"], now, now),
    ).fetchall()
    offer = best_offer(offers, services, now)
    subtotal, discount, total = price(services, offer)
    status, hold_expires_at = initial_state(body.payment_mode, shop["requires_booking_approval"], now)
    minutes = sum(s["duration_minutes"] for s in services)
    ends_at = starts_at + timedelta(minutes=minutes)

    booking = None
    chosen = None
    for staff in candidates:
        if not staff_can_start(
            conn, shop_id=shop["id"], staff_id=staff["id"], starts_at=starts_at,
            duration_minutes=minutes, now=now,
        ):
            continue
        try:
            # A savepoint: if the database refuses this person's time, try the next one.
            with conn.transaction():
                # Expired payment holds no longer block (schema decision 2(c)).
                conn.execute(
                    "update bookings set status = 'cancelled' where staff_id = %s "
                    "and status = 'pending' and hold_expires_at < %s",
                    (staff["id"], now),
                )
                booking = conn.execute(
                    """
                    insert into bookings (shop_id, customer_id, staff_id, offer_id, starts_at, ends_at,
                        status, subtotal_poisha, discount_poisha, total_poisha, payment_method,
                        hold_expires_at)
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    returning id, created_at
                    """,
                    (shop["id"], user.id, staff["id"], offer["id"] if offer else None, starts_at,
                     ends_at, status, subtotal, discount, total, method, hold_expires_at),
                ).fetchone()
            chosen = staff
            break
        except ExclusionViolation:
            continue
    if booking is None or chosen is None:
        raise ApiError(409, "slot_taken", "This slot is no longer available")

    with conn.cursor() as cur:
        cur.executemany(
            "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) "
            "values (%s, %s, %s, %s)",
            [(booking["id"], s["id"], s["price_poisha"], s["duration_minutes"]) for s in services],
        )

    phone = conn.execute("select phone from profiles where id = %s", (user.id,)).fetchone()
    now_due = amount_due_now(body.payment_mode, total, shop["deposit_percent"])
    return BookingReceipt(
        booking_id=booking["id"],
        shop_id=shop["id"],
        shop_name=shop["name"],
        shop_address=shop["address"],
        customer_name=user.full_name,
        customer_phone=(phone["phone"] if phone else None) or "",
        services=[ReceiptService(id=s["id"], name=s["name"], price_poisha=s["price_poisha"]) for s in services],
        staff_name=chosen["full_name"],
        starts_at=_z(starts_at),
        total_minutes=minutes,
        subtotal_poisha=subtotal,
        discount_poisha=discount,
        offer_title=offer["title"] if offer else None,
        total_poisha=total,
        paid_poisha=0,
        due_at_shop_poisha=total - now_due,
        amount_due_now_poisha=now_due,
        payment_mode=body.payment_mode,
        payment_method=method,
        payment_status="pending",
        status=status,
        hold_expires_at=_z(hold_expires_at),
        created_at=_z(booking["created_at"]),
    )
