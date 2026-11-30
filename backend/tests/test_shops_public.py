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


# --- staff for the chosen services ----------------------------------------------


def make_staff(shop_id, name, services=(), active=True, phone=None):
    rows = run_sql(
        """
        insert into staff (shop_id, full_name, phone, email, role_title, is_active)
        values (%s, %s, %s, 'private@example.com', 'Stylist', %s) returning id
        """,
        (shop_id, name, phone or f"01{uuid.uuid4().int % 10**9:09d}", active),
    )
    staff_id = rows[0][0]
    for service_id in services:
        run_sql("insert into staff_services (staff_id, service_id) values (%s, %s)", (staff_id, service_id))
    return staff_id


def staff_url(shop_id, *service_ids):
    query = "&".join(f"service_ids={service_id}" for service_id in service_ids)
    return f"/api/v1/shops/{shop_id}/staff" + (f"?{query}" if query else "")


def names(response):
    return [item["full_name"] for item in response.json()["items"]]


def test_staff_are_not_visible_for_a_shop_that_is_not_approved(client):
    for status in NOT_VISIBLE:
        shop_id = make_shop(status=status)
        assert client.get(staff_url(shop_id)).status_code == 404, status
    assert client.get(staff_url(uuid.uuid4())).status_code == 404


def test_lists_active_staff_with_their_services_and_no_private_data(client):
    shop_id = make_shop()
    cut = make_service(shop_id, name="Hair cut")
    facial = make_service(shop_id, name="Facial")
    make_staff(shop_id, "Rima", [cut, facial])
    make_staff(shop_id, "Sumi", [cut])
    make_staff(shop_id, "Gone", [cut], active=False)
    make_staff(make_shop(name="Other"), "Elsewhere")

    response = client.get(staff_url(shop_id))
    assert response.status_code == 200
    assert names(response) == ["Rima", "Sumi"]
    assert response.json()["total"] == 2
    rima, sumi = response.json()["items"]
    assert rima["role_title"] == "Stylist"
    assert rima["service_ids"] == [str(facial), str(cut)]  # by service name
    assert sumi["service_ids"] == [str(cut)]
    assert set(rima) == {"id", "full_name", "role_title", "service_ids"}  # no phone or email


def test_staff_must_do_all_chosen_services(client):
    shop_id = make_shop()
    cut = make_service(shop_id, name="Hair cut")
    facial = make_service(shop_id, name="Facial")
    make_staff(shop_id, "Rima", [cut, facial])
    make_staff(shop_id, "Sumi", [cut])
    make_staff(shop_id, "Nobody")

    assert names(client.get(staff_url(shop_id, cut))) == ["Rima", "Sumi"]
    assert names(client.get(staff_url(shop_id, facial))) == ["Rima"]
    assert names(client.get(staff_url(shop_id, cut, facial))) == ["Rima"]
    assert names(client.get(staff_url(shop_id, cut, cut))) == ["Rima", "Sumi"]  # a repeat counts once


def test_a_service_nobody_can_do_gives_an_empty_list(client):
    shop_id = make_shop()
    cut = make_service(shop_id)
    make_staff(shop_id, "Rima", [cut])
    for wanted in (uuid.uuid4(), make_service(make_shop(name="Other"))):
        response = client.get(staff_url(shop_id, wanted))
        assert response.status_code == 200
        assert response.json()["items"] == []
        assert response.json()["total"] == 0


def test_inactive_services_do_not_count(client):
    shop_id = make_shop()
    cut = make_service(shop_id, name="Hair cut")
    retired = make_service(shop_id, name="Old", active=False)
    make_staff(shop_id, "Rima", [cut, retired])

    assert client.get(staff_url(shop_id)).json()["items"][0]["service_ids"] == [str(cut)]
    assert client.get(staff_url(shop_id, retired)).json()["items"] == []


def test_staff_are_paged_and_bad_ids_are_rejected(client):
    shop_id = make_shop()
    for name in ("A", "B", "C"):
        make_staff(shop_id, name)
    body = client.get(staff_url(shop_id) + "?limit=2&offset=1").json()
    assert [item["full_name"] for item in body["items"]] == ["B", "C"]
    assert body["total"] == 3
    assert client.get(staff_url(shop_id) + "?service_ids=not-a-uuid").status_code == 422
