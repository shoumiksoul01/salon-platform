import uuid

from .conftest import create_user, run_sql

URL = "/api/v1/shops/me/services"


def body(**overrides):
    return {
        "name": "Hair cut",
        "price_poisha": 30000,
        "duration_minutes": 30,
        "gender_category": "women",
        "image_urls": [],
        **overrides,
    }


def owner_headers():
    return create_user("owner")[1]


def add(client, headers, **overrides):
    response = client.post(URL, headers=headers, json=body(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def upload(client, headers, name="photo.jpg", content=b"jpeg bytes"):
    return client.post(
        f"{URL}/images", headers=headers, files={"file": (name, content, "image/jpeg")}
    )


def patch(client, headers, service_id, changes):
    return client.patch(f"{URL}/{service_id}", headers=headers, json=changes)


# --- who may call it ---------------------------------------------------------


def test_only_owners_may_use_services(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403
        assert client.post(URL, headers=headers, json=body()).status_code == 403
        assert upload(client, headers).status_code == 403
        assert patch(client, headers, uuid.uuid4(), {"is_active": False}).status_code == 403


# --- create and list -----------------------------------------------------------


def test_create_then_list(client):
    headers = owner_headers()
    assert client.get(URL, headers=headers).json()["items"] == []
    first = add(client, headers, name="  Hair cut  ")
    second = add(client, headers, name="Facial")
    assert first["name"] == "Hair cut"
    assert first["is_active"] is True
    assert first["image_urls"] == []
    listed = client.get(URL, headers=headers).json()
    assert listed["total"] == 2
    assert [item["id"] for item in listed["items"]] == [second["id"], first["id"]]


def test_bad_values_are_refused(client):
    headers = owner_headers()
    for bad in (
        {"name": " a "},
        {"price_poisha": 0},
        {"price_poisha": 10.5},
        {"duration_minutes": 4},
        {"duration_minutes": 481},
        {"gender_category": "kids"},
        {"image_urls": ["a", "b", "c", "d"]},
    ):
        assert client.post(URL, headers=headers, json=body(**bad)).status_code == 422, bad
    assert run_sql("select count(*) from services")[0][0] == 0


# --- pictures ------------------------------------------------------------------


def test_an_uploaded_picture_can_be_used(client, storage):
    headers = owner_headers()
    url = upload(client, headers, "My Photo.JPEG").json()["url"]
    assert url.endswith(".jpg") and "/services/" in url
    assert len(storage.files) == 1
    assert add(client, headers, image_urls=[url])["image_urls"] == [url]


def test_bad_pictures_are_refused(client, storage):
    headers = owner_headers()
    assert upload(client, headers, "photo.gif").json()["code"] == "bad_type"
    assert upload(client, headers, content=b"").json()["code"] == "bad_type"
    big = b"x" * (2 * 1024 * 1024 + 1)
    assert upload(client, headers, content=big).json()["code"] == "too_big"
    assert storage.files == {}


def test_outside_and_other_shops_pictures_are_refused(client):
    headers = owner_headers()
    other = upload(client, owner_headers()).json()["url"]
    own = upload(client, headers).json()["url"]
    for urls in (["https://example.com/a.jpg"], [other], [own, own], [own + "?x=1"]):
        response = client.post(URL, headers=headers, json=body(image_urls=urls))
        assert response.status_code == 400
        assert response.json()["code"] == "bad_image"


# --- update --------------------------------------------------------------------


def test_update_changes_only_what_is_sent(client):
    headers = owner_headers()
    service = add(client, headers)
    response = patch(client, headers, service["id"], {"price_poisha": 45000})
    assert response.status_code == 200
    assert response.json() == {**service, "price_poisha": 45000}


def test_deactivate_and_activate(client):
    headers = owner_headers()
    service = add(client, headers)
    for active in (False, True):
        response = patch(client, headers, service["id"], {"is_active": active})
        assert response.json()["is_active"] is active


def test_replacing_pictures_deletes_only_the_removed_files(client, storage):
    headers = owner_headers()
    kept, dropped, new = (upload(client, headers).json()["url"] for _ in range(3))
    service = add(client, headers, image_urls=[kept, dropped])
    response = patch(client, headers, service["id"], {"image_urls": [new, kept]})
    assert response.json()["image_urls"] == [new, kept]
    names = {path.rsplit("/", 1)[-1] for path in storage.files}
    assert names == {kept.rsplit("/", 1)[-1], new.rsplit("/", 1)[-1]}


def test_bad_updates_are_refused(client):
    headers = owner_headers()
    service = add(client, headers)
    for changes in ({"name": None}, {"price_poisha": -1}, {"shop_id": str(uuid.uuid4())}):
        assert patch(client, headers, service["id"], changes).status_code == 422, changes
    assert patch(client, headers, service["id"], {}).json()["code"] == "nothing_to_update"


def test_owners_cannot_see_or_change_other_shops_services(client):
    mine, theirs = owner_headers(), owner_headers()
    service = add(client, mine)
    assert client.get(URL, headers=theirs).json()["items"] == []
    response = patch(client, theirs, service["id"], {"price_poisha": 1})
    assert response.status_code == 404
    assert response.json()["code"] == "service_not_found"
    assert run_sql("select price_poisha from services")[0][0] == 30000
