"""C-08 Who is told what when a booking is made, paid, accepted, rejected or cancelled by the shop.

One place for the five moments that used to send nothing. The routers call one function each, as
the LAST step of the request (the email goes out at once, the database commit comes when the
request ends; see app/notifications.py).

  new booking   customer: booking_requested (waiting for the shop) or booking_confirmed
                shop owner and the staff member who got it: booking_assigned
  payment       customer: payment_received, then the new-booking notices above
  accept        customer: booking_confirmed
  reject        customer: booking_rejected (+ refund_issued when money went back)
  shop cancel   customer: booking_cancelled (+ refund_issued when money went back)

A deposit or full payment starts as a 15 minute hold. Nobody is told about a hold: the shop and
the customer hear about the booking when the payment lands (`notify_paid`).
"""

import uuid

from psycopg import Connection

from .notifications import notify


def _taka(poisha: int) -> str:
    """The amount as the notification texts show it, without the sign (10, or 10.5)."""
    return str(poisha // 100) if poisha % 100 == 0 else f"{poisha / 100:.2f}"


def _facts(conn: Connection, booking_id: uuid.UUID) -> dict:
    row = conn.execute(
        """
        select b.customer_id, b.status, s.owner_id, s.name as shop_name, st.user_id as staff_user_id,
               coalesce((select string_agg(sv.name, ', ' order by sv.name)
                         from booking_items bi join services sv on sv.id = bi.service_id
                         where bi.booking_id = b.id), '') as service_name,
               coalesce((select sum(p.refunded_poisha) from payments p where p.booking_id = b.id), 0)::int
                 as refunded_poisha
        from bookings b
        join shops s on s.id = b.shop_id
        left join staff st on st.id = b.staff_id
        where b.id = %s
        """,
        (booking_id,),
    ).fetchone()
    assert row is not None
    return row


def _params(facts: dict) -> dict:
    return {"shop_name": facts["shop_name"], "service_name": facts["service_name"]}


def notify_new_booking(conn: Connection, booking_id: uuid.UUID) -> None:
    """A booking exists and is no longer a payment hold: tell the customer, the owner and the staff member."""
    facts = _facts(conn, booking_id)
    params = _params(facts)
    kind = "booking_confirmed" if facts["status"] == "confirmed" else "booking_requested"
    notify(conn, facts["customer_id"], kind, params, booking_id=booking_id)
    notify(conn, facts["owner_id"], "booking_assigned", params, booking_id=booking_id)
    staff_user = facts["staff_user_id"]
    if staff_user is not None and staff_user != facts["owner_id"]:
        notify(conn, staff_user, "booking_assigned", params, booking_id=booking_id)


def notify_paid(conn: Connection, booking_id: uuid.UUID, amount_poisha: int) -> None:
    """The (sandbox) online payment went through."""
    facts = _facts(conn, booking_id)
    notify(
        conn, facts["customer_id"], "payment_received",
        {**_params(facts), "amount": _taka(amount_poisha)}, booking_id=booking_id,
    )
    notify_new_booking(conn, booking_id)


def notify_accepted(conn: Connection, booking_id: uuid.UUID) -> None:
    facts = _facts(conn, booking_id)
    notify(conn, facts["customer_id"], "booking_confirmed", _params(facts), booking_id=booking_id)


def _customer_lost_booking(conn: Connection, booking_id: uuid.UUID, kind: str) -> None:
    facts = _facts(conn, booking_id)
    params = _params(facts)
    notify(conn, facts["customer_id"], kind, params, booking_id=booking_id)
    if facts["refunded_poisha"] > 0:
        notify(
            conn, facts["customer_id"], "refund_issued",
            {**params, "amount": _taka(facts["refunded_poisha"])}, booking_id=booking_id,
        )


def notify_rejected(conn: Connection, booking_id: uuid.UUID) -> None:
    _customer_lost_booking(conn, booking_id, "booking_rejected")


def notify_shop_cancelled(conn: Connection, booking_id: uuid.UUID) -> None:
    _customer_lost_booking(conn, booking_id, "booking_cancelled")
