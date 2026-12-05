"""FR-03.3 Create a booking. See docs/bookings.md.

  POST /api/v1/bookings            customer   price it, check the slot, insert (201 BookingReceipt)
  GET  /api/v1/bookings/{id}       customer   one of their own bookings (the receipt page)
  POST /api/v1/bookings/{id}/pay   customer   SANDBOX payment: always succeeds (see below)

Response shape = frontend/src/api/checkout.ts (`BookingReceipt`).

The pay endpoint stands in for the real gateway (FR-07.1, SSLCommerz) so a deposit or full
payment can be tried end to end in the demo. It takes no money and writes a payments row with
a `SIM-` reference. The real gateway callback replaces it later without changing the receipt.
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.errors import ExclusionViolation
from pydantic import BaseModel, Field

from ..auth import CurrentUser, require_role
from ..availability import active_offers, capable_staff, staff_can_start
from ..booking_create import amount_due_now, best_offer, initial_state, payment_method_for, price
from ..booking_notices import notify_new_booking, notify_paid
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

    candidates = capable_staff(conn, shop["id"], wanted, body.staff_id)
    if body.staff_id is not None and not candidates:
        raise ApiError(404, "staff_not_found", "This staff member cannot do these services")

    offers = active_offers(conn, shop["id"], now)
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
        # One booking at a time per staff member. Without this, two inserts at the same moment can
        # each wait for the other inside the exclusion check, and PostgreSQL raises DeadlockDetected
        # instead of ExclusionViolation. Everyone locks in the same order, so locks cannot cycle.
        conn.execute("select pg_advisory_xact_lock(hashtextextended(%s, 0))", (str(staff["id"]),))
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
                        payment_mode, hold_expires_at)
                    values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    returning id, created_at
                    """,
                    (shop["id"], user.id, staff["id"], offer["id"] if offer else None, starts_at,
                     ends_at, status, subtotal, discount, total, method, body.payment_mode,
                     hold_expires_at),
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

    if hold_expires_at is None:  # a payment hold is announced when it is paid
        notify_new_booking(conn, booking["id"])
    receipt = _receipt(conn, booking["id"], user.id)
    assert receipt is not None
    return receipt


def _receipt(conn: Connection, booking_id: uuid.UUID, customer_id: uuid.UUID) -> BookingReceipt | None:
    """The booking as the receipt page shows it. None when it is not this customer's booking."""
    row = conn.execute(
        """
        select b.id, b.shop_id, b.starts_at, b.status, b.subtotal_poisha, b.discount_poisha,
               b.total_poisha, b.paid_poisha, b.payment_method, b.payment_mode, b.payment_status,
               b.hold_expires_at, b.created_at,
               s.name as shop_name, s.address as shop_address, s.deposit_percent,
               st.full_name as staff_name, p.full_name as customer_name, p.phone as customer_phone,
               o.title as offer_title
        from bookings b
        join shops s on s.id = b.shop_id
        join staff st on st.id = b.staff_id
        join profiles p on p.id = b.customer_id
        left join offers o on o.id = b.offer_id
        where b.id = %s and b.customer_id = %s
        """,
        (booking_id, customer_id),
    ).fetchone()
    if row is None:
        return None
    items = conn.execute(
        """
        select sv.id, sv.name, bi.price_poisha, bi.duration_minutes
        from booking_items bi join services sv on sv.id = bi.service_id
        where bi.booking_id = %s order by sv.name, sv.id
        """,
        (booking_id,),
    ).fetchall()
    now_due = amount_due_now(row["payment_mode"], row["total_poisha"], row["deposit_percent"])
    paid = row["payment_status"] == "paid"
    return BookingReceipt(
        booking_id=row["id"],
        shop_id=row["shop_id"],
        shop_name=row["shop_name"],
        shop_address=row["shop_address"],
        customer_name=row["customer_name"],
        customer_phone=row["customer_phone"] or "",
        services=[ReceiptService(id=i["id"], name=i["name"], price_poisha=i["price_poisha"]) for i in items],
        staff_name=row["staff_name"],
        starts_at=_z(row["starts_at"]),
        total_minutes=sum(i["duration_minutes"] for i in items),
        subtotal_poisha=row["subtotal_poisha"],
        discount_poisha=row["discount_poisha"],
        offer_title=row["offer_title"],
        total_poisha=row["total_poisha"],
        paid_poisha=row["paid_poisha"],
        due_at_shop_poisha=row["total_poisha"] - (row["paid_poisha"] if paid else now_due),
        amount_due_now_poisha=now_due,
        payment_mode=row["payment_mode"],
        payment_method=row["payment_method"],
        payment_status=row["payment_status"],
        status=row["status"],
        hold_expires_at=_z(row["hold_expires_at"]),
        created_at=_z(row["created_at"]),
    )


@router.get("/bookings/{booking_id}", response_model=BookingReceipt)
def get_booking(
    booking_id: uuid.UUID,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> BookingReceipt:
    receipt = _receipt(conn, booking_id, user.id)
    if receipt is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    return receipt


@router.post("/bookings/{booking_id}/pay", response_model=BookingReceipt)
def pay_booking(
    booking_id: uuid.UUID,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> BookingReceipt:
    """Sandbox payment for a deposit or full booking that is still on hold."""
    now = datetime.now(UTC)
    row = conn.execute(
        """
        select b.id, b.status, b.payment_mode, b.payment_method, b.payment_status,
               b.total_poisha, b.hold_expires_at, s.deposit_percent, s.requires_booking_approval
        from bookings b join shops s on s.id = b.shop_id
        where b.id = %s and b.customer_id = %s for update of b
        """,
        (booking_id, user.id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    if row["payment_mode"] == "pay_at_shop" or row["payment_status"] != "pending" or row["status"] != "pending":
        raise ApiError(409, "invalid_status", "This booking has nothing to pay online")
    if row["hold_expires_at"] is None or row["hold_expires_at"] < now:
        raise ApiError(409, "hold_expired", "The time was released. Please book again")

    amount = amount_due_now(row["payment_mode"], row["total_poisha"], row["deposit_percent"])
    status = "pending" if row["requires_booking_approval"] else "confirmed"
    conn.execute(
        "update bookings set paid_poisha = %s, payment_status = 'paid', status = %s, "
        "hold_expires_at = null where id = %s",
        (amount, status, booking_id),
    )
    conn.execute(
        "insert into payments (booking_id, method, status, amount_poisha, transaction_ref, paid_at) "
        "values (%s, %s, 'paid', %s, %s, %s)",
        (booking_id, row["payment_method"], amount, f"SIM-{secrets.token_hex(6).upper()}", now),
    )
    notify_paid(conn, booking_id, amount)
    receipt = _receipt(conn, booking_id, user.id)
    assert receipt is not None
    return receipt
