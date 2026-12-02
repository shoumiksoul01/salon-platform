"""FR-08.2 The owner reads the reviews of the shop and answers them."""

import uuid
from datetime import UTC, datetime, timedelta

from app.routers.owner_reviews import REPLY_MAX

from .conftest import create_user, run_sql
from .test_bookings import make_booking, make_shop, make_staff, setup_shop

LIST = "/api/v1/shops/me/reviews"


def reply_url(review_id):
    return f"{LIST}/{review_id}/reply"


_slot = [0]


def add_review(shop_id, staff_id, customer_id, rating=5, comment="Nice", days_ago=1, hidden=False):
    """A completed booking and its review. Every call uses a new time slot."""
    _slot[0] += 1
    starts = datetime.now(UTC) - timedelta(days=60) + timedelta(hours=_slot[0])
    booking = make_booking(shop_id, customer_id, staff_id, starts, status="completed")
    return run_sql(
        "insert into reviews (shop_id, booking_id, customer_id, rating, comment, is_hidden, created_at) "
        "values (%s, %s, %s, %s, %s, %s, %s) returning id",
        (shop_id, booking, customer_id, rating, comment, hidden, datetime.now(UTC) - timedelta(days=days_ago)),
    )[0][0]


def test_owner_only(client):
    fake = uuid.uuid4()
    assert client.get(LIST).status_code == 401
    assert client.put(reply_url(fake), json={"reply": "Thanks"}).status_code == 401
    for role in ("customer", "staff", "admin"):
        _, headers = create_user(role)
        assert client.get(LIST, headers=headers).status_code == 403
        assert client.put(reply_url(fake), json={"reply": "Thanks"}, headers=headers).status_code == 403


def test_owner_without_a_shop(client):
    _, headers = create_user("owner")
    assert client.get(LIST, headers=headers).json()["code"] == "shop_not_found"
    response = client.put(reply_url(uuid.uuid4()), json={"reply": "Thanks"}, headers=headers)
    assert response.status_code == 404 and response.json()["code"] == "shop_not_found"


def test_no_reviews_yet(client):
    headers, _, _ = setup_shop()
    assert client.get(LIST, headers=headers).json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_the_list_is_newest_first_and_only_mine(client):
    headers, shop_id, staff_id = setup_shop()
    mina, _ = create_user("customer", "Mina")
    older = add_review(shop_id, staff_id, mina, rating=2, comment="Slow", days_ago=5)
    newer = add_review(shop_id, staff_id, mina, rating=5, comment="Great", days_ago=1)
    add_review(shop_id, staff_id, mina, comment="Secret", days_ago=2, hidden=True)  # hidden by the admin
    other_owner, _ = create_user("owner")
    other_shop = make_shop(other_owner, "Other Salon")
    add_review(other_shop, make_staff(other_shop, "Sumi"), mina, comment="Elsewhere")

    data = client.get(LIST, headers=headers).json()
    assert data["total"] == 2
    assert [item["id"] for item in data["items"]] == [str(newer), str(older)]
    first = data["items"][0]
    assert first["customer_name"] == "Mina"
    assert first["rating"] == 5 and first["comment"] == "Great"
    assert first["owner_reply"] is None and first["owner_replied_at"] is None
    assert first["created_at"].endswith("Z")
    assert first["shop_id"] == str(shop_id)


def test_paging(client):
    headers, shop_id, staff_id = setup_shop()
    mina, _ = create_user("customer")
    ids = [add_review(shop_id, staff_id, mina, days_ago=days) for days in (1, 2, 3)]

    page = client.get(LIST, params={"limit": 2, "offset": 1}, headers=headers).json()
    assert page["total"] == 3 and page["limit"] == 2 and page["offset"] == 1
    assert [item["id"] for item in page["items"]] == [str(ids[1]), str(ids[2])]


def test_reply_and_change_it(client):
    headers, shop_id, staff_id = setup_shop()
    mina, _ = create_user("customer", "Mina")
    review = add_review(shop_id, staff_id, mina)

    first = client.put(reply_url(review), json={"reply": "  Thank you!  "}, headers=headers)
    assert first.status_code == 200
    body = first.json()
    assert body["owner_reply"] == "Thank you!"  # trimmed
    assert body["owner_replied_at"].endswith("Z")
    assert body["customer_name"] == "Mina"

    second = client.put(reply_url(review), json={"reply": "Sorry for the wait."}, headers=headers).json()
    assert second["owner_reply"] == "Sorry for the wait."  # one reply per review: replaced
    assert second["owner_replied_at"] >= body["owner_replied_at"]

    listed = client.get(LIST, headers=headers).json()["items"][0]
    assert listed["owner_reply"] == "Sorry for the wait."


def test_the_reply_length(client):
    headers, shop_id, staff_id = setup_shop()
    mina, _ = create_user("customer")
    review = add_review(shop_id, staff_id, mina)

    for text in ("", "   ", "\n\t"):
        response = client.put(reply_url(review), json={"reply": text}, headers=headers)
        assert response.status_code == 400 and response.json()["code"] == "reply_empty"

    too_long = client.put(reply_url(review), json={"reply": "x" * (REPLY_MAX + 1)}, headers=headers)
    assert too_long.status_code == 400 and too_long.json()["code"] == "reply_too_long"
    # Spaces around the text do not count.
    assert client.put(reply_url(review), json={"reply": f" {'x' * REPLY_MAX} "}, headers=headers).status_code == 200
    # Nothing was saved by the refused ones.
    assert run_sql("select char_length(owner_reply) from reviews where id = %s", (review,))[0][0] == REPLY_MAX


def test_a_reply_needs_a_body(client):
    headers, shop_id, staff_id = setup_shop()
    review = add_review(shop_id, staff_id, create_user("customer")[0])
    assert client.put(reply_url(review), json={}, headers=headers).status_code == 422


def test_not_found_cases_look_the_same(client):
    headers, shop_id, staff_id = setup_shop()
    mina, _ = create_user("customer")
    hidden = add_review(shop_id, staff_id, mina, hidden=True)
    other_owner, _ = create_user("owner")
    other_shop = make_shop(other_owner, "Other Salon")
    theirs = add_review(other_shop, make_staff(other_shop, "Sumi"), mina)

    for review in (uuid.uuid4(), hidden, theirs):
        response = client.put(reply_url(review), json={"reply": "Thanks"}, headers=headers)
        assert response.status_code == 404 and response.json()["code"] == "review_not_found"
    # The other shop's review was not touched.
    assert run_sql("select owner_reply from reviews where id = %s", (theirs,))[0][0] is None
