import uuid
from datetime import UTC, datetime, timedelta

from .conftest import create_user, run_sql

URL = "/api/v1/shops/me/offers"
SERVICES_URL = "/api/v1/shops/me/services"


def at(days):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


def owner_with_services(client, *prices):
    _, headers = create_user("owner")
    ids = []
    for price in prices or (30000, 50000):
        response = client.post(
            SERVICES_URL,
            headers=headers,
            json={
                "name": "Service",
                "price_poisha": price,
                "duration_minutes": 30,
                "gender_category": "unisex",
            },
        )
        ids.append(response.json()["id"])
    return headers, ids


def body(service_ids, **overrides):
    return {
        "title": "Winter offer",
        "offer_type": "percentage",
        "discount_percent": 20,
        "discount_poisha": None,
        "starts_at": at(-1),
        "ends_at": at(7),
        "service_ids": service_ids,
        **overrides,
    }


def money(service_ids, amount, offer_type="fixed"):
    return body(service_ids, offer_type=offer_type, discount_percent=None, discount_poisha=amount)


def add(client, headers, data):
    response = client.post(URL, headers=headers, json=data)
    assert response.status_code == 201, response.text
    return response.json()


def test_only_owners_may_use_offers(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403
        assert client.post(f"{URL}/{uuid.uuid4()}/end", headers=headers).status_code == 403


def test_create_then_list(client):
    headers, ids = owner_with_services(client)
    offer = add(client, headers, body(ids))
    assert offer["is_active"] is True
    assert sorted(offer["service_ids"]) == sorted(ids)
    assert offer["starts_at"].endswith("Z")
    assert client.get(URL, headers=headers).json() == {
        "items": [offer],
        "total": 1,
        "limit": 20,
        "offset": 0,
    }


def test_bad_values_are_refused(client):
    headers, ids = owner_with_services(client)
    for bad in (
        {"title": "a"},
        {"discount_percent": 91},
        {"discount_percent": None},
        {"discount_poisha": 100},
        {"ends_at": at(-2)},
        {"starts_at": "2026-12-01T10:00:00"},  # no time zone
        {"service_ids": []},
        {"service_ids": [ids[0], ids[0]]},
        {"offer_type": "combo", "service_ids": [ids[0]]},
    ):
        response = client.post(URL, headers=headers, json={**body(ids), **bad})
        assert response.status_code == 422, bad
    assert run_sql("select count(*) from offers")[0][0] == 0


def test_a_new_offer_cannot_already_be_over(client):
    headers, ids = owner_with_services(client)
    response = client.post(
        URL, headers=headers, json=body(ids, starts_at=at(-5), ends_at=at(-1))
    )
    assert response.json()["code"] == "end_in_past"


def test_the_discount_stays_below_the_price(client):
    headers, ids = owner_with_services(client, 30000, 50000)
    too_big = client.post(URL, headers=headers, json=money(ids, 30000))
    assert too_big.json()["code"] == "discount_too_big"
    add(client, headers, money(ids, 29999))
    add(client, headers, money(ids, 79999, "combo"))
    response = client.post(URL, headers=headers, json=money(ids, 80000, "combo"))
    assert response.json()["code"] == "discount_too_big"


def test_other_shops_services_and_offers_are_out_of_reach(client):
    mine, my_ids = owner_with_services(client)
    theirs, their_ids = owner_with_services(client)
    response = client.post(URL, headers=mine, json=body([my_ids[0], their_ids[0]]))
    assert response.json()["code"] == "unknown_service"
    offer = add(client, mine, body(my_ids))
    assert client.get(URL, headers=theirs).json()["items"] == []
    changed = client.patch(f"{URL}/{offer['id']}", headers=theirs, json=body(their_ids))
    assert changed.status_code == 404
    assert client.post(f"{URL}/{offer['id']}/end", headers=theirs).status_code == 404


def test_update_replaces_the_fields_and_services(client):
    headers, ids = owner_with_services(client)
    offer = add(client, headers, body(ids))
    response = client.patch(
        f"{URL}/{offer['id']}", headers=headers, json=money([ids[1]], 10000)
    )
    assert response.status_code == 200
    updated = response.json()
    assert updated["offer_type"] == "fixed"
    assert updated["discount_percent"] is None
    assert updated["service_ids"] == [ids[1]]


def test_ending_a_running_offer_sets_its_end_to_now(client):
    headers, ids = owner_with_services(client)
    offer = add(client, headers, body(ids))
    ended = client.post(f"{URL}/{offer['id']}/end", headers=headers).json()
    assert ended["is_active"] is False
    assert datetime.fromisoformat(ended["ends_at"]) <= datetime.now(UTC)


def test_ending_a_scheduled_offer_keeps_its_dates(client):
    headers, ids = owner_with_services(client)
    offer = add(client, headers, body(ids, starts_at=at(3), ends_at=at(7)))
    ended = client.post(f"{URL}/{offer['id']}/end", headers=headers).json()
    assert ended["is_active"] is False
    assert ended["ends_at"] == offer["ends_at"]


def test_an_ended_offer_comes_back_only_with_a_new_end(client):
    headers, ids = owner_with_services(client)
    data = body(ids, starts_at=at(3), ends_at=at(7))
    offer = add(client, headers, data)
    client.post(f"{URL}/{offer['id']}/end", headers=headers)
    renamed = client.patch(
        f"{URL}/{offer['id']}", headers=headers, json={**data, "title": "Renamed"}
    )
    assert renamed.json()["is_active"] is False
    extended = client.patch(
        f"{URL}/{offer['id']}", headers=headers, json={**data, "ends_at": at(10)}
    )
    assert extended.json()["is_active"] is True
