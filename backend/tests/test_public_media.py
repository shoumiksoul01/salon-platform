"""FR-02.3 Virtual visit: the public photos and tour link."""

import uuid

from .conftest import create_user, run_sql
from .test_shops_nearby import add_shop


def media(client, shop_id):
    return client.get(f"/api/v1/shops/{shop_id}/media")


def test_only_approved_shops_have_media(client):
    for status in ("draft", "pending", "rejected", "suspended"):
        shop = add_shop(f"Hidden {status}", 23.81, 90.41, status=status)
        response = media(client, shop)
        assert response.status_code == 404 and response.json()["code"] == "shop_not_found"
    assert media(client, uuid.uuid4()).status_code == 404
    assert client.get("/api/v1/shops/not-a-uuid/media").status_code == 422


def test_a_shop_without_media(client):
    shop = add_shop("Bare", 23.81, 90.41)
    assert media(client, shop).json() == {"images": [], "tour_url": None}


def test_photos_in_display_order_and_the_tour_link(client):
    shop = add_shop("Photos", 23.81, 90.41)
    run_sql(
        "insert into shop_images (shop_id, url, alt_text, sort_order) values "
        "(%s, 'b.jpg', 'Second', 2), (%s, 'a.jpg', 'First', 1)",
        (shop, shop),
    )
    run_sql("update shops set tour_url = 'https://tour.example.com/x' where id = %s", (shop,))

    data = media(client, shop).json()
    assert [image["alt_text"] for image in data["images"]] == ["First", "Second"]
    first = data["images"][0]
    assert first["url"].endswith("/a.jpg") and first["sort_order"] == 1 and first["shop_id"] == str(shop)
    assert data["tour_url"] == "https://tour.example.com/x"


def test_other_shops_photos_are_not_mixed_in(client):
    shop = add_shop("Mine", 23.81, 90.41)
    other = add_shop("Other", 23.82, 90.41)
    run_sql("insert into shop_images (shop_id, url, alt_text) values (%s, 'x.jpg', 'Other photo')", (other,))
    assert media(client, shop).json()["images"] == []


def test_the_owners_own_media_route_is_not_taken_over(client):
    # "me" is not a shop id: /shops/me/media must still be the owner's route (FR-01.4).
    assert client.get("/api/v1/shops/me/media").status_code == 401
    _, customer = create_user("customer")
    assert client.get("/api/v1/shops/me/media", headers=customer).status_code == 403
    _, owner = create_user("owner")
    assert client.get("/api/v1/shops/me/media", headers=owner).status_code in (200, 404)
