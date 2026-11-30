from datetime import UTC, date, datetime, time, timedelta

from app.slots import DHAKA, day_of_week, free_starts

DAY = date(2026, 12, 10)  # a Thursday
NOW = datetime(2026, 12, 1, 6, 0, tzinfo=UTC)  # far before DAY
OPEN_ALL = (time(9, 0), time(18, 0))


def local(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), tzinfo=DHAKA)


def starts(**overrides):
    args = dict(
        day=DAY, duration_minutes=30, shop_hours=OPEN_ALL, staff_hours=OPEN_ALL,
        breaks=[], busy=[], now=NOW,
    )
    return free_starts(**{**args, **overrides})


def hours_minutes(result):
    return [(s.astimezone(DHAKA).hour, s.astimezone(DHAKA).minute) for s in result]


def test_every_30_minutes_and_the_last_start_fits_the_service():
    result = hours_minutes(starts(duration_minutes=60))
    assert result[0] == (9, 0)
    assert result[-1] == (17, 0)
    assert len(result) == 17


def test_results_are_utc():
    assert starts()[0] == datetime(2026, 12, 10, 3, 0, tzinfo=UTC)


def test_smaller_window_of_shop_and_staff_wins():
    result = hours_minutes(starts(staff_hours=(time(11, 0), time(13, 0))))
    assert result == [(11, 0), (11, 30), (12, 0), (12, 30)]
    result = hours_minutes(starts(shop_hours=(time(10, 0), time(11, 0)), staff_hours=OPEN_ALL))
    assert result == [(10, 0), (10, 30)]


def test_closed_or_not_set_gives_nothing():
    assert starts(shop_hours=None) == []
    assert starts(staff_hours=None) == []


def test_service_longer_than_the_window_gives_nothing():
    assert starts(duration_minutes=600) == []


def test_break_blocks_overlapping_starts_only():
    result = hours_minutes(starts(duration_minutes=60, breaks=[(time(12, 0), time(13, 0))]))
    assert (11, 0) in result  # ends exactly when the break starts
    assert (11, 30) not in result
    assert (12, 0) not in result
    assert (12, 30) not in result
    assert (13, 0) in result  # starts exactly when the break ends


def test_busy_interval_blocks_like_a_break():
    busy = [(local(10, 0), local(10, 30))]
    result = hours_minutes(starts(busy=busy))
    assert (10, 0) not in result
    assert (9, 30) in result and (10, 30) in result


def test_time_off_over_the_whole_day_leaves_nothing():
    assert starts(busy=[(local(0), local(0) + timedelta(days=1))]) == []


def test_start_must_be_more_than_four_hours_away():
    now = datetime.combine(DAY, time(8, 0), tzinfo=DHAKA)  # 08:00 Dhaka, so 12:00 is the limit
    result = hours_minutes(starts(now=now))
    assert result[0] == (12, 30)


def test_day_of_week_is_sunday_zero():
    assert day_of_week(date(2026, 12, 6)) == 0  # Sunday
    assert day_of_week(DAY) == 4  # Thursday
    assert day_of_week(date(2026, 12, 12)) == 6  # Saturday
