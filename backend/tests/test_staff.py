import uuid
from datetime import datetime, timedelta, timezone

from app.routers import staff as staff_router

from .conftest import create_user, run_sql

URL = "/api/v1/shops/me/staff"


def make_shop(owner_id, name="Glow Salon"):
    return run_sql(
        "insert into shops (owner_id, name, phone) values (%s, %s, '01711111111') returning id",
        (owner_id, name),
    )[0][0]


def make_service(shop_id, name="Haircut"):
    return run_sql(
        "insert into services (shop_id, name, price_poisha, duration_minutes) "
        "values (%s, %s, 50000, 30) returning id",
        (shop_id, name),
    )[0][0]


def owner_with_shop():
    owner_id, headers = create_user("owner")
    shop_id = make_shop(owner_id)
    return owner_id, shop_id, headers


def staff_body(service_ids, **overrides):
    return {
        "full_name": "Rina Akter",
        "phone": "01712345678",
        "email": "Rina@Example.com",
        "role_title": "Stylist",
        "service_ids": [str(s) for s in service_ids],
        **overrides,
    }


def add_staff(client, headers, service_ids, **overrides):
    response = client.post(URL, headers=headers, json=staff_body(service_ids, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


# --- access -----------------------------------------------------------------------


def test_owner_only(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403


def test_owner_without_shop_gets_404(client):
    _, headers = create_user("owner")
    response = client.get(URL, headers=headers)
    assert response.status_code == 404
    assert response.json()["code"] == "shop_not_found"


def test_empty_list(client):
    _, _, headers = owner_with_shop()
    assert client.get(URL, headers=headers).json() == []


# --- create -----------------------------------------------------------------------


def test_create_staff_makes_a_staff_login(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    created = add_staff(client, headers, [service])

    assert created["full_name"] == "Rina Akter"
    assert created["email"] == "rina@example.com"  # lower case
    assert created["service_ids"] == [str(service)]
    assert created["is_active"] is True
    assert created["upcoming_count"] == 0

    login_id = uuid.UUID(created["user_id"])
    assert auth_admin.users[login_id] == "rina@example.com"
    assert auth_admin.sent == ["rina@example.com"]  # the set-password email
    assert run_sql("select role from public.profiles where id = %s", (login_id,))[0][0] == "staff"
    assert client.get(URL, headers=headers).json()[0]["id"] == created["id"]


def test_new_staff_gets_default_hours(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    rows = run_sql(
        "select day_of_week, to_char(opens_at, 'HH24:MI'), is_closed from staff_hours "
        "where staff_id = %s order by day_of_week",
        (created["id"],),
    )
    assert [r[0] for r in rows] == list(range(7))
    assert rows[0][1] == "10:00"
    assert [r[0] for r in rows if r[2]] == [5]  # closed on Friday


def test_phone_is_normalised(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)], phone="+880 1712-345678")
    assert created["phone"] == "01712345678"


def test_phone_taken_creates_no_login(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    add_staff(client, headers, [service])
    response = client.post(
        URL, headers=headers, json=staff_body([service], email="other@example.com")
    )
    assert response.status_code == 409
    assert response.json()["code"] == "phone_taken"
    assert len(auth_admin.users) == 1


def test_email_taken(client):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    add_staff(client, headers, [service])
    response = client.post(URL, headers=headers, json=staff_body([service], phone="01812345678"))
    assert response.status_code == 409
    assert response.json()["code"] == "email_taken"


def test_login_is_removed_when_saving_fails(client, auth_admin, monkeypatch):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    add_staff(client, headers, [service])
    # Two requests at the same moment: the early check passes, the database refuses.
    monkeypatch.setattr(staff_router, "_check_phone_free", lambda *args: None)
    response = client.post(
        URL, headers=headers, json=staff_body([service], email="late@example.com")
    )
    assert response.status_code == 409
    assert response.json()["code"] == "phone_taken"
    assert len(auth_admin.deleted) == 1
    assert "late@example.com" not in auth_admin.users.values()
    assert run_sql("select count(*) from auth.users where email = 'late@example.com'")[0][0] == 0


def test_account_exists_even_if_the_email_cannot_be_sent(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    auth_admin.link_works = False
    response = client.post(URL, headers=headers, json=staff_body([make_service(shop_id)]))
    assert response.status_code == 201


def test_services_of_another_shop_are_refused(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    other_owner, _ = create_user("owner")
    foreign = make_service(make_shop(other_owner, "Other"))
    response = client.post(URL, headers=headers, json=staff_body([foreign]))
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_services"
    assert auth_admin.users == {}


def test_bad_input_is_refused(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    service = str(make_service(shop_id))
    bad = [
        {"full_name": "R"},
        {"full_name": "x" * 61},
        {"phone": "12345"},
        {"phone": "01012345678"},
        {"email": "not-an-email"},
        {"email": ""},
        {"role_title": ""},
        {"service_ids": []},
        {"service_ids": ["not-a-uuid"]},
        {"is_active": True},  # unknown field
    ]
    for override in bad:
        body = {**staff_body([service]), **override}
        assert client.post(URL, headers=headers, json=body).status_code == 422, override
    assert auth_admin.users == {}


# --- update and active ------------------------------------------------------------


def test_update_staff(client):
    _, shop_id, headers = owner_with_shop()
    first, second = make_service(shop_id), make_service(shop_id, "Facial")
    created = add_staff(client, headers, [first])
    body = {
        "full_name": "Rina A.",
        "phone": "01912345678",
        "role_title": "Senior stylist",
        "service_ids": [str(second)],
    }
    response = client.put(f"{URL}/{created['id']}", headers=headers, json=body)
    assert response.status_code == 200
    data = response.json()
    assert (data["full_name"], data["phone"], data["role_title"]) == (
        "Rina A.",
        "01912345678",
        "Senior stylist",
    )
    assert data["service_ids"] == [str(second)]
    assert data["email"] == "rina@example.com"  # unchanged
    profile = run_sql(
        "select full_name, phone from public.profiles where id = %s", (created["user_id"],)
    )[0]
    assert profile == ("Rina A.", "01912345678")


def test_update_cannot_change_the_email(client):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    created = add_staff(client, headers, [service])
    body = {
        "full_name": "Rina",
        "phone": "01712345678",
        "role_title": "Stylist",
        "service_ids": [str(service)],
        "email": "new@example.com",
    }
    assert client.put(f"{URL}/{created['id']}", headers=headers, json=body).status_code == 422


def test_update_phone_taken(client):
    _, shop_id, headers = owner_with_shop()
    service = make_service(shop_id)
    add_staff(client, headers, [service])
    second = add_staff(client, headers, [service], phone="01812345678", email="b@example.com")
    body = {
        "full_name": "Bina",
        "phone": "01712345678",
        "role_title": "Barber",
        "service_ids": [str(service)],
    }
    response = client.put(f"{URL}/{second['id']}", headers=headers, json=body)
    assert response.status_code == 409
    assert response.json()["code"] == "phone_taken"


def test_other_shops_staff_is_404(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    _, _, other_headers = owner_with_shop()
    assert client.get(f"{URL}/{created['id']}/availability", headers=other_headers).status_code == 404
    body = {"full_name": "Hacker", "phone": "01712345678", "role_title": "X1", "service_ids": []}
    assert client.put(f"{URL}/{created['id']}", headers=other_headers, json=body).status_code in (
        404,
        422,
    )
    response = client.put(
        f"{URL}/{created['id']}/active", headers=other_headers, json={"is_active": False}
    )
    assert response.status_code == 404
    assert client.get(URL, headers=other_headers).json() == []


def test_deactivate_and_activate(client, auth_admin):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    login_id = uuid.UUID(created["user_id"])

    off = client.put(f"{URL}/{created['id']}/active", headers=headers, json={"is_active": False})
    assert off.status_code == 200 and off.json()["is_active"] is False
    assert auth_admin.banned[login_id] is True

    on = client.put(f"{URL}/{created['id']}/active", headers=headers, json={"is_active": True})
    assert on.json()["is_active"] is True
    assert auth_admin.banned[login_id] is False


def test_upcoming_count_counts_only_future_open_bookings(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    customer_id, _ = create_user("customer")
    now = datetime.now(timezone.utc)

    def book(start, status):
        run_sql(
            "insert into bookings (shop_id, customer_id, staff_id, starts_at, ends_at, status, "
            "subtotal_poisha, total_poisha, payment_method) "
            "values (%s, %s, %s, %s, %s, %s, 1000, 1000, 'pay_at_shop')",
            (shop_id, customer_id, created["id"], start, start + timedelta(minutes=30), status),
        )

    book(now + timedelta(days=1), "confirmed")
    book(now + timedelta(days=2), "pending")
    book(now + timedelta(days=3), "cancelled")
    book(now - timedelta(days=1), "completed")
    assert client.get(URL, headers=headers).json()[0]["upcoming_count"] == 2


# --- availability -----------------------------------------------------------------


def schedule_body(**overrides):
    body = {
        "hours": [
            {"day_of_week": d, "opens_at": "09:00", "closes_at": "18:00", "is_closed": d == 5}
            for d in range(7)
        ],
        "breaks": [
            {"id": "tmp-1", "day_of_week": None, "starts_at": "13:00", "ends_at": "14:00", "label": "Lunch"}
        ],
        "time_off": [
            {
                "id": "tmp-2",
                "starts_at": "2026-12-20T00:00:00Z",
                "ends_at": "2026-12-22T00:00:00Z",
                "reason": "Holiday",
            }
        ],
    }
    return {**body, **overrides}


def test_availability_defaults_then_save_roundtrip(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    url = f"{URL}/{created['id']}"

    first = client.get(f"{url}/availability", headers=headers)
    assert first.status_code == 200
    assert first.json()["member"]["id"] == created["id"]
    assert len(first.json()["schedule"]["hours"]) == 7
    assert first.json()["schedule"]["breaks"] == []

    saved = client.put(f"{url}/schedule", headers=headers, json=schedule_body())
    assert saved.status_code == 200, saved.text
    data = saved.json()
    assert data["hours"][0] == {
        "day_of_week": 0,
        "opens_at": "09:00",
        "closes_at": "18:00",
        "is_closed": False,
    }
    assert data["hours"][5]["is_closed"] is True
    assert data["breaks"][0]["label"] == "Lunch"
    assert data["breaks"][0]["day_of_week"] is None
    assert data["breaks"][0]["id"] != "tmp-1"  # the server makes its own ids
    assert data["time_off"][0]["reason"] == "Holiday"
    assert client.get(f"{url}/availability", headers=headers).json()["schedule"] == data

    # Saving again replaces everything.
    again = client.put(f"{url}/schedule", headers=headers, json=schedule_body(breaks=[], time_off=[]))
    assert again.json()["breaks"] == [] and again.json()["time_off"] == []


def test_bad_schedules_are_refused(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    url = f"{URL}/{created['id']}/schedule"
    hours = schedule_body()["hours"]
    bad = [
        schedule_body(hours=hours[:6]),  # a day is missing
        schedule_body(hours=hours[:6] + [{**hours[0]}]),  # day 0 twice
        schedule_body(hours=[{**hours[0], "opens_at": "18:00", "closes_at": "09:00"}] + hours[1:]),
        schedule_body(hours=[{**hours[0], "opens_at": "9am"}] + hours[1:]),
        schedule_body(breaks=[{"day_of_week": 9, "starts_at": "13:00", "ends_at": "14:00", "label": "x"}]),
        schedule_body(breaks=[{"day_of_week": 1, "starts_at": "14:00", "ends_at": "13:00", "label": "x"}]),
        schedule_body(time_off=[{"starts_at": "2026-12-20T00:00:00", "ends_at": "2026-12-22T00:00:00Z", "reason": "x"}]),
        schedule_body(time_off=[{"starts_at": "2026-12-22T00:00:00Z", "ends_at": "2026-12-20T00:00:00Z", "reason": "x"}]),
    ]
    for body in bad:
        assert client.put(url, headers=headers, json=body).status_code == 422, body
    # nothing was changed by the refused requests
    schedule = client.get(f"{URL}/{created['id']}/availability", headers=headers).json()["schedule"]
    assert schedule["hours"][0]["opens_at"] == "10:00"


def test_closed_day_may_have_any_times(client):
    _, shop_id, headers = owner_with_shop()
    created = add_staff(client, headers, [make_service(shop_id)])
    hours = schedule_body()["hours"]
    hours[3] = {"day_of_week": 3, "opens_at": "00:00", "closes_at": "00:00", "is_closed": True}
    response = client.put(
        f"{URL}/{created['id']}/schedule", headers=headers, json=schedule_body(hours=hours)
    )
    assert response.status_code == 200, response.text
