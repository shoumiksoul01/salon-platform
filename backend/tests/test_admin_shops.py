import uuid

from .conftest import create_user, run_sql

URL = "/api/v1/admin/shops"


def make_shop(status="pending", name="Rupa Beauty Lounge", owner_name="Rupa Akter", days_ago=0):
    owner_id, _ = create_user("owner", full_name=owner_name)
    return run_sql(
        """
        insert into shops (owner_id, name, address, phone, latitude, longitude, status, created_at)
        values (%s, %s, 'Road 5, Dhanmondi', '01712345678', 23.7461, 90.376, %s,
                now() - make_interval(days => %s))
        returning id
        """,
        (owner_id, name, status, days_ago),
    )[0][0]


def admin_headers():
    return create_user("admin")[1]


# --- who may call it ---------------------------------------------------------


def test_login_is_needed(client):
    assert client.get(URL).status_code == 401


def test_other_roles_cannot_see_admin_shops(client):
    shop_id = make_shop()
    for role in ("customer", "owner", "staff"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403
        assert client.get(f"{URL}/{shop_id}", headers=headers).status_code == 403


# --- list ----------------------------------------------------------------------


def test_list_is_empty_without_shops(client):
    response = client.get(URL, headers=admin_headers())
    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_list_hides_drafts_and_puts_the_oldest_first(client):
    make_shop("draft", name="Draft")
    make_shop("pending", name="New", days_ago=1)
    make_shop("approved", name="Old", days_ago=9)
    body = client.get(URL, headers=admin_headers()).json()
    assert body["total"] == 2
    assert [shop["name"] for shop in body["items"]] == ["Old", "New"]


def test_list_filters_by_status(client):
    make_shop("pending", name="Waiting")
    make_shop("approved", name="Open")
    body = client.get(URL, headers=admin_headers(), params={"status": "pending"}).json()
    assert body["total"] == 1
    assert body["items"][0]["name"] == "Waiting"


def test_list_pages_through_the_shops(client):
    for days in (3, 2, 1):
        make_shop(name=f"Shop {days}", days_ago=days)
    params = {"limit": 2, "offset": 2}
    body = client.get(URL, headers=admin_headers(), params=params).json()
    assert body["total"] == 3
    assert [shop["name"] for shop in body["items"]] == ["Shop 1"]


def test_list_rejects_bad_filters(client):
    headers = admin_headers()
    for params in ({"status": "draft"}, {"limit": 101}, {"limit": 0}, {"offset": -1}):
        assert client.get(URL, headers=headers, params=params).status_code == 422


# --- detail --------------------------------------------------------------------


def test_detail_has_the_owner_and_documents(client):
    shop_id = make_shop()
    run_sql(
        """
        insert into shop_documents (shop_id, doc_type, file_name, file_url)
        values (%s, 'trade_licence', 'licence.pdf', 'path/licence.pdf')
        """,
        (shop_id,),
    )
    response = client.get(f"{URL}/{shop_id}", headers=admin_headers())
    assert response.status_code == 200
    shop = response.json()
    assert shop["owner_name"] == "Rupa Akter"
    assert shop["status"] == "pending"
    assert shop["latitude"] == 23.7461
    assert shop["created_at"].endswith("Z")
    assert shop["documents"][0]["file_name"] == "licence.pdf"
    assert shop["documents"][0]["file_url"].startswith("https://files.test/shop-documents/")


def test_detail_of_a_draft_or_unknown_shop_is_not_found(client):
    headers = admin_headers()
    for shop_id in (make_shop("draft"), uuid.uuid4()):
        response = client.get(f"{URL}/{shop_id}", headers=headers)
        assert response.status_code == 404
        assert response.json()["code"] == "shop_not_found"
