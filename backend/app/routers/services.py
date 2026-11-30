"""FR-01.2 Services and prices: the signed-in owner's own services.

Response shape = frontend/src/mocks/shops.ts (`Service`), so wiring is only a swap.
Pictures go to the public bucket `shop-images` under <shop id>/services/. The table
keeps the storage path; the API sends and receives the public link.
"""

import re
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from ..storage import SHOP_IMAGES_BUCKET, Storage, get_storage
from .shop import _get_or_create_shop_row

router = APIRouter(prefix="/shops/me/services", tags=["services and prices (FR-01.2)"])

# Same limits as frontend/src/api/services.ts and pages/owner/ServicesPage.tsx.
MAX_SERVICE_IMAGES = 3
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_PRICE_POISHA = 100_000_000  # 10 lakh taka
ALLOWED_IMAGES = {  # extension -> content type
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "webp": "image/webp",
}
# The file name the upload endpoint makes: a UUID and a fixed extension.
IMAGE_NAME = re.compile(r"^[0-9a-f-]{36}\.(?:jpg|png|webp)$")

GenderCategory = Literal["men", "women", "unisex"]


class ServiceBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=80)
    price_poisha: int = Field(gt=0, le=MAX_PRICE_POISHA)
    duration_minutes: int = Field(ge=5, le=480)
    gender_category: GenderCategory
    image_urls: list[str] = Field(default_factory=list, max_length=MAX_SERVICE_IMAGES)


class ServiceChanges(BaseModel):
    """PATCH: only the fields that are sent change. null is not accepted."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(default=None, min_length=2, max_length=80)
    price_poisha: int = Field(default=None, gt=0, le=MAX_PRICE_POISHA)
    duration_minutes: int = Field(default=None, ge=5, le=480)
    gender_category: GenderCategory = None
    image_urls: list[str] = Field(default=None, max_length=MAX_SERVICE_IMAGES)
    is_active: bool = None  # false hides it from customers; old bookings keep it


class Service(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    name: str
    price_poisha: int
    duration_minutes: int
    gender_category: GenderCategory
    image_urls: list[str]
    is_active: bool


class ServiceList(BaseModel):
    items: list[Service]
    total: int
    limit: int
    offset: int


class UploadedImage(BaseModel):
    url: str


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def _responses(conn: Connection, rows: list[dict], storage: Storage) -> list[Service]:
    images: dict[uuid.UUID, list[str]] = {row["id"]: [] for row in rows}
    found = conn.execute(
        """
        select service_id, url from service_images
        where service_id = any(%s) order by sort_order, id
        """,
        (list(images),),
    ).fetchall()
    for image in found:
        images[image["service_id"]].append(storage.public_url(SHOP_IMAGES_BUCKET, image["url"]))
    return [
        Service(
            **{key: row[key] for key in Service.model_fields if key != "image_urls"},
            image_urls=images[row["id"]],
        )
        for row in rows
    ]


def _image_paths(urls: list[str], shop_id: uuid.UUID, storage: Storage) -> list[str]:
    """Turns picture links back into storage paths. Only this shop's own uploads are
    accepted, so a service cannot point at another shop's file or an outside site."""
    prefix = storage.public_url(SHOP_IMAGES_BUCKET, f"{shop_id}/services/")
    paths: list[str] = []
    for url in urls:
        name = url.removeprefix(prefix)
        if name == url or not IMAGE_NAME.match(name):
            raise ApiError(400, "bad_image", "Upload the picture first")
        paths.append(f"{shop_id}/services/{name}")
    if len(set(paths)) != len(paths):
        raise ApiError(400, "bad_image", "The same picture was added twice")
    return paths


def _save_images(conn: Connection, service_id: uuid.UUID, paths: list[str]) -> None:
    for order, path in enumerate(paths):
        conn.execute(
            "insert into service_images (service_id, url, sort_order) values (%s, %s, %s)",
            (service_id, path, order),
        )


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

OwnerOnly = Depends(require_role("owner"))


@router.get("", response_model=ServiceList)
def list_services(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> ServiceList:
    shop = _get_or_create_shop_row(conn, user)
    count = conn.execute(
        "select count(*) as n from services where shop_id = %s", (shop["id"],)
    ).fetchone()
    assert count is not None
    # Active and inactive, newest first (the page adds a new service at the top).
    rows = conn.execute(
        """
        select * from services where shop_id = %s
        order by created_at desc, id limit %s offset %s
        """,
        (shop["id"], limit, offset),
    ).fetchall()
    return ServiceList(
        items=_responses(conn, rows, storage), total=count["n"], limit=limit, offset=offset
    )


@router.post("/images", response_model=UploadedImage, status_code=201)
def upload_service_image(
    file: UploadFile = File(...),
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> UploadedImage:
    shop = _get_or_create_shop_row(conn, user)
    file_name = (file.filename or "").strip()
    extension = file_name.rsplit(".", 1)[-1].lower() if "." in file_name else ""
    if extension not in ALLOWED_IMAGES:
        raise ApiError(400, "bad_type", "Only JPG, PNG or WebP pictures are accepted")
    content = file.file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise ApiError(400, "too_big", "The picture is bigger than 2 MB")
    if not content:
        raise ApiError(400, "bad_type", "The picture is empty")

    # The path uses a fresh id and a fixed extension, never the uploaded file name.
    path = f"{shop['id']}/services/{uuid.uuid4()}.{'jpg' if extension == 'jpeg' else extension}"
    storage.upload(SHOP_IMAGES_BUCKET, path, content, ALLOWED_IMAGES[extension])
    return UploadedImage(url=storage.public_url(SHOP_IMAGES_BUCKET, path))


@router.post("", response_model=Service, status_code=201)
def create_service(
    body: ServiceBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> Service:
    shop = _get_or_create_shop_row(conn, user)
    paths = _image_paths(body.image_urls, shop["id"], storage)
    row = conn.execute(
        """
        insert into services (shop_id, name, price_poisha, duration_minutes, gender_category)
        values (%s, %s, %s, %s, %s) returning *
        """,
        (shop["id"], body.name, body.price_poisha, body.duration_minutes, body.gender_category),
    ).fetchone()
    assert row is not None
    _save_images(conn, row["id"], paths)
    conn.commit()
    return _responses(conn, [row], storage)[0]


@router.patch("/{service_id}", response_model=Service)
def update_service(
    service_id: uuid.UUID,
    body: ServiceChanges,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    storage: Storage = Depends(get_storage),
) -> Service:
    shop = _get_or_create_shop_row(conn, user)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise ApiError(400, "nothing_to_update", "Send at least one field to change")
    # Locks the row, so two saves cannot mix their pictures.
    row = conn.execute(
        "select * from services where id = %s and shop_id = %s for update",
        (service_id, shop["id"]),
    ).fetchone()
    if row is None:
        raise ApiError(404, "service_not_found", "Service not found")

    urls = changes.pop("image_urls", None)
    removed: list[str] = []
    if urls is not None:
        paths = _image_paths(urls, shop["id"], storage)
        old = conn.execute(
            "delete from service_images where service_id = %s returning url", (service_id,)
        ).fetchall()
        removed = [image["url"] for image in old if image["url"] not in paths]
        _save_images(conn, service_id, paths)
    if changes:
        # The column names come from ServiceChanges, never from the request text.
        columns = ", ".join(f"{name} = %s" for name in changes)
        row = conn.execute(
            f"update services set {columns} where id = %s returning *",
            [*changes.values(), service_id],
        ).fetchone()
        assert row is not None
    conn.commit()
    for path in removed:  # only after the commit, so a failed save loses no file
        storage.delete(SHOP_IMAGES_BUCKET, path)
    return _responses(conn, [row], storage)[0]
