import uuid

from .conftest import create_user, run_sql

NOT_VISIBLE = ("draft", "pending", "rejected", "suspended")


def make_shop(status="approved", name="Glow Salon", address="House 1, Road 2"):
    owner_id, _ = create_user("owner")
    rows = run_sql(
        "insert into shops (owner_id, name, address, status) values (%s, %s, %s, %s) returning id",
        (owner_id, name, address, status),
    )
    return rows[0][0]


def make_service(shop_id, name="Hair cut", active=True, price=30000, minutes=30):
    rows = run_sql(
        """
        insert into services (shop_id, name, price_poisha, duration_minutes, is_active)
        values (%s, %s, %s, %s, %s) returning id
        """,
        (shop_id, name, price, minutes, active),
    )
    return rows[0][0]


# --- who can see what ------------------------------------------------------------


def test_shop_info_is_public_and_has_no_owner_data(client):
    shop_id = make_shop()
    response = client.get(f"/api/v1/shops/{shop_id}")
    assert response.status_code == 200
    assert response.json() == {"id": str(shop_id), "name": "Glow Salon", "address": "House 1, Road 2"}


def test_only_approved_shops_are_visible(client):
    for status in NOT_VISIBLE:
        shop_id = make_shop(status=status)
        make_service(shop_id)
        for path in ("", "/services"):
            response = client.get(f"/api/v1/shops/{shop_id}{path}")
            assert response.status_code == 404, (status, path)
            assert response.json()["code"] == "shop_not_found"


def test_unknown_shop_is_404(client):
    for path in ("", "/services"):
        assert client.get(f"/api/v1/shops/{uuid.uuid4()}{path}").status_code == 404


def test_shop_me_routes_are_not_shadowed(client):
    # /shops/me belongs to the owner router; the public {shop_id} route must not catch it.
    assert client.get("/api/v1/shops/me").status_code == 401
    assert client.get("/api/v1/shops/me/services").status_code == 401


# --- services --------------------------------------------------------------------


def test_lists_active_services_only_by_name(client):
    shop_id = make_shop()
    other_shop = make_shop(name="Other")
    make_service(shop_id, name="Hair cut")
    make_service(shop_id, name="Facial", price=50000, minutes=45)
    make_service(shop_id, name="Hidden", active=False)
    make_service(other_shop, name="Not mine")

    body = client.get(f"/api/v1/shops/{shop_id}/services").json()
    assert [item["name"] for item in body["items"]] == ["Facial", "Hair cut"]
    assert body["total"] == 2
    first = body["items"][0]
    assert first["price_poisha"] == 50000
    assert first["duration_minutes"] == 45
    assert first["shop_id"] == str(shop_id)
    assert first["is_active"] is True
    assert first["image_urls"] == []


def test_services_are_paged(client):
    shop_id = make_shop()
    for name in ("A", "B", "C"):
        make_service(shop_id, name=name)
    body = client.get(f"/api/v1/shops/{shop_id}/services?limit=2&offset=1").json()
    assert [item["name"] for item in body["items"]] == ["B", "C"]
    assert body["total"] == 3
    assert client.get(f"/api/v1/shops/{shop_id}/services?limit=101").status_code == 422


def test_service_pictures_are_public_links(client):
    shop_id = make_shop()
    service_id = make_service(shop_id)
    path = f"{shop_id}/services/{uuid.uuid4()}.jpg"
    run_sql("insert into service_images (service_id, url, sort_order) values (%s, %s, 0)", (service_id, path))
    item = client.get(f"/api/v1/shops/{shop_id}/services").json()["items"][0]
    assert item["image_urls"] == [f"https://files.test/public/shop-images/{path}"]


def test_empty_shop_has_no_services(client):
    shop_id = make_shop()
    body = client.get(f"/api/v1/shops/{shop_id}/services").json()
    assert body["items"] == []
    assert body["total"] == 0
