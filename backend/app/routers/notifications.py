"""C-08 Notifications of the signed-in user (every role).

Response shape = frontend/src/api/notifications.ts (`MyNotification`). The text is not stored:
the page builds it from `type` and `params`. Other features create notifications with
`app.notifications.notify()`; there is no endpoint to create one.

  GET /api/v1/me/notifications               newest first, filter unread_only, paginated
  GET /api/v1/me/notifications/unread-count  the number for the bell icon
  PUT /api/v1/me/notifications/read-all      mark every notification as read
  PUT /api/v1/me/notifications/{id}/read     mark one as read
"""

import uuid
from datetime import UTC

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..auth import CurrentUser, get_current_user
from ..db import get_conn
from ..errors import ApiError

router = APIRouter(prefix="/me/notifications", tags=["notifications (C-08)"])


class Notification(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    type: str
    params: dict
    booking_id: uuid.UUID | None
    is_read: bool
    created_at: str


class NotificationPage(BaseModel):
    items: list[Notification]
    total: int
    unread: int  # all unread of this user, whatever the filter
    limit: int
    offset: int


class UnreadCount(BaseModel):
    unread: int


class MarkedRead(BaseModel):
    updated: int


_COLUMNS = "id, user_id, type, params, booking_id, is_read, created_at"


def _to_model(row: dict) -> Notification:
    created = row["created_at"].astimezone(UTC).isoformat().replace("+00:00", "Z")
    return Notification(**{**row, "created_at": created})


def _unread(conn: Connection, user_id: uuid.UUID) -> int:
    return conn.execute(
        "select count(*) as n from notifications where user_id = %s and not is_read", (user_id,)
    ).fetchone()["n"]


@router.get("", response_model=NotificationPage)
def list_notifications(
    unread_only: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = Depends(get_current_user),
    conn: Connection = Depends(get_conn),
) -> NotificationPage:
    where = "where user_id = %s" + (" and not is_read" if unread_only else "")
    total = conn.execute(f"select count(*) as n from notifications {where}", (user.id,)).fetchone()[
        "n"
    ]
    rows = conn.execute(
        f"select {_COLUMNS} from notifications {where} "
        "order by created_at desc, id limit %s offset %s",
        (user.id, limit, offset),
    ).fetchall()
    return NotificationPage(
        items=[_to_model(row) for row in rows],
        total=total,
        unread=_unread(conn, user.id),
        limit=limit,
        offset=offset,
    )


@router.get("/unread-count", response_model=UnreadCount)
def unread_count(
    user: CurrentUser = Depends(get_current_user), conn: Connection = Depends(get_conn)
) -> UnreadCount:
    return UnreadCount(unread=_unread(conn, user.id))


@router.put("/read-all", response_model=MarkedRead)
def mark_all_read(
    user: CurrentUser = Depends(get_current_user), conn: Connection = Depends(get_conn)
) -> MarkedRead:
    cursor = conn.execute(
        "update notifications set is_read = true where user_id = %s and not is_read", (user.id,)
    )
    return MarkedRead(updated=cursor.rowcount)


@router.put("/{notification_id}/read", response_model=Notification)
def mark_read(
    notification_id: uuid.UUID,
    user: CurrentUser = Depends(get_current_user),
    conn: Connection = Depends(get_conn),
) -> Notification:
    # Someone else's id looks the same as a missing one, so ids cannot be probed.
    row = conn.execute(
        f"update notifications set is_read = true where id = %s and user_id = %s "
        f"returning {_COLUMNS}",
        (notification_id, user.id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "notification_not_found", "This notification does not exist")
    return _to_model(row)
