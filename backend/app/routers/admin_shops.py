"""FR-10.1 Approve, reject and suspend shops: the administrator's side.

Draft shops belong to their owner until they are submitted, so they never appear here.
Item shape = frontend/src/mocks/adminShops.ts (`AdminShop`), so wiring is only a swap.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from pydantic import BaseModel

from ..auth import require_role
from ..db import get_conn
from ..errors import ApiError
from ..storage import SHOP_DOCUMENTS_BUCKET, Storage, get_storage

router = APIRouter(prefix="/admin/shops", tags=["admin shop approvals (FR-10.1)"])

ShopStatus = Literal["pending", "approved", "rejected", "suspended"]


class AdminShopDocument(BaseModel):
    id: uuid.UUID
    file_name: str
    file_url: str | None  # short-lived signed link; null if it could not be made


class AdminShop(BaseModel):
    id: uuid.UUID
    owner_id: uuid.UUID
    owner_name: str
    name: str
    description: str
    address: str
    area: str
    city: str
    latitude: float | None
    longitude: float | None
    phone: str
    gender_category: Literal["men", "women", "unisex"]
    status: ShopStatus
    approval_reason: str | None
    requires_booking_approval: bool
    allowed_payment_modes: list[Literal["deposit", "full", "pay_at_shop"]]
    cover_image_url: str | None
    rating_average: float
    review_count: int
    created_at: str  # ISO 8601, UTC
    documents: list[AdminShopDocument]


class AdminShopList(BaseModel):
    items: list[AdminShop]
    total: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------

_SELECT = """
    select s.*, p.full_name as owner_name
    from shops s join profiles p on p.id = s.owner_id
    where s.status <> 'draft'
"""


def _responses(conn: Connection, rows: list[dict], storage: Storage) -> list[AdminShop]:
    documents: dict[uuid.UUID, list[AdminShopDocument]] = {row["id"]: [] for row in rows}
    found = conn.execute(
        """
        select id, shop_id, file_name, file_url from shop_documents
        where shop_id = any(%s) order by uploaded_at, id
        """,
        (list(documents),),
    ).fetchall()
    for document in found:
        documents[document["shop_id"]].append(
            AdminShopDocument(
                id=document["id"],
                file_name=document["file_name"],
                file_url=storage.signed_url(SHOP_DOCUMENTS_BUCKET, document["file_url"]) or None,
            )
        )
    return [
        AdminShop(
            **{
                key: row[key]
                for key in AdminShop.model_fields
                if key not in ("phone", "latitude", "longitude", "created_at", "documents")
            },
            phone=row["phone"] or "",
            latitude=None if row["latitude"] is None else float(row["latitude"]),
            longitude=None if row["longitude"] is None else float(row["longitude"]),
            created_at=row["created_at"].isoformat().replace("+00:00", "Z"),
            documents=documents[row["id"]],
        )
        for row in rows
    ]


def _load_one(conn: Connection, shop_id: uuid.UUID, storage: Storage) -> AdminShop:
    row = conn.execute(_SELECT + " and s.id = %s", (shop_id,)).fetchone()
    if row is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    return _responses(conn, [row], storage)[0]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

AdminOnly = Depends(require_role("admin"))


@router.get("", response_model=AdminShopList, dependencies=[AdminOnly])
def list_shops(
    status: ShopStatus | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> AdminShopList:
    where, params = "", []
    if status is not None:
        where, params = " and s.status = %s", [status]
    count = conn.execute(
        f"select count(*) as n from ({_SELECT}{where}) as matching", params
    ).fetchone()
    assert count is not None
    # Oldest first, so the shop that has waited longest is at the top.
    rows = conn.execute(
        f"{_SELECT}{where} order by s.created_at, s.id limit %s offset %s",
        [*params, limit, offset],
    ).fetchall()
    return AdminShopList(
        items=_responses(conn, rows, storage), total=count["n"], limit=limit, offset=offset
    )


@router.get("/{shop_id}", response_model=AdminShop, dependencies=[AdminOnly])
def get_shop(
    shop_id: uuid.UUID,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> AdminShop:
    return _load_one(conn, shop_id, storage)
