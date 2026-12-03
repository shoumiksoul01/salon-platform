"""FR-06.1 the live queue (owner and staff) and FR-06.2 the waiting times."""

import uuid
from datetime import UTC, datetime, timedelta

from app.booking_rules import dhaka_day_bounds
from app.queue_rules import Serving, Waiting, estimate_waits, round_up

from .conftest import create_user, run_sql
from .test_booking_progress import add_booking, row as booking_row, staff_login
from .test_checkout import add_staff, world

URL = "/api/v1/shops/me/queue"
STAFF_URL = "/api/v1/staff/me/queue"


def get(client, w):
    return client.get(URL, headers=w["owner"])


def walk_in(client, w, name="Karim", staff=None, services=None):
    body = {
        "customer_name": name,
        "service_ids": [str(s) for s in (services or [w["service"]])],
        "staff_id": str(staff) if staff else None,
    }
    return client.post(f"{URL}/walk-ins", json=body, headers=w["owner"])


def move(client, w, entry, action):
    return client.post(f"{URL}/{entry}/{action}", headers=w["owner"])


def todays_early_booking(w, **kwargs):
    """A confirmed booking early today (Dhaka), so it is always on today's list."""
    now = datetime.now(UTC)
    return add_booking(w, starts_in=dhaka_day_bounds(now)[0] + timedelta(minutes=1) - now, **kwargs)


# ---- FR-06.2 the rule itself (no database) --------------------------------------------------


def test_round_up_to_five_minutes():
    assert [round_up(x) for x in (0, 0.1, 5, 5.01, 29.9, 30)] == [0, 5, 5, 10, 30, 30]


def test_one_staff_member_serves_one_person_at_a_time():
    staff = [uuid.uuid4()]
    first, second = Waiting(uuid.uuid4(), 30), Waiting(uuid.uuid4(), 45)
    waits, next_wait = estimate_waits(staff, [Serving(staff[0], 12)], [first, second])
    assert waits == {first.id: 15, second.id: 45}  # 12 -> 15 rounded; then 12 + 30 = 42 -> 45
    assert next_wait == 90  # a person who joins now comes after both: 12 + 30 + 45 = 87 -> 90


def test_a_free_staff_member_takes_the_next_person_and_a_requested_one_waits_for_theirs():
    a, b = uuid.uuid4(), uuid.uuid4()
    asks_for_a = Waiting(uuid.uuid4(), 30, staff_id=a)
    anyone = Waiting(uuid.uuid4(), 30)
    waits, next_wait = estimate_waits([a, b], [Serving(a, 20)], [asks_for_a, anyone])
    assert waits == {asks_for_a.id: 20, anyone.id: 0}  # b is free for "anyone"
    assert next_wait == 30  # a is free at 20 + 30 = 50, b at 30


def test_only_staff_who_do_the_services_are_considered():
    a, b = uuid.uuid4(), uuid.uuid4()
    person = Waiting(uuid.uuid4(), 30, able_staff={b})
    waits, _ = estimate_waits([a, b], [Serving(b, 10)], [person])
    assert waits == {person.id: 10}


def test_a_person_with_no_chosen_staff_member_takes_the_one_free_first_and_overrun_counts_zero():
    a, b = uuid.uuid4(), uuid.uuid4()
    _, next_wait = estimate_waits([a, b], [Serving(None, 20), Serving(a, -5)], [])
    assert next_wait == 0  # the unassigned person took a (the first of two equally free), b is free


def test_a_shop_with_no_staff_rows_still_gets_one_desk():
    person = Waiting(uuid.uuid4(), 30)
    waits, next_wait = estimate_waits([], [], [person])
    assert waits == {person.id: 0} and next_wait == 30


# ---- who may use it ----------------------------------------------------------------------------


def test_only_owners_may_use_the_owner_queue(client):
    w = world()
    assert client.get(URL).status_code == 401
    _, customer = create_user("customer", "Mina")
    assert client.get(URL, headers=customer).status_code == 403
    assert client.get(STAFF_URL, headers=w["owner"]).status_code == 403


def test_owner_without_a_shop_gets_404(client):
    _, owner = create_user("owner", "No Shop")
    assert client.get(URL, headers=owner).status_code == 404


# ---- FR-06.1 walk-ins ----------------------------------------------------------------------


def test_empty_queue(client):
    w = world()
    data = get(client, w).json()
    assert data["entries"] == [] and data["finished_today"] == 0
    assert data["new_customer_wait_minutes"] == 0 and data["expected"] == []


def test_walk_ins_join_in_order_with_positions_and_waits(client):
    w = world()
    first = walk_in(client, w, "Karim").json()["entries"][0]
    assert first["is_walk_in"] and first["booking_id"] is None and first["customer_id"] is None
    assert first["status"] == "waiting" and first["position"] == 1 and first["estimated_wait_minutes"] == 0
    assert first["service_ids"] == [str(w["service"])]

    data = walk_in(client, w, "Salma").json()
    assert [e["customer_name"] for e in data["entries"]] == ["Karim", "Salma"]
    assert [e["position"] for e in data["entries"]] == [1, 2]
    # Rina is free for the first person; the second one waits for the first service (30 minutes).
    assert [e["estimated_wait_minutes"] for e in data["entries"]] == [0, 30]
    assert data["new_customer_wait_minutes"] == 60


def test_two_staff_members_share_the_waiting_people(client):
    w = world()
    add_staff(w["shop"], name="Zara Khan", phone="01798765432", services=[w["service"]])
    for name in ("A", "B", "C"):
        data = walk_in(client, w, name).json()
    assert [e["estimated_wait_minutes"] for e in data["entries"]] == [0, 0, 30]


def test_a_walk_in_can_ask_for_one_staff_member(client):
    w = world()
    zara = add_staff(w["shop"], name="Zara Khan", phone="01798765432", services=[w["service"]])
    data = walk_in(client, w, "A", staff=zara).json()
    assert data["entries"][0]["staff_id"] == str(zara)
    assert walk_in(client, w, "B", staff=zara).json()["entries"][1]["estimated_wait_minutes"] == 30


def test_walk_in_input_is_checked(client):
    w = world()
    assert walk_in(client, w, "   ").status_code == 422
    assert walk_in(client, w, "x" * 81).status_code == 422
    assert client.post(f"{URL}/walk-ins", json={"customer_name": "A", "service_ids": []}, headers=w["owner"]).status_code == 422
    assert walk_in(client, w, services=[uuid.uuid4()]).json()["code"] == "unknown_service"
    other = world()  # another shop's service
    assert walk_in(client, w, services=[other["service"]]).json()["code"] == "unknown_service"
    assert walk_in(client, w, staff=uuid.uuid4()).json()["code"] == "staff_not_found"
    cannot = add_staff(w["shop"], name="Nila", phone="01711112222", services=[])
    assert walk_in(client, w, staff=cannot).json()["code"] == "staff_cannot_do"
    assert get(client, w).json()["entries"] == []  # nothing was added by the refused calls


def test_inactive_service_is_refused(client):
    w = world()
    run_sql("update services set is_active = false where id = %s", (w["service"],))
    assert walk_in(client, w).json()["code"] == "unknown_service"


# ---- FR-06.1 booked customers ------------------------------------------------------------------


def test_todays_confirmed_booking_is_expected_until_it_is_checked_in(client):
    w = world()
    booking = todays_early_booking(w)
    expected = get(client, w).json()["expected"]
    assert [b["id"] for b in expected] == [str(booking)] and "arrive" in expected[0]["actions"]

    data = client.post(f"{URL}/check-in", json={"booking_id": str(booking)}, headers=w["owner"]).json()
    assert data["expected"] == []
    entry = data["entries"][0]
    assert entry["booking_id"] == str(booking) and entry["is_walk_in"] is False
    assert entry["customer_name"] == "Mina" and entry["staff_id"] == str(w["staff"])
    assert entry["service_ids"] == [] or entry["status"] == "waiting"
    assert booking_row(booking)[0] == "arrived"


def test_check_in_copies_the_booked_services(client):
    w = world()
    booking = todays_early_booking(w)
    run_sql(
        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) values (%s, %s, 50000, 30)",
        (booking, w["service"]),
    )
    data = client.post(f"{URL}/check-in", json={"booking_id": str(booking)}, headers=w["owner"]).json()
    assert data["entries"][0]["service_ids"] == [str(w["service"])]


def test_check_in_is_refused_twice_or_for_the_wrong_booking(client):
    w = world()
    booking = todays_early_booking(w)
    body = {"booking_id": str(booking)}
    assert client.post(f"{URL}/check-in", json=body, headers=w["owner"]).status_code == 200
    again = client.post(f"{URL}/check-in", json=body, headers=w["owner"])
    assert again.status_code == 409 and again.json()["code"] == "already_in_queue"

    pending = add_booking(w, status="pending")
    assert client.post(f"{URL}/check-in", json={"booking_id": str(pending)}, headers=w["owner"]).json()["code"] == "invalid_status"
    assert booking_row(pending)[0] == "pending"

    other = world()
    foreign = add_booking(other)
    missing = client.post(f"{URL}/check-in", json={"booking_id": str(foreign)}, headers=w["owner"])
    assert missing.status_code == 404 and missing.json()["code"] == "booking_not_found"
    far = add_booking(w, starts_in=timedelta(days=3))
    assert client.post(f"{URL}/check-in", json={"booking_id": str(far)}, headers=w["owner"]).json()["code"] == "invalid_status"


def test_a_booked_customer_moves_the_booking_with_the_queue(client):
    w = world()
    booking = todays_early_booking(w)
    entry = client.post(f"{URL}/check-in", json={"booking_id": str(booking)}, headers=w["owner"]).json()["entries"][0]["id"]
    data = move(client, w, entry, "start").json()
    assert data["entries"][0]["status"] == "in_service" and data["entries"][0]["position"] is None
    assert booking_row(booking)[0] == "in_service"
    data = move(client, w, entry, "finish").json()
    assert data["entries"] == [] and data["finished_today"] == 1
    # Pay at shop: what was unpaid is collected, as when the visit is completed by hand.
    assert booking_row(booking)[:3] == ("completed", 50000, "paid")
    assert run_sql("select method, amount_poisha from payments") == [("pay_at_shop", 50000)]


def test_leaving_the_queue_does_not_change_the_booking(client):
    w = world()
    booking = todays_early_booking(w)
    entry = client.post(f"{URL}/check-in", json={"booking_id": str(booking)}, headers=w["owner"]).json()["entries"][0]["id"]
    assert move(client, w, entry, "remove").json()["entries"] == []
    assert booking_row(booking)[0] == "arrived"


# ---- moving one person ------------------------------------------------------------------------------


def test_start_finish_and_remove_a_walk_in(client):
    w = world()
    first = walk_in(client, w, "Karim").json()["entries"][0]["id"]
    second = walk_in(client, w, "Salma").json()["entries"][1]["id"]

    data = move(client, w, first, "start").json()
    assert [(e["customer_name"], e["status"]) for e in data["entries"]] == [("Karim", "in_service"), ("Salma", "waiting")]
    assert data["entries"][1]["position"] == 1
    # Karim has just sat down, so Salma waits about his whole service (30 minutes) and the next one longer.
    assert data["entries"][1]["estimated_wait_minutes"] == 30
    assert data["new_customer_wait_minutes"] == 60

    data = move(client, w, first, "finish").json()
    assert [e["customer_name"] for e in data["entries"]] == ["Salma"] and data["finished_today"] == 1
    assert data["entries"][0]["estimated_wait_minutes"] == 0

    data = move(client, w, second, "remove").json()
    assert data["entries"] == [] and data["finished_today"] == 1
    assert run_sql("select status from queue_entries where customer_name = 'Salma'") == [("cancelled",)]


def test_steps_cannot_be_skipped_or_repeated(client):
    w = world()
    entry = walk_in(client, w).json()["entries"][0]["id"]
    for action in ("finish",):
        assert move(client, w, entry, action).json()["code"] == "invalid_status"
    assert move(client, w, entry, "start").status_code == 200
    assert move(client, w, entry, "start").json()["code"] == "invalid_status"
    assert move(client, w, entry, "remove").json()["code"] == "invalid_status"  # being served
    assert move(client, w, entry, "finish").status_code == 200
    assert move(client, w, entry, "finish").json()["code"] == "invalid_status"
    assert move(client, w, entry, "dance").status_code == 422


def test_a_staff_member_serves_one_person_at_a_time(client):
    w = world()
    zara = add_staff(w["shop"], name="Zara Khan", phone="01798765432", services=[w["service"]])
    a = walk_in(client, w, "A", staff=w["staff"]).json()["entries"][0]["id"]
    b = walk_in(client, w, "B", staff=w["staff"]).json()["entries"][1]["id"]
    c = walk_in(client, w, "C", staff=zara).json()["entries"][2]["id"]
    assert move(client, w, a, "start").status_code == 200
    busy = move(client, w, b, "start")
    assert busy.status_code == 409 and busy.json()["code"] == "staff_busy"
    assert move(client, w, c, "start").status_code == 200  # Zara is free


def test_unknown_or_foreign_entries_are_404(client):
    w = world()
    other = world()
    foreign = walk_in(client, other, "Theirs").json()["entries"][0]["id"]
    for entry in (uuid.uuid4(), foreign):
        response = move(client, w, entry, "start")
        assert response.status_code == 404 and response.json()["code"] == "entry_not_found"
    assert run_sql("select status from queue_entries where id = %s", (foreign,)) == [("waiting",)]


def test_yesterdays_finished_people_are_not_counted(client):
    w = world()
    entry = walk_in(client, w).json()["entries"][0]["id"]
    move(client, w, entry, "start")
    move(client, w, entry, "finish")
    run_sql("update queue_entries set finished_at = now() - interval '2 days' where id = %s", (entry,))
    assert get(client, w).json()["finished_today"] == 0


def test_the_dashboard_counts_the_people_waiting(client):
    w = world()
    walk_in(client, w, "A")
    walk_in(client, w, "B")
    assert client.get("/api/v1/shops/me/dashboard", headers=w["owner"]).json()["waiting_count"] == 2


# ---- staff ------------------------------------------------------------------------------------------


def test_staff_see_their_own_people_and_the_ones_nobody_was_chosen_for(client):
    w = world()
    zara = add_staff(w["shop"], name="Zara Khan", phone="01798765432", services=[w["service"]])
    headers = staff_login(w)
    walk_in(client, w, "For anyone")
    walk_in(client, w, "For Rina", staff=w["staff"])
    walk_in(client, w, "For Zara", staff=zara)
    data = client.get(STAFF_URL, headers=headers).json()
    assert data["staff_id"] == str(w["staff"]) and data["staff_name"] == "Rina Akter"
    assert [e["customer_name"] for e in data["entries"]] == ["For anyone", "For Rina"]
    assert data["entries"][0]["service_names"] == ["Haircut"]
    # The positions are the shop's: Zara's person is third in the queue.
    assert [e["position"] for e in data["entries"]] == [1, 2]


def test_staff_start_and_finish_their_person(client):
    w = world()
    headers = staff_login(w)
    entry = walk_in(client, w, "Karim").json()["entries"][0]["id"]
    data = client.post(f"{STAFF_URL}/{entry}/start", headers=headers).json()
    assert data["entries"][0]["status"] == "in_service" and data["entries"][0]["staff_id"] == str(w["staff"])
    assert client.post(f"{STAFF_URL}/{entry}/finish", headers=headers).json()["entries"] == []
    assert run_sql("select status, staff_id from queue_entries") == [("completed", w["staff"])]


def test_staff_cannot_touch_a_colleagues_person_remove_or_use_the_owner_routes(client):
    w = world()
    zara = add_staff(w["shop"], name="Zara Khan", phone="01798765432", services=[w["service"]])
    headers = staff_login(w)
    theirs = walk_in(client, w, "For Zara", staff=zara).json()["entries"][0]["id"]
    assert client.post(f"{STAFF_URL}/{theirs}/start", headers=headers).status_code == 404
    assert client.post(f"{STAFF_URL}/{theirs}/remove", headers=headers).status_code == 422
    assert client.get(URL, headers=headers).status_code == 403
    assert move(client, w, theirs, "start").status_code == 200  # the owner still can


def test_staff_routes_need_a_linked_active_staff_login(client):
    w = world()
    _, unlinked = create_user("staff", "Nobody")
    assert client.get(STAFF_URL, headers=unlinked).json()["code"] == "staff_not_found"
    headers = staff_login(w)
    run_sql("update staff set is_active = false where id = %s", (w["staff"],))
    assert client.get(STAFF_URL, headers=headers).status_code == 403
