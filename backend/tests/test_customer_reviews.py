"""FR-08.1 The customer reviews a finished visit."""

from .conftest import create_user, run_sql
from .test_booking_changes import add_booking, notifications_of, owner_of
from .test_checkout import world


def url(booking):
    return f"/api/v1/me/bookings/{booking}/review"


def setup(status="completed"):
    w = world()
    customer, headers = create_user("customer", "Mina")
    booking = add_booking(w, customer, status=status)
    return w, customer, headers, booking


def shop_numbers(w):
    return run_sql("select rating_average, review_count from shops where id = %s", (w["shop"],))[0]


def test_review_is_saved_and_the_shop_rating_updates(client):
    w, customer, headers, booking = setup()
    response = client.post(url(booking), json={"rating": 4, "comment": "  Nice cut  "}, headers=headers)
    assert response.status_code == 200
    assert response.json()["has_review"] is True
    row = run_sql("select rating, comment, customer_id from reviews where booking_id = %s", (booking,))[0]
    assert row == (4, "Nice cut", customer)
    assert float(shop_numbers(w)[0]) == 4.0 and shop_numbers(w)[1] == 1


def test_average_over_several_customers_and_hidden_reviews_do_not_count(client):
    w, _, headers, booking = setup()
    client.post(url(booking), json={"rating": 5}, headers=headers)
    other, other_headers = create_user("customer", "Rafi")
    second = add_booking(w, other, status="completed")
    client.post(url(second), json={"rating": 2}, headers=other_headers)
    assert float(shop_numbers(w)[0]) == 3.5 and shop_numbers(w)[1] == 2
    run_sql("update reviews set is_hidden = true where booking_id = %s", (second,))
    third_user, third_headers = create_user("customer", "Sara")
    third = add_booking(w, third_user, status="completed")
    client.post(url(third), json={"rating": 3}, headers=third_headers)
    assert float(shop_numbers(w)[0]) == 4.0 and shop_numbers(w)[1] == 2


def test_only_a_completed_booking_can_be_reviewed(client):
    for status in ("pending", "confirmed", "arrived", "in_service", "cancelled", "no_show"):
        _, _, headers, booking = setup(status=status)
        response = client.post(url(booking), json={"rating": 5}, headers=headers)
        assert response.status_code == 409 and response.json()["code"] == "invalid_status", status


def test_one_review_per_booking(client):
    w, _, headers, booking = setup()
    assert client.post(url(booking), json={"rating": 5}, headers=headers).status_code == 200
    again = client.post(url(booking), json={"rating": 1}, headers=headers)
    assert again.status_code == 409 and again.json()["code"] == "already_reviewed"
    assert shop_numbers(w)[1] == 1
    assert run_sql("select rating from reviews where booking_id = %s", (booking,)) == [(5,)]


def test_someone_elses_booking_is_404(client):
    _, _, _, booking = setup()
    _, other_headers = create_user("customer", "Other")
    response = client.post(url(booking), json={"rating": 5}, headers=other_headers)
    assert response.status_code == 404 and response.json()["code"] == "booking_not_found"


def test_bad_input_is_422(client):
    _, _, headers, booking = setup()
    for body in ({"rating": 0}, {"rating": 6}, {"rating": "five"}, {}, {"rating": 5, "comment": "x" * 501},
                 {"rating": 5, "extra": 1}):
        assert client.post(url(booking), json=body, headers=headers).status_code == 422, body
    assert run_sql("select count(*) from reviews")[0][0] == 0


def test_empty_comment_is_fine_and_the_owner_is_told(client):
    w, _, headers, booking = setup()
    assert client.post(url(booking), json={"rating": 5}, headers=headers).status_code == 200
    assert run_sql("select comment from reviews where booking_id = %s", (booking,)) == [("",)]
    assert [n[0] for n in notifications_of(owner_of(w))] == ["review_received"]


def test_only_a_customer_can_review(client):
    w, _, _, booking = setup()
    assert client.post(url(booking), json={"rating": 5}, headers=w["owner"]).status_code == 403
    assert client.post(url(booking), json={"rating": 5}).status_code == 401


def test_the_owner_sees_the_review(client):
    w, _, headers, booking = setup()
    client.post(url(booking), json={"rating": 5, "comment": "Great"}, headers=headers)
    items = client.get("/api/v1/shops/me/reviews", headers=w["owner"]).json()["items"]
    assert [i["comment"] for i in items] == ["Great"]
