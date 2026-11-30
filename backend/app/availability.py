"""Is this staff member free at this start time? Reads the hours tables and the bookings and
hands the rules to app/slots.py (FR-03.2), so booking and slot listing never disagree."""

import uuid
from datetime import datetime, time, timedelta

from psycopg import Connection

from .booking_rules import ACTIVE_STATUSES
from .slots import DHAKA, day_of_week, free_starts


def staff_can_start(
    conn: Connection,
    *,
    shop_id: uuid.UUID,
    staff_id: uuid.UUID,
    starts_at: datetime,
    duration_minutes: int,
    now: datetime,
) -> bool:
    day = starts_at.astimezone(DHAKA).date()
    dow = day_of_week(day)

    shop = conn.execute(
        "select opens_at, closes_at from shop_working_hours "
        "where shop_id = %s and day_of_week = %s and not is_closed",
        (shop_id, dow),
    ).fetchone()
    staff = conn.execute(
        "select opens_at, closes_at from staff_hours "
        "where staff_id = %s and day_of_week = %s and not is_closed",
        (staff_id, dow),
    ).fetchone()
    if shop is None or staff is None:
        return False

    breaks = [
        (row["starts_at"], row["ends_at"])
        for row in conn.execute(
            "select starts_at, ends_at from staff_breaks "
            "where staff_id = %s and (day_of_week is null or day_of_week = %s)",
            (staff_id, dow),
        ).fetchall()
    ]
    day_start = datetime.combine(day, time.min, tzinfo=DHAKA)
    day_end = day_start + timedelta(days=1)
    busy = [
        (row["starts_at"], row["ends_at"])
        for row in conn.execute(
            """
            select starts_at, ends_at from staff_time_off
            where staff_id = %(staff)s and ends_at > %(from)s and starts_at < %(to)s
            union all
            select starts_at, ends_at from bookings
            where staff_id = %(staff)s and status = any(%(active)s)
              and not (status = 'pending' and hold_expires_at is not null and hold_expires_at < %(now)s)
              and ends_at > %(from)s and starts_at < %(to)s
            """,
            {"staff": staff_id, "from": day_start, "to": day_end, "active": list(ACTIVE_STATUSES), "now": now},
        ).fetchall()
    ]

    free = free_starts(
        day=day,
        duration_minutes=duration_minutes,
        shop_hours=(shop["opens_at"], shop["closes_at"]),
        staff_hours=(staff["opens_at"], staff["closes_at"]),
        breaks=breaks,
        busy=busy,
        now=now,
    )
    return starts_at in free
