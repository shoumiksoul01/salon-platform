"""Jobs that run on a schedule, not because a person pressed a button (FR-05.3, FR-05.4).

Each job takes a connection and the current time, so a test can call it at any moment, and it is safe
to run twice: every change is one guarded `update ... where status = ...`, so a booking that moved on
in between (the customer confirmed, the shop cancelled) is left alone.

`release_unconfirmed` (FR-05.3): the shop asked "are you coming?" and the customer never said yes.
Within 30 minutes of the start (`RELEASE_BEFORE_START` in booking_rules.py) the booking is cancelled
by `system`, everything paid is given back, and the customer and the shop are told. The time is free
again for the next customer, because only active bookings block a staff member.

`mark_no_shows` (FR-05.4): a confirmed booking nobody marked as arrived becomes `no_show` 30 minutes
after its start (`NO_SHOW_AFTER`). What the customer paid stays with the shop, there is no refund,
and the staff member's time is free again. The shop or staff member can still press "no-show"
earlier by hand (FR-04.4); this only catches the ones they forgot.
"""

from datetime import datetime

from psycopg import Connection

from .booking_rules import NO_SHOW_AFTER, RELEASE_BEFORE_START
from .notifications import notify
from .routers.booking_actions import refund_everything
from .routers.booking_changes import _taka
from .routers.bookings import _service_names

RELEASE_REASON = "Released: the customer did not confirm"


def release_unconfirmed(conn: Connection, now: datetime) -> int:
    """Cancels every booking that can be released now. Returns how many were released."""
    rows = conn.execute(
        "select b.id, b.customer_id, s.owner_id, s.name as shop_name "
        "from bookings b join shops s on s.id = b.shop_id "
        "where b.status = 'confirmed' and b.confirmation_requested_at is not null "
        "and b.customer_confirmed_at is null and b.starts_at > %s::timestamptz "
        "and b.starts_at <= %s::timestamptz + %s "
        "order by b.starts_at, b.id for update of b skip locked",
        (now, now, RELEASE_BEFORE_START),
    ).fetchall()

    released = []
    for row in rows:
        changed = conn.execute(
            "update bookings set status = 'cancelled', cancelled_by = 'system', cancel_reason = %s, "
            "hold_expires_at = null where id = %s and status = 'confirmed' "
            "and customer_confirmed_at is null returning id",
            (RELEASE_REASON, row["id"]),
        ).fetchone()
        if changed is None:
            continue
        refund_everything(conn, row["id"], RELEASE_REASON, None, now)
        refunded = conn.execute(
            "select coalesce(sum(refunded_poisha), 0)::int as total from payments where booking_id = %s",
            (row["id"],),
        ).fetchone()["total"]
        released.append((row, refunded))

    # Tell people last: the emails go out at once, the commit comes when the job ends.
    for row, refunded in released:
        names = _service_names(conn, [row["id"]])[row["id"]]
        params = {"shop_name": row["shop_name"], "service_name": ", ".join(names)}
        notify(conn, row["customer_id"], "slot_released", params, booking_id=row["id"])
        notify(conn, row["owner_id"], "booking_cancelled", params, booking_id=row["id"])
        if refunded > 0:
            notify(
                conn, row["customer_id"], "refund_issued",
                {**params, "amount": _taka(refunded)}, booking_id=row["id"],
            )
    return len(released)


def mark_no_shows(conn: Connection, now: datetime) -> int:
    """Marks every confirmed booking that started more than 30 minutes ago as a no-show.
    Returns how many were marked."""
    rows = conn.execute(
        "update bookings set status = 'no_show' where status = 'confirmed' "
        "and starts_at + %s <= %s::timestamptz returning id",
        (NO_SHOW_AFTER, now),
    ).fetchall()
    return len(rows)
