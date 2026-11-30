"""FR-03.1 Choose services and staff: what a customer can see before booking.

Public, no login. Only an approved shop is visible; a draft, pending, rejected or
suspended shop answers 404, the same as an unknown id, so nothing leaks.
Response shapes = frontend/src/api/bookFlow.ts (`Service`, `BookableStaff`).
"""

import uuid

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..db import get_conn
from ..errors import ApiError
from ..storage import Storage, get_storage
from .services import ServiceList, _responses

router = APIRouter(prefix="/shops", tags=["booking options (FR-03.1)"])


class PublicShop(BaseModel):
    id: uuid.UUID
    name: str
    address: str


def _approved_shop(conn: Connection, shop_id: uuid.UUID) -> dict:
    shop = conn.execute(
        "select id, name, address from shops where id = %s and status = 'approved'", (shop_id,)
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    return shop


@router.get("/{shop_id}", response_model=PublicShop)
def get_shop(shop_id: uuid.UUID, conn: Connection = Depends(get_conn)) -> dict:
    return _approved_shop(conn, shop_id)


@router.get("/{shop_id}/services", response_model=ServiceList)
def list_shop_services(
    shop_id: uuid.UUID,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> ServiceList:
    _approved_shop(conn, shop_id)
    count = conn.execute(
        "select count(*) as n from services where shop_id = %s and is_active", (shop_id,)
    ).fetchone()
    assert count is not None
    rows = conn.execute(
        """
        select * from services where shop_id = %s and is_active
        order by name, id limit %s offset %s
        """,
        (shop_id, limit, offset),
    ).fetchall()
    return ServiceList(
        items=_responses(conn, rows, storage), total=count["n"], limit=limit, offset=offset
    )
