"""Booking rules that do not need the database (FR-04.1).

Kept in one place, so the list endpoints show exactly what the action endpoints
(FR-04.2 accept or reject, FR-04.3 reschedule or cancel, FR-04.4 update status) will
allow later. The rules are the same ones the frontend mock used (api/ownerBookings.ts and
api/bookings.ts), so wiring the pages changes nothing for the person using them.
"""

from datetime import UTC, datetime, timedelta, timezone

# Bangladesh has no daylight saving. A fixed offset avoids the need for the tz database,
# which a Windows PC does not have unless the tzdata package is installed.
DHAKA = timezone(timedelta(hours=6))

# Bookings that block the staff member's time (the same list as the double-booking rule).
ACTIVE_STATUSES = ("pending", "confirmed", "arrived", "in_service")

# What a staff member may do (FR-04.4). Accepting, rejecting and cancelling stay with the owner.
STAFF_ACTIONS = ("arrive", "start", "complete", "no_show")


def dhaka_day_bounds(moment: datetime) -> tuple[datetime, datetime]:
    """Start (included) and end (excluded) of the Dhaka calendar day of `moment`, in UTC."""
    local = moment.astimezone(DHAKA)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def owner_actions(
    status: str, hold_expires_at: datetime | None, starts_at: datetime, now: datetime
) -> list[str]:
    """What the shop may do to this booking right now (FR-04.2, FR-04.4, FR-05.4).

    accept, reject  a booking that waits for the owner's answer
    arrive          the customer is at the shop (from the start of the booking's day)
    start, complete the service begins and ends
    no_show         a confirmed customer who did not come (only after the start time)
    cancel          the shop cancels a confirmed booking
    """
    if status == "pending":
        # A booking that waits for its online payment is not the owner's to answer yet.
        return [] if hold_expires_at is not None else ["accept", "reject"]
    if status == "confirmed":
        actions: list[str] = []
        _, end_of_today = dhaka_day_bounds(now)
        if starts_at < end_of_today:
            actions.append("arrive")
        if now >= starts_at:
            actions.append("no_show")
        actions.append("cancel")
        return actions
    if status == "arrived":
        return ["start"]
    if status == "in_service":
        return ["complete"]
    return []


def staff_actions(actions: list[str]) -> list[str]:
    """The owner's actions without the ones that are not the staff's."""
    return [action for action in actions if action in STAFF_ACTIONS]


def customer_flags(
    *,
    status: str,
    starts_at: datetime,
    hold_expires_at: datetime | None,
    confirmation_requested_at: datetime | None,
    customer_confirmed_at: datetime | None,
    paid_poisha: int,
    window_hours: int,
    now: datetime,
) -> dict:
    """What the customer may still do (FR-04.3, FR-05.2).

    Changes are free until `window_hours` before the start (the shop's
    cancellation_window_hours). Only pending and confirmed bookings can change.
    """
    deadline = starts_at - timedelta(hours=window_hours)
    can_change = status in ("pending", "confirmed") and now < deadline
    return {
        "can_reschedule": can_change and hold_expires_at is None,
        "can_cancel": can_change,
        "can_confirm": (
            status == "confirmed"
            and confirmation_requested_at is not None
            and customer_confirmed_at is None
        ),
        # Money the customer gets back if they cancel now.
        "refund_on_cancel_poisha": paid_poisha if can_change else 0,
        "change_deadline": deadline if can_change else None,
    }




# FR-05.1: the shop may ask "are you coming?" this long before the start.
CONFIRMATION_WINDOW_HOURS = 24


def can_request_confirmation(
    *,
    status: str,
    starts_at: datetime,
    confirmation_requested_at: datetime | None,
    customer_confirmed_at: datetime | None,
    now: datetime,
) -> bool:
    """The shop may ask a confirmed customer once, in the last 24 hours before the start."""
    return (
        status == "confirmed"
        and confirmation_requested_at is None
        and customer_confirmed_at is None
        and now < starts_at <= now + timedelta(hours=CONFIRMATION_WINDOW_HOURS)
    )


# FR-05.3: a booking the customer was asked about and never confirmed is released this long
# before it starts, so the shop can give the time to someone else.
RELEASE_BEFORE_START = timedelta(minutes=30)


def can_release(
    *,
    status: str,
    starts_at: datetime,
    confirmation_requested_at: datetime | None,
    customer_confirmed_at: datetime | None,
    now: datetime,
) -> bool:
    """True for a confirmed booking the customer was asked about, did not answer, and that starts
    within the next 30 minutes. After the start time the booking is a no-show, not a release."""
    return (
        status == "confirmed"
        and confirmation_requested_at is not None
        and customer_confirmed_at is None
        and now < starts_at <= now + RELEASE_BEFORE_START
    )


# FR-05.4: a confirmed customer who has still not arrived this long after the start is a no-show.
# Before that only the shop or the staff member may press "no-show" (FR-04.4).
NO_SHOW_AFTER = timedelta(minutes=30)


def is_no_show(*, status: str, starts_at: datetime, now: datetime) -> bool:
    """True for a booking that is still `confirmed` (nobody pressed arrive) 30 minutes after its start."""
    return status == "confirmed" and now >= starts_at + NO_SHOW_AFTER
