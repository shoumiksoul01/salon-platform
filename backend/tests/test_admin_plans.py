"""FR-10.3 commission and subscription plans, and giving a shop a plan."""

import uuid

import pytest

from .conftest import create_user, run_sql
from .test_checkout import world

URL = "/api/v1/admin/plans"


@pytest.fixture(autouse=True)
def no_plans(clean_tables):
    """Plans do not hang under auth.users, so the shared clean-up leaves them. Start and end empty."""
    def clear():
        run_sql("update shops set commission_plan_id = null")
        run_sql("delete from commission_plans")

    clear()
    yield
    clear()


def admin():
    return create_user("admin", "Admin")[1]


def commission(name="Standard", percent=10):
    return {"name": name, "plan_type": "commission", "commission_percent": percent, "monthly_fee_poisha": None}


def subscription(name="Silver", fee=99900):
    return {"name": name, "plan_type": "subscription", "commission_percent": None, "monthly_fee_poisha": fee}


def add(client, headers, body):
    response = client.post(URL, json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def audit(action):
    return run_sql("select count(*) from audit_logs where action = %s", (action,))[0][0]


# ---- who may use it ---------------------------------------------------------------------------


def test_only_the_admin_may_manage_plans(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "owner", "staff"):
        headers = create_user(role, "Someone")[1]
        assert client.get(URL, headers=headers).status_code == 403
        assert client.post(URL, json=commission(), headers=headers).status_code == 403
        assert client.put(f"{URL}/{uuid.uuid4()}/active", json={"is_active": False}, headers=headers).status_code == 403
    w = world()
    assert client.put(f"/api/v1/admin/shops/{w['shop']}/plan", json={"plan_id": None}, headers=w["owner"]).status_code == 403


# ---- create and list ---------------------------------------------------------------------------


def test_empty_list_then_create_both_kinds(client):
    headers = admin()
    assert client.get(URL, headers=headers).json() == []
    add(client, headers, commission("  Standard commission  ", 7.5))
    plans = add(client, headers, subscription("Silver monthly", 99900))
    first, second = plans
    assert first["name"] == "Standard commission" and first["plan_type"] == "commission"
    assert first["commission_percent"] == 7.5 and first["monthly_fee_poisha"] is None
    assert second["monthly_fee_poisha"] == 99900 and second["commission_percent"] is None
    assert first["is_active"] and second["is_active"] and first["created_at"].endswith("Z")
    assert client.get(URL, headers=headers).json() == plans
    assert audit("plan.create") == 2


def test_the_value_that_does_not_fit_the_type_is_dropped(client):
    headers = admin()
    body = {**commission("Mixed", 10), "monthly_fee_poisha": 5000}
    [plan] = add(client, headers, body)
    assert plan["monthly_fee_poisha"] is None
    assert run_sql("select monthly_fee_poisha from commission_plans") == [(None,)]


def test_zero_and_hundred_percent_and_a_free_subscription_are_fine(client):
    headers = admin()
    add(client, headers, commission("Free", 0))
    add(client, headers, commission("All", 100))
    plans = add(client, headers, subscription("Gift", 0))
    assert [p["name"] for p in plans] == ["Free", "All", "Gift"]


def test_bad_values_are_refused_and_nothing_is_saved(client):
    headers = admin()
    cases = [
        (commission(percent=100.5), "invalid_value"),
        (commission(percent=-1), "invalid_value"),
        ({**commission(), "commission_percent": None}, "invalid_value"),
        (subscription(fee=-5), "invalid_value"),
        ({**subscription(), "monthly_fee_poisha": None}, "invalid_value"),
        (commission(name="   "), "name_required"),
        (commission(name="x" * 81), "invalid_value"),
    ]
    for body, code in cases:
        response = client.post(URL, json=body, headers=headers)
        assert (response.status_code, response.json()["code"]) == (400, code), body
    assert client.post(URL, json={**commission(), "plan_type": "gift"}, headers=headers).status_code == 422
    assert client.post(URL, json={**subscription(), "monthly_fee_poisha": 1.5}, headers=headers).status_code == 422
    assert client.get(URL, headers=headers).json() == []


def test_a_name_is_unique_whatever_the_letter_case(client):
    headers = admin()
    add(client, headers, commission("Launch offer", 5))
    for name in ("Launch offer", "LAUNCH OFFER", "  launch offer "):
        response = client.post(URL, json=commission(name, 3), headers=headers)
        assert response.status_code == 409 and response.json()["code"] == "name_taken"
    assert len(client.get(URL, headers=headers).json()) == 1


# ---- change ---------------------------------------------------------------------------------------


def test_update_changes_the_name_and_the_value_but_not_the_type(client):
    headers = admin()
    [plan] = add(client, headers, commission("Standard", 10))
    plans = client.put(f"{URL}/{plan['id']}", json=commission("Standard plus", 12.25), headers=headers).json()
    assert plans[0]["name"] == "Standard plus" and plans[0]["commission_percent"] == 12.25
    refused = client.put(f"{URL}/{plan['id']}", json=subscription("Standard plus", 100), headers=headers)
    assert refused.status_code == 400 and refused.json()["code"] == "invalid_value"
    assert client.get(URL, headers=headers).json()[0]["commission_percent"] == 12.25
    assert audit("plan.update") == 1


def test_update_keeps_its_own_name_but_not_another_plans(client):
    headers = admin()
    first, second = add(client, headers, commission("A", 1)) + add(client, headers, commission("B", 2))[1:]
    assert client.put(f"{URL}/{first['id']}", json=commission("a", 3), headers=headers).status_code == 200  # own name, new case
    taken = client.put(f"{URL}/{first['id']}", json=commission("B", 3), headers=headers)
    assert taken.status_code == 409 and taken.json()["code"] == "name_taken"
    assert client.put(f"{URL}/{first['id']}", json=commission("A", 150), headers=headers).json()["code"] == "invalid_value"


def test_unknown_plans_are_404(client):
    headers = admin()
    missing = uuid.uuid4()
    assert client.put(f"{URL}/{missing}", json=commission(), headers=headers).json()["code"] == "plan_not_found"
    assert client.put(f"{URL}/{missing}/active", json={"is_active": False}, headers=headers).status_code == 404
    assert client.put(f"{URL}/not-a-uuid", json=commission(), headers=headers).status_code == 422


def test_switch_a_plan_off_and_on(client):
    headers = admin()
    [plan] = add(client, headers, commission())
    off = client.put(f"{URL}/{plan['id']}/active", json={"is_active": False}, headers=headers).json()
    assert off[0]["is_active"] is False
    client.put(f"{URL}/{plan['id']}/active", json={"is_active": False}, headers=headers)  # again: nothing changes
    on = client.put(f"{URL}/{plan['id']}/active", json={"is_active": True}, headers=headers).json()
    assert on[0]["is_active"] is True
    assert (audit("plan.deactivate"), audit("plan.activate")) == (1, 1)


# ---- giving a shop a plan -----------------------------------------------------------------------


def shop_plan(shop):
    return run_sql("select commission_plan_id from shops where id = %s", (shop,))[0][0]


def test_give_a_shop_a_plan_and_take_it_away(client):
    headers = admin()
    w = world()
    [plan] = add(client, headers, commission())
    url = f"/api/v1/admin/shops/{w['shop']}/plan"
    assert client.put(url, json={"plan_id": plan["id"]}, headers=headers).json() == {"shop_id": str(w["shop"]), "plan_id": plan["id"]}
    assert str(shop_plan(w["shop"])) == plan["id"]
    client.put(url, json={"plan_id": plan["id"]}, headers=headers)  # the same plan again: no new log line
    assert audit("shop.plan_assign") == 1
    assert client.put(url, json={"plan_id": None}, headers=headers).json()["plan_id"] is None
    assert shop_plan(w["shop"]) is None and audit("shop.plan_assign") == 2


def test_only_an_active_known_plan_can_be_given_to_an_existing_shop(client):
    headers = admin()
    w = world()
    [plan] = add(client, headers, commission())
    url = f"/api/v1/admin/shops/{w['shop']}/plan"
    client.put(f"{URL}/{plan['id']}/active", json={"is_active": False}, headers=headers)
    inactive = client.put(url, json={"plan_id": plan["id"]}, headers=headers)
    assert inactive.status_code == 409 and inactive.json()["code"] == "plan_inactive"
    assert client.put(url, json={"plan_id": str(uuid.uuid4())}, headers=headers).json()["code"] == "plan_not_found"
    assert client.put(f"/api/v1/admin/shops/{uuid.uuid4()}/plan", json={"plan_id": None}, headers=headers).json()["code"] == "shop_not_found"
    draft = world(status="draft")
    assert client.put(f"/api/v1/admin/shops/{draft['shop']}/plan", json={"plan_id": None}, headers=headers).status_code == 404
    assert shop_plan(w["shop"]) is None


def test_a_plan_in_use_can_still_be_switched_off(client):
    headers = admin()
    w = world()
    [plan] = add(client, headers, commission())
    client.put(f"/api/v1/admin/shops/{w['shop']}/plan", json={"plan_id": plan["id"]}, headers=headers)
    assert client.put(f"{URL}/{plan['id']}/active", json={"is_active": False}, headers=headers).status_code == 200
    assert str(shop_plan(w["shop"])) == plan["id"]  # the shop keeps it; no new shop can be given it
