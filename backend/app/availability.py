"""Who is free when? Reads the hours tables and the bookings and hands the rules to
app/slots.py (FR-03.2), so listing slots and making a booking never disagree."""

import uuid
from datetime import date, datetime, time, timedelta

from psycopg import Connection

from .booking_rules import ACTIVE_STATUSES
from .slots import DHAKA, day_of_week, free_starts


def capable_staff(
    conn: Connection, shop_id: uuid.UUID, service_ids: list[uuid.UUID], staff_id: uuid.UUID | None = None
) -> list[dict]:
    """Active staff of the shop who do ALL of these services (one person when staff_id is set),
    ordered by name. Pass service ids that already belong to the shop."""
    return conn.execute(
        """
        select s.id, s.full_name from staff s
        where s.shop_id = %(shop)s and s.is_active
          and (select count(*) from staff_services ss
               where ss.staff_id = s.id and ss.service_id = any(%(wanted)s)) = %(n)s
          and (%(staff)s::uuid is null or s.id = %(staff)s)
        order by s.full_name, s.id
        """,
        {"shop": shop_id, "wanted": service_ids, "n": len(service_ids), "staff": staff_id},
    ).fetchall()


def free_starts_by_day(
    conn: Connection,
    *,
    shop_id: uuid.UUID,
    staff_id: uuid.UUID,
    days: list[date],
    duration_minutes: int,
    now: datetime,
    ignore_booking_id: uuid.UUID | None = None,
) -> dict[date, list[datetime]]:
    """Free start times (UTC) of one staff member on each Dhaka day. Five queries in all,
    however many days are asked for. `ignore_booking_id`: a booking that is being moved does
    not block its own new time (FR-04.3)."""
    shop_hours = {
        row["day_of_week"]: (row["opens_at"], row["closes_at"])
        for row in conn.execute(
            "select day_of_week, opens_at, closes_at from shop_working_hours "
            "where shop_id = %s and not is_closed",
            (shop_id,),
        ).fetchall()
    }
    staff_hours = {
        row["day_of_week"]: (row["opens_at"], row["closes_at"])
        for row in conn.execute(
            "select day_of_week, opens_at, closes_at from staff_hours "
            "where staff_id = %s and not is_closed",
            (staff_id,),
        ).fetchall()
    }
    breaks = conn.execute(
        "select day_of_week, starts_at, ends_at from staff_breaks where staff_id = %s", (staff_id,)
    ).fetchall()
    first = datetime.combine(min(days), time.min, tzinfo=DHAKA)
    last = datetime.combine(max(days), time.min, tzinfo=DHAKA) + timedelta(days=1)
    busy_all = [
        (row["starts_at"], row["ends_at"])
        for row in conn.execute(
            """
            select starts_at, ends_at from staff_time_off
            where staff_id = %(staff)s and ends_at > %(from)s and starts_at < %(to)s
            union all
            select starts_at, ends_at from bookings
            where staff_id = %(staff)s and status = any(%(active)s)
              and (%(ignore)s::uuid is null or id <> %(ignore)s)
              and not (status = 'pending' and hold_expires_at is not null and hold_expires_at < %(now)s)
              and ends_at > %(from)s and starts_at < %(to)s
            """,
            {"staff": staff_id, "from": first, "to": last, "active": list(ACTIVE_STATUSES), "now": now,
             "ignore": ignore_booking_id},
        ).fetchall()
    ]

    result: dict[date, list[datetime]] = {}
    for day in days:
        dow = day_of_week(day)
        day_start = datetime.combine(day, time.min, tzinfo=DHAKA)
        day_end = day_start + timedelta(days=1)
        result[day] = free_starts(
            day=day,
            duration_minutes=duration_minutes,
            shop_hours=shop_hours.get(dow),
            staff_hours=staff_hours.get(dow),
            breaks=[
                (row["starts_at"], row["ends_at"])
                for row in breaks
                if row["day_of_week"] is None or row["day_of_week"] == dow
            ],
            busy=[(a, b) for a, b in busy_all if b > day_start and a < day_end],
            now=now,
        )
    return result


def staff_can_start(
    conn: Connection,
    *,
    shop_id: uuid.UUID,
    staff_id: uuid.UUID,
    starts_at: datetime,
    duration_minutes: int,
    now: datetime,
    ignore_booking_id: uuid.UUID | None = None,
) -> bool:
    day = starts_at.astimezone(DHAKA).date()
    free = free_starts_by_day(
        conn, shop_id=shop_id, staff_id=staff_id, days=[day], duration_minutes=duration_minutes, now=now,
        ignore_booking_id=ignore_booking_id,
    )
    return starts_at in free[day]


def active_offers(conn: Connection, shop_id: uuid.UUID, now: datetime) -> list[dict]:
    """The shop's offers that are on and in date at `now`, with their service ids."""
    return conn.execute(
        """
        select o.id, o.title, o.offer_type, o.discount_percent, o.discount_poisha,
               o.starts_at, o.ends_at, o.is_active,
               array(select os.service_id from offer_services os where os.offer_id = o.id) as service_ids
        from offers o where o.shop_id = %s and o.is_active and o.starts_at <= %s and o.ends_at >= %s
        """,
        (shop_id, now, now),
    ).fetchall()

