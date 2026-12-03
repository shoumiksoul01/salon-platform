"""FR-06.1 The live queue (shop side), FR-06.2 how long each person waits and FR-06.4 telling people
their turn is close or their wait changed.

Response shape = frontend/src/api/ownerQueue.ts (`OwnerQueue`) and api/staffQueue.ts (`StaffQueue`).

Owner:
  GET  /api/v1/shops/me/queue
  POST /api/v1/shops/me/queue/walk-ins                  { customer_name, service_ids, staff_id | null }
  POST /api/v1/shops/me/queue/check-in                  { booking_id }
  POST /api/v1/shops/me/queue/{entry_id}/{start|finish|remove}
Staff (their own people and the people nobody was chosen for):
  GET  /api/v1/staff/me/queue
  POST /api/v1/staff/me/queue/{entry_id}/{start|finish}

Every call answers with the queue as it is after the change (the page shows it without asking
again). `entries` holds the people being served first, then the people waiting in the order they
joined. `position` (1 = next) and `estimated_wait_minutes` are worked out here (queue_rules.py)
and are not stored. `expected` lists today's confirmed bookings that can be checked in.

Check in = the booking becomes `arrived` and the customer joins the queue (online and walk-in
customers share one queue). Starting and finishing a booked customer moves the booking too
(`in_service`, then `completed`, collecting what is still unpaid, like FR-04.4). Removing someone
from the queue does not change their booking.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel, field_validator

from ..auth import CurrentUser, require_role
from ..booking_rules import dhaka_day_bounds, owner_actions
from ..db import get_conn
from ..errors import ApiError
from ..notifications import notify
from ..queue_rules import DEFAULT_SERVICE_MINUTES, TURN_NEAR_POSITION, Serving, Waiting, estimate_waits
WAIT_CHANGE_MINUTES = 10  # a waiting customer is told again when their wait moves by this much or more
from .booking_actions import _collect_the_rest, _progress
from .bookings import _SHOP_SELECT, OwnerBooking, _owner_bookings, _z
from .shop import _load_shop_row

router = APIRouter(tags=["live queue (FR-06.1, FR-06.2)"])
OwnerOnly = Depends(require_role("owner"))
StaffOnly = Depends(require_role("staff"))

QueueStatus = Literal["waiting", "in_service", "completed", "cancelled"]
OwnerQueueAction = Literal["start", "finish", "remove"]
StaffQueueAction = Literal["start", "finish"]
NAME_MAX = 80


class QueueEntry(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    booking_id: uuid.UUID | None
    customer_id: uuid.UUID | None
    customer_name: str
    service_ids: list[uuid.UUID]
    staff_id: uuid.UUID | None
    status: QueueStatus
    is_walk_in: bool
    position: int | None  # 1 = next, None when not waiting
    estimated_wait_minutes: int | None
    joined_at: str


class StaffQueueEntry(QueueEntry):
    service_names: list[str]


class OwnerQueue(BaseModel):
    entries: list[QueueEntry]
    finished_today: int
    new_customer_wait_minutes: int  # 0 = a staff member is free now
    expected: list[OwnerBooking]
    updated_at: str


class StaffQueue(BaseModel):
    staff_id: uuid.UUID
    staff_name: str
    entries: list[StaffQueueEntry]
    updated_at: str


class WalkIn(BaseModel):
    customer_name: str
    service_ids: list[uuid.UUID]
    staff_id: uuid.UUID | None = None

    @field_validator("customer_name")
    @classmethod
    def name_needed(cls, value: str) -> str:
        value = value.strip()
        if not value or len(value) > NAME_MAX:
            raise ValueError(f"customer_name must be 1 to {NAME_MAX} characters")
        return value

    @field_validator("service_ids")
    @classmethod
    def services_needed(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if not value or len(set(value)) != len(value):
            raise ValueError("service_ids needs at least one service, each once")
        return value


class CheckIn(BaseModel):
    booking_id: uuid.UUID


# ---- reading the queue ----------------------------------------------------------------


def _live_rows(conn: Connection, shop_id: uuid.UUID) -> list[dict]:
    """The people being served and waiting, with their services and total minutes."""
    return conn.execute(
        """
        select q.id, q.shop_id, q.booking_id, q.customer_id, q.customer_name, q.staff_id, q.status,
               q.is_walk_in, q.joined_at, q.started_at,
               coalesce(array_agg(qs.service_id order by s.name, s.id) filter (where qs.service_id is not null),
                        '{}') as service_ids,
               coalesce(array_agg(s.name order by s.name, s.id) filter (where s.id is not null),
                        '{}') as service_names,
               coalesce(sum(s.duration_minutes), 0)::int as minutes
        from queue_entries q
        left join queue_entry_services qs on qs.queue_entry_id = q.id
        left join services s on s.id = qs.service_id
        where q.shop_id = %s and q.status in ('waiting', 'in_service')
        group by q.id
        order by q.joined_at, q.id
        """,
        (shop_id,),
    ).fetchall()


def _estimates(conn: Connection, shop_id: uuid.UUID, rows: list[dict], now: datetime):
    staff = conn.execute(
        "select id from staff where shop_id = %s and is_active order by full_name, id", (shop_id,)
    ).fetchall()
    staff_ids = [row["id"] for row in staff]
    able: dict[uuid.UUID, set[uuid.UUID]] = {}
    for row in conn.execute(
        "select ss.staff_id, ss.service_id from staff_services ss join staff st on st.id = ss.staff_id "
        "where st.shop_id = %s and st.is_active",
        (shop_id,),
    ).fetchall():
        able.setdefault(row["staff_id"], set()).add(row["service_id"])

    serving = []
    for row in rows:
        if row["status"] == "in_service":
            spent = (now - row["started_at"]).total_seconds() / 60 if row["started_at"] else 0
            minutes = row["minutes"] or DEFAULT_SERVICE_MINUTES
            serving.append(Serving(row["staff_id"], minutes - spent))
    waiting = []
    for row in rows:
        if row["status"] == "waiting":
            needed = set(row["service_ids"])
            waiting.append(
                Waiting(
                    id=row["id"],
                    duration_minutes=row["minutes"] or DEFAULT_SERVICE_MINUTES,
                    staff_id=row["staff_id"],
                    able_staff={sid for sid in staff_ids if needed <= able.get(sid, set())},
                )
            )
    return estimate_waits(staff_ids, serving, waiting)


def _entries(rows: list[dict], waits: dict[uuid.UUID, int], *, with_names: bool = False) -> list:
    waiting_ids = [row["id"] for row in rows if row["status"] == "waiting"]
    position = {entry_id: index + 1 for index, entry_id in enumerate(waiting_ids)}
    served = [row for row in rows if row["status"] == "in_service"]
    queued = [row for row in rows if row["status"] == "waiting"]
    out = []
    for row in served + queued:
        data = dict(
            id=row["id"],
            shop_id=row["shop_id"],
            booking_id=row["booking_id"],
            customer_id=row["customer_id"],
            customer_name=row["customer_name"],
            service_ids=row["service_ids"],
            staff_id=row["staff_id"],
            status=row["status"],
            is_walk_in=row["is_walk_in"],
            position=position.get(row["id"]),
            estimated_wait_minutes=waits.get(row["id"]),
            joined_at=_z(row["joined_at"]),
        )
        out.append(StaffQueueEntry(**data, service_names=row["service_names"]) if with_names else QueueEntry(**data))
    return out


def _owner_queue(conn: Connection, shop_id: uuid.UUID, now: datetime) -> OwnerQueue:
    rows = _live_rows(conn, shop_id)
    waits, next_wait = _estimates(conn, shop_id, rows, now)
    day_start, day_end = dhaka_day_bounds(now)
    finished = conn.execute(
        "select count(*)::int as n from queue_entries where shop_id = %s and status = 'completed' "
        "and finished_at >= %s and finished_at < %s",
        (shop_id, day_start, day_end),
    ).fetchone()["n"]
    candidates = conn.execute(
        f"{_SHOP_SELECT} where b.shop_id = %s and b.status = 'confirmed' and b.starts_at < %s "
        "and not exists (select 1 from queue_entries q where q.booking_id = b.id) "
        "order by b.starts_at, b.id",
        (shop_id, day_end),
    ).fetchall()
    expected = [
        booking
        for booking in _owner_bookings(conn, candidates, now)
        if "arrive" in booking.actions and day_start <= datetime.fromisoformat(booking.starts_at) < day_end
    ]
    return OwnerQueue(
        entries=_entries(rows, waits),
        finished_today=finished,
        new_customer_wait_minutes=next_wait,
        expected=expected,
        updated_at=_z(now),
    )


def _my_shop_id(conn: Connection, user: CurrentUser) -> uuid.UUID:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    return shop["id"]


@router.get("/shops/me/queue", response_model=OwnerQueue)
def get_queue(user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)) -> OwnerQueue:
    return _owner_queue(conn, _my_shop_id(conn, user), datetime.now(UTC))


# ---- FR-06.4 telling people their turn is close -------------------------------------------


def _notify_turn_near(conn: Connection, shop_id: uuid.UUID) -> None:
    """Tells every waiting customer with an account who is now number 1 or 2 (`TURN_NEAR_POSITION`)
    that their turn is close. Each queue entry is told once: the entry id is kept in the notification's
    params, so a later change in the line never repeats it. Walk-ins have no account and are skipped.
    Call it as the last step of a request that changed the queue (the email and SMS go out at once)."""
    waiting = [row for row in _live_rows(conn, shop_id) if row["status"] == "waiting"]
    shop_name = None
    for position, row in enumerate(waiting[:TURN_NEAR_POSITION], start=1):
        if row["customer_id"] is None:
            continue
        told = conn.execute(
            "select 1 from notifications where user_id = %s and type = 'queue_turn_near' "
            "and params->>'entry_id' = %s",
            (row["customer_id"], str(row["id"])),
        ).fetchone()
        if told:
            continue
        if shop_name is None:
            shop_name = conn.execute("select name from shops where id = %s", (shop_id,)).fetchone()["name"]
        notify(
            conn,
            row["customer_id"],
            "queue_turn_near",
            {"shop_name": shop_name, "position": position, "entry_id": str(row["id"])},
            booking_id=row["booking_id"],
        )


def _notify_wait_changed(conn: Connection, shop_id: uuid.UUID) -> None:
    """FR-06.4 Tells a waiting customer with an account that the wait changed. It is for the people
    further back (the first `TURN_NEAR_POSITION` are told their turn is close instead). The minutes
    last told are kept in the params of the last `queue_wait_changed` notification of that queue entry,
    and nobody told yet counts as 0, so a person is told when their wait first reaches
    `WAIT_CHANGE_MINUTES`, and again each time it moves by that much. No migration is needed."""
    now = datetime.now(UTC)
    rows = _live_rows(conn, shop_id)
    waits, _ = _estimates(conn, shop_id, rows, now)
    waiting = [row for row in rows if row["status"] == "waiting"]
    shop_name = None
    for position, row in enumerate(waiting, start=1):
        if position <= TURN_NEAR_POSITION or row["customer_id"] is None:
            continue
        minutes = waits[row["id"]]
        last = conn.execute(
            "select params->>'minutes' as minutes from notifications where user_id = %s "
            "and type = 'queue_wait_changed' and params->>'entry_id' = %s order by created_at desc limit 1",
            (row["customer_id"], str(row["id"])),
        ).fetchone()
        told = int(last["minutes"]) if last else 0
        if abs(minutes - told) < WAIT_CHANGE_MINUTES:
            continue
        if shop_name is None:
            shop_name = conn.execute("select name from shops where id = %s", (shop_id,)).fetchone()["name"]
        notify(
            conn,
            row["customer_id"],
            "queue_wait_changed",
            {"shop_name": shop_name, "minutes": minutes, "entry_id": str(row["id"])},
            booking_id=row["booking_id"],
        )


def _notify_queue(conn: Connection, shop_id: uuid.UUID) -> None:
    """Everything FR-06.4 sends after the queue changed. Call it as the last step of the request."""
    _notify_turn_near(conn, shop_id)
    _notify_wait_changed(conn, shop_id)


# ---- joining ----------------------------------------------------------------------------


def _add_entry(
    conn: Connection,
    *,
    shop_id: uuid.UUID,
    name: str,
    service_ids: list[uuid.UUID],
    staff_id: uuid.UUID | None,
    booking_id: uuid.UUID | None = None,
    customer_id: uuid.UUID | None = None,
) -> None:
    entry_id = conn.execute(
        "insert into queue_entries (shop_id, booking_id, customer_id, customer_name, staff_id, is_walk_in) "
        "values (%s, %s, %s, %s, %s, %s) returning id",
        (shop_id, booking_id, customer_id, name, staff_id, booking_id is None),
    ).fetchone()["id"]
    for service_id in service_ids:
        conn.execute(
            "insert into queue_entry_services (queue_entry_id, service_id) values (%s, %s)", (entry_id, service_id)
        )


@router.post("/shops/me/queue/walk-ins", response_model=OwnerQueue)
def add_walk_in(body: WalkIn, user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)) -> OwnerQueue:
    """FR-06.1 A customer who walked in joins the end of the queue (no account needed)."""
    shop_id = _my_shop_id(conn, user)
    found = conn.execute(
        "select id from services where shop_id = %s and is_active and id = any(%s)", (shop_id, body.service_ids)
    ).fetchall()
    if len(found) != len(body.service_ids):
        raise ApiError(400, "unknown_service", "Choose services of your shop that are switched on")
    if body.staff_id is not None:
        staff = conn.execute(
            "select id from staff where id = %s and shop_id = %s and is_active", (body.staff_id, shop_id)
        ).fetchone()
        if staff is None:
            raise ApiError(404, "staff_not_found", "Staff member not found")
        can_do = conn.execute(
            "select count(*)::int as n from staff_services where staff_id = %s and service_id = any(%s)",
            (body.staff_id, body.service_ids),
        ).fetchone()["n"]
        if can_do != len(body.service_ids):
            raise ApiError(400, "staff_cannot_do", "This staff member does not do all the chosen services")
    _add_entry(
        conn, shop_id=shop_id, name=body.customer_name, service_ids=body.service_ids, staff_id=body.staff_id
    )
    return _owner_queue(conn, shop_id, datetime.now(UTC))


@router.post("/shops/me/queue/check-in", response_model=OwnerQueue)
def check_in(body: CheckIn, user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)) -> OwnerQueue:
    """FR-06.1 A booked customer is at the shop: the booking becomes `arrived` and they join the queue."""
    shop_id = _my_shop_id(conn, user)
    now = datetime.now(UTC)
    row = conn.execute(f"{_SHOP_SELECT} where b.id = %s and b.shop_id = %s", (body.booking_id, shop_id)).fetchone()
    if row is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    if conn.execute("select 1 from queue_entries where booking_id = %s", (body.booking_id,)).fetchone():
        raise ApiError(409, "already_in_queue", "This customer is already in the queue")
    _progress(conn, row, "arrive", now)  # 409 invalid_status when the booking cannot arrive now
    owner = conn.execute("select customer_id from bookings where id = %s", (body.booking_id,)).fetchone()
    service_ids = [
        item["service_id"]
        for item in conn.execute(
            "select service_id from booking_items where booking_id = %s order by id", (body.booking_id,)
        ).fetchall()
    ]
    _add_entry(
        conn,
        shop_id=shop_id,
        name=row["customer_name"],
        service_ids=service_ids,
        staff_id=row["staff_id"],
        booking_id=body.booking_id,
        customer_id=owner["customer_id"],
    )
    queue = _owner_queue(conn, shop_id, now)
    _notify_queue(conn, shop_id)
    return queue


# ---- moving one person ------------------------------------------------------------------


def _apply(conn: Connection, shop_id: uuid.UUID, entry_id: uuid.UUID, action: str, now: datetime, *, staff_id=None):
    """start, finish or remove one entry. `staff_id` is given when a staff member does it."""
    entry = conn.execute(
        "select id, booking_id, staff_id, status from queue_entries where id = %s and shop_id = %s for update",
        (entry_id, shop_id),
    ).fetchone()
    if entry is None:
        raise ApiError(404, "entry_not_found", "This person is not in the queue")
    if staff_id is not None and entry["staff_id"] not in (None, staff_id):
        raise ApiError(404, "entry_not_found", "This person is not in the queue")

    if action == "start" and entry["status"] == "waiting":
        who = staff_id or entry["staff_id"]
        if who is not None and conn.execute(
            "select 1 from queue_entries where shop_id = %s and staff_id = %s and status = 'in_service'", (shop_id, who)
        ).fetchone():
            raise ApiError(409, "staff_busy", "This staff member is already serving someone")
        conn.execute(
            "update queue_entries set status = 'in_service', started_at = %s, staff_id = %s where id = %s",
            (now, who, entry_id),
        )
        _move_booking(conn, entry["booking_id"], "arrived", "in_service", now)
    elif action == "finish" and entry["status"] == "in_service":
        conn.execute("update queue_entries set status = 'completed', finished_at = %s where id = %s", (now, entry_id))
        _move_booking(conn, entry["booking_id"], "in_service", "completed", now)
    elif action == "remove" and entry["status"] == "waiting":
        conn.execute("update queue_entries set status = 'cancelled', finished_at = %s where id = %s", (now, entry_id))
    else:
        raise ApiError(409, "invalid_status", "This cannot be done to this person now")


def _move_booking(conn: Connection, booking_id, before: str, after: str, now: datetime) -> None:
    """The booking of a booked customer follows the queue. If it was already moved by hand, it stays."""
    if booking_id is None:
        return
    row = conn.execute(f"{_SHOP_SELECT} where b.id = %s", (booking_id,)).fetchone()
    if row is None or row["status"] != before:
        return
    conn.execute("update bookings set status = %s where id = %s and status = %s", (after, booking_id, before))
    if after == "completed":
        _collect_the_rest(conn, row, now)


@router.post("/shops/me/queue/{entry_id}/{action}", response_model=OwnerQueue)
def move_entry(
    entry_id: uuid.UUID,
    action: OwnerQueueAction,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerQueue:
    shop_id = _my_shop_id(conn, user)
    now = datetime.now(UTC)
    _apply(conn, shop_id, entry_id, action, now)
    queue = _owner_queue(conn, shop_id, now)
    _notify_queue(conn, shop_id)
    return queue


# ---- staff ------------------------------------------------------------------------------


def _my_staff(conn: Connection, user: CurrentUser) -> dict:
    staff = conn.execute(
        "select id, shop_id, full_name, is_active from staff where user_id = %s", (user.id,)
    ).fetchone()
    if staff is None:
        raise ApiError(404, "staff_not_found", "This login is not linked to a staff member")
    if not staff["is_active"]:
        raise ApiError(403, "staff_inactive", "This staff account is switched off")
    return staff


def _staff_queue(conn: Connection, staff: dict, now: datetime) -> StaffQueue:
    rows = _live_rows(conn, staff["shop_id"])
    waits, _ = _estimates(conn, staff["shop_id"], rows, now)
    mine = [row for row in rows if row["staff_id"] in (None, staff["id"])]
    return StaffQueue(
        staff_id=staff["id"],
        staff_name=staff["full_name"],
        entries=_entries(mine, waits, with_names=True),
        updated_at=_z(now),
    )


@router.get("/staff/me/queue", response_model=StaffQueue)
def get_staff_queue(user: CurrentUser = StaffOnly, conn: Connection = Depends(get_conn)) -> StaffQueue:
    return _staff_queue(conn, _my_staff(conn, user), datetime.now(UTC))


@router.post("/staff/me/queue/{entry_id}/{action}", response_model=StaffQueue)
def staff_move_entry(
    entry_id: uuid.UUID,
    action: StaffQueueAction,
    user: CurrentUser = StaffOnly,
    conn: Connection = Depends(get_conn),
) -> StaffQueue:
    """A staff member starts someone waiting for them (or for anyone) and finishes their own person.
    Removing someone from the queue stays with the owner."""
    staff = _my_staff(conn, user)
    now = datetime.now(UTC)
    _apply(conn, staff["shop_id"], entry_id, action, now, staff_id=staff["id"])
    queue = _staff_queue(conn, staff, now)
    _notify_queue(conn, staff["shop_id"])
    return queue
