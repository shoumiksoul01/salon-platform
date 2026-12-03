"""FR-10.2 Admin moderation of reported reviews and complaints."""

from datetime import UTC, datetime, timedelta

from .conftest import create_user, run_sql
from .test_booking_changes import add_booking
from .test_checkout import world

URL = "/api/v1/admin/moderation"


def admin():
    return create_user("admin", "Platform Admin")[1]


def reviewed(rating=2, comment="Too slow"):
    """A shop world with one completed booking and its review. Returns (w, customer, review)."""
    w = world()
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, status="completed")
    review = run_sql(
        "insert into reviews (shop_id, booking_id, customer_id, rating, comment) "
        "values (%s, %s, %s, %s, %s) returning id",
        (w["shop"], booking, customer, rating, comment),
    )[0][0]
    run_sql("update shops set rating_average = %s, review_count = 1 where id = %s", (rating, w["shop"]))
    return w, customer, review, booking, headers


def report(client, w, review, reason="Unfair"):
    return client.post(f"/api/v1/shops/me/reviews/{review}/report", json={"reason": reason}, headers=w["owner"])


def handle_report(client, report_id, decision, headers):
    return client.post(f"{URL}/reports/{report_id}/handle", json={"decision": decision}, headers=headers)


def handle_complaint(client, complaint_id, decision, headers, resolution=""):
    return client.post(
        f"{URL}/complaints/{complaint_id}/handle",
        json={"decision": decision, "resolution": resolution}, headers=headers,
    )


# --- access ---------------------------------------------------------------------------


def test_only_the_admin_can_use_it(client):
    assert client.get(URL).status_code == 401
    for role in ("customer", "owner", "staff"):
        _, headers = create_user(role)
        assert client.get(URL, headers=headers).status_code == 403
        assert handle_report(client, "00000000-0000-4000-8000-000000000001", "keep", headers).status_code == 403


def test_empty_moderation(client):
    assert client.get(URL, headers=admin()).json() == {"reports": [], "complaints": [], "audit": []}


# --- reports --------------------------------------------------------------------------


def test_owner_reports_a_review_and_the_admin_sees_it(client):
    w, _, review, *_ = reviewed()
    response = report(client, w, review, "  The service time was fine  ")
    assert response.status_code == 201
    item = client.get(URL, headers=admin()).json()["reports"][0]
    assert item["status"] == "open" and item["reason"] == "The service time was fine"
    assert (item["customer_name"], item["shop_name"], item["rating"], item["comment"]) == (
        "Mina", "Glow Salon", 2, "Too slow")
    assert item["handled_by"] is None and item["handled_at"] is None


def test_a_review_can_be_reported_once_per_owner_and_only_in_my_shop(client):
    w, _, review, *_ = reviewed()
    assert report(client, w, review).status_code == 201
    again = report(client, w, review)
    assert again.status_code == 409 and again.json()["code"] == "already_reported"
    other = world()
    assert report(client, other, review).status_code == 404
    assert client.post(f"/api/v1/shops/me/reviews/{review}/report", json={"reason": ""}, headers=w["owner"]).status_code == 422


def test_keep_dismisses_the_report_and_leaves_the_review(client):
    w, _, review, *_ = reviewed()
    rid = report(client, w, review).json()["id"]
    data = handle_report(client, rid, "keep", admin()).json()
    assert data["reports"][0]["status"] == "dismissed" and data["reports"][0]["handled_by"]
    assert run_sql("select is_hidden from reviews where id = %s", (review,)) == [(False,)]
    assert [(a["action"], a["entity_type"], a["details"]["target"]) for a in data["audit"]] == [
        ("report_dismissed", "review_report", "Glow Salon")]


def test_hide_hides_the_review_and_fixes_the_shop_rating(client):
    w, _, review, *_ = reviewed(rating=1)
    rid = report(client, w, review).json()["id"]
    data = handle_report(client, rid, "hide", admin()).json()
    assert data["reports"][0]["status"] == "review_hidden"
    assert run_sql("select is_hidden from reviews where id = %s", (review,)) == [(True,)]
    assert run_sql("select rating_average, review_count from shops where id = %s", (w["shop"],)) == [(0, 0)]
    assert data["audit"][0]["action"] == "review_hidden"
    # hidden from the owner's list and the public page (which needs a map pin to show the shop)
    run_sql("update shops set latitude = 23.8, longitude = 90.4 where id = %s", (w["shop"],))
    assert client.get("/api/v1/shops/me/reviews", headers=w["owner"]).json()["items"] == []
    assert client.get(f"/api/v1/shops/{w['shop']}/details").json()["reviews"] == []


def test_a_report_is_handled_only_once(client):
    w, _, review, *_ = reviewed()
    rid = report(client, w, review).json()["id"]
    headers = admin()
    assert handle_report(client, rid, "keep", headers).status_code == 200
    again = handle_report(client, rid, "hide", headers)
    assert again.status_code == 409 and again.json()["code"] == "invalid_status"
    assert run_sql("select is_hidden from reviews where id = %s", (review,)) == [(False,)]
    missing = handle_report(client, "00000000-0000-4000-8000-000000000001", "keep", headers)
    assert missing.status_code == 404 and missing.json()["code"] == "report_not_found"
    assert client.post(f"{URL}/reports/{rid}/handle", json={"decision": "maybe"}, headers=headers).status_code == 422


def test_hiding_closes_the_other_open_reports_of_the_same_review(client):
    w, _, review, *_ = reviewed()
    rid = report(client, w, review).json()["id"]
    run_sql(
        "insert into review_reports (review_id, reported_by, reason) values (%s, %s, 'me too')",
        (review, create_user("customer")[0]),
    )
    handle_report(client, rid, "hide", admin())
    assert run_sql("select status from review_reports order by created_at") == [("review_hidden",)] * 2


def test_open_reports_come_first(client):
    w, _, review, *_ = reviewed()
    done = report(client, w, review).json()["id"]
    headers = admin()
    handle_report(client, done, "keep", headers)
    other = create_user("customer")[0]
    run_sql("insert into review_reports (review_id, reported_by, reason) values (%s, %s, 'late')", (review, other))
    assert [r["status"] for r in client.get(URL, headers=headers).json()["reports"]] == ["open", "dismissed"]


# --- complaints -----------------------------------------------------------------------


def complain(client, headers, booking, kind="refund", text="Charged twice"):
    return client.post(
        f"/api/v1/me/bookings/{booking}/complaint",
        json={"complaint_type": kind, "description": text}, headers=headers,
    )


def test_customer_files_a_complaint_and_the_admin_sees_it(client):
    w, _, _, booking, headers = reviewed()
    assert complain(client, headers, booking).status_code == 201
    item = client.get(URL, headers=admin()).json()["complaints"][0]
    assert (item["status"], item["complaint_type"], item["customer_name"], item["shop_name"]) == (
        "open", "refund", "Mina", "Glow Salon")
    assert item["total_poisha"] == 50000 and item["paid_poisha"] == 0
    assert item["booking_starts_at"].endswith("Z")


def test_complaint_rules_for_the_customer(client):
    w, _, _, booking, headers = reviewed()
    assert complain(client, create_user("customer")[1], booking).status_code == 404
    assert complain(client, headers, booking, text="  ").status_code == 422
    assert complain(client, headers, booking, kind="rude").status_code == 422
    assert complain(client, w["owner"], booking).status_code == 403


def test_complaint_flow_start_then_resolve(client):
    w, _, _, booking, headers = reviewed()
    cid = complain(client, headers, booking).json()["id"]
    boss = admin()
    started = handle_complaint(client, cid, "start", boss).json()
    assert started["complaints"][0]["status"] == "in_review"
    assert started["complaints"][0]["resolution"] is None
    assert handle_complaint(client, cid, "start", boss).status_code == 409  # not open any more
    done = handle_complaint(client, cid, "resolve", boss, "  Refunded at the shop  ").json()
    assert done["complaints"][0]["status"] == "resolved"
    assert done["complaints"][0]["resolution"] == "Refunded at the shop"
    assert [a["action"] for a in done["audit"]] == ["complaint_resolved", "complaint_in_review"]
    assert done["audit"][0]["details"] == {"target": "Mina", "note": "Refunded at the shop"}
    assert handle_complaint(client, cid, "reject", boss, "late").status_code == 409  # finished


def test_reject_from_open_needs_a_resolution(client):
    _, _, _, booking, headers = reviewed()
    cid = complain(client, headers, booking).json()["id"]
    boss = admin()
    for decision in ("resolve", "reject"):
        bad = handle_complaint(client, cid, decision, boss, "   ")
        assert bad.status_code == 400 and bad.json()["code"] == "resolution_required"
    long = handle_complaint(client, cid, "reject", boss, "x" * 501)
    assert long.status_code == 400 and long.json()["code"] == "resolution_too_long"
    assert handle_complaint(client, cid, "reject", boss, "Not valid").json()["complaints"][0]["status"] == "rejected"
    missing = handle_complaint(client, "00000000-0000-4000-8000-000000000001", "start", boss)
    assert missing.status_code == 404 and missing.json()["code"] == "complaint_not_found"


# --- audit log ------------------------------------------------------------------------


def test_audit_also_shows_the_shop_decisions(client):
    owner_id, _ = create_user("owner")
    shop = run_sql(
        "insert into shops (owner_id, name, address, phone, latitude, longitude, status) "
        "values (%s, 'Rupa Beauty', 'Road 5', '01712345678', 23.7, 90.3, 'pending') returning id",
        (owner_id,),
    )[0][0]
    boss = admin()
    client.post(f"/api/v1/admin/shops/{shop}/reject", json={"reason": "No licence photo"}, headers=boss)
    entry = client.get(URL, headers=boss).json()["audit"][0]
    assert (entry["action"], entry["entity_type"], entry["actor_name"]) == ("shop_rejected", "shop", "Platform Admin")
    assert entry["details"] == {"target": "Rupa Beauty", "note": "No licence photo"}


def test_audit_is_newest_first_and_limited(client):
    _, _, _, booking, headers = reviewed()
    boss = admin()
    ids = [complain(client, headers, booking).json()["id"] for _ in range(2)]
    handle_complaint(client, ids[0], "start", boss)
    handle_complaint(client, ids[1], "start", boss)
    audit = client.get(URL, headers=boss).json()["audit"]
    assert [a["entity_id"] for a in audit] == [ids[1], ids[0]]
