"""FR-03.2 Slot maths. Pure functions, no database, so the rules are easy to test.

All times in a day are Dhaka local time (UTC+6, no daylight saving). Results are UTC.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone

DHAKA = timezone(timedelta(hours=6))
STEP_MINUTES = 30
LEAD_HOURS = 4  # a slot must start more than this long from now (same as the mock)

Interval = tuple[datetime, datetime]


def _at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=DHAKA)


def day_of_week(day: date) -> int:
    """0 = Sunday ... 6 = Saturday, the numbering used by the hours tables."""
    return (day.weekday() + 1) % 7


def free_starts(
    *,
    day: date,
    duration_minutes: int,
    shop_hours: tuple[time, time] | None,
    staff_hours: tuple[time, time] | None,
    breaks: list[tuple[time, time]],
    busy: list[Interval],
    now: datetime,
) -> list[datetime]:
    """Free start times (UTC) on one Dhaka day for one staff member.

    shop_hours and staff_hours are (opens, closes), or None when closed or not set.
    breaks are local times on this day; busy are absolute intervals (time off, bookings).
    """
    if shop_hours is None or staff_hours is None:
        return []
    open_at = _at(day, max(shop_hours[0], staff_hours[0]))
    close_at = _at(day, min(shop_hours[1], staff_hours[1]))
    length = timedelta(minutes=duration_minutes)
    blocked = [(_at(day, begin), _at(day, end)) for begin, end in breaks] + busy
    earliest = now + timedelta(hours=LEAD_HOURS)

    starts: list[datetime] = []
    start = open_at
    while start + length <= close_at:
        end = start + length
        if start > earliest and not any(start < b_end and b_start < end for b_start, b_end in blocked):
            starts.append(start.astimezone(UTC))
        start += timedelta(minutes=STEP_MINUTES)
    return starts
