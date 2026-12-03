"""FR-06.3 The customer sees their place in the live queue.

  GET /api/v1/me/queue      customer      the queue the caller is standing in, or null

Shape = frontend/src/api/queue.ts (`MyQueue`). The caller is in a queue when they have an entry
that is `waiting` or `in_service` (a booked customer who was checked in, FR-06.1; walk-ins have no
account, so only booked customers can see this). The answer shows everybody in that shop's line
without names or services: `rows` holds the people being served first, then the waiting ones in the
order they joined, and `is_you` marks the caller. Positions and waits are the same numbers the owner
sees (FR-06.2). The page asks again every 10 seconds. If the caller somehow has two live entries
the newest one is used.
"""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..db import get_conn
from .bookings import _z
from .owner_queue import _entries, _estimates, _live_rows

router = APIRouter(tags=["customer queue (FR-06.3)"])
CustomerOnly = Depends(require_role("customer"))


class QueueRow(BaseModel):
    id: str
    is_you: bool
    is_walk_in: bool
    status: str
    position: int | None
    estimated_wait_minutes: int | None
    joined_at: str


class MyQueue(BaseModel):
    shop_id: str
    shop_name: str
    booking_id: str | None
    status: str  # waiting or in_service
    position: int | None
    people_ahead: int
    in_service_count: int
    estimated_wait_minutes: int | None
    staff_name: str | None
    service_names: list[str]
    rows: list[QueueRow]
    updated_at: str


@router.get("/me/queue", response_model=MyQueue | None)
def my_queue(user: CurrentUser = CustomerOnly, conn: Connection = Depends(get_conn)) -> MyQueue | None:
    now = datetime.now(UTC)
    mine = conn.execute(
        """
        select q.id, q.shop_id, sh.name as shop_name
        from queue_entries q join shops sh on sh.id = q.shop_id
        where q.customer_id = %s and q.status in ('waiting', 'in_service')
        order by q.joined_at desc, q.id limit 1
        """,
        (user.id,),
    ).fetchone()
    if mine is None:
        return None

    rows = _live_rows(conn, mine["shop_id"])
    waits, _ = _estimates(conn, mine["shop_id"], rows, now)
    entries = _entries(rows, waits, with_names=True)
    me = next((entry for entry in entries if entry.id == mine["id"]), None)
    if me is None:  # finished or removed between the two reads
        return None

    staff_name = None
    if me.staff_id is not None:
        found = conn.execute("select full_name from staff where id = %s", (me.staff_id,)).fetchone()
        staff_name = found["full_name"] if found else None
    return MyQueue(
        shop_id=str(mine["shop_id"]),
        shop_name=mine["shop_name"],
        booking_id=str(me.booking_id) if me.booking_id else None,
        status=me.status,
        position=me.position,
        people_ahead=0 if me.position is None else me.position - 1,
        in_service_count=sum(1 for entry in entries if entry.status == "in_service"),
        estimated_wait_minutes=me.estimated_wait_minutes,
        staff_name=staff_name,
        service_names=me.service_names,
        rows=[
            QueueRow(
                id=str(entry.id),
                is_you=entry.id == me.id,
                is_walk_in=entry.is_walk_in,
                status=entry.status,
                position=entry.position,
                estimated_wait_minutes=entry.estimated_wait_minutes,
                joined_at=entry.joined_at,
            )
            for entry in entries
        ],
        updated_at=_z(now),
    )
