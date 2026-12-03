"""FR-02.3 Virtual visit: the photos and the tour link of a shop, for the public shop page.

Public, no login. Only an approved shop has media; any other id answers 404 `shop_not_found`.
Response shape = frontend/src/api/shopMedia.ts (`ShopMedia`), the same as the owner's
`GET /shops/me/media` (FR-01.4).

  GET /api/v1/shops/{id}/media    photos in display order, and the tour link (or null)

The rest of the shop page (`GET /shops/{id}/details`) is in shops_discovery.py (FR-02.2).
This router is included after `shop_media` so that `/shops/me/media` stays the owner's.
"""

import uuid

from fastapi import APIRouter, Depends
from psycopg import Connection

from ..db import get_conn
from ..errors import ApiError
from ..storage import Storage, get_storage
from .shop_media import OwnerMedia
from .shop_media import _media as _shop_media

router = APIRouter(prefix="/shops", tags=["virtual visit (FR-02.3)"])


@router.get("/{shop_id}/media", response_model=OwnerMedia)
def public_media(
    shop_id: uuid.UUID,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> OwnerMedia:
    shop = conn.execute(
        "select id from shops where id = %s and status = 'approved'", (shop_id,)
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    return _shop_media(conn, shop, storage)
