"""FR-10.4 Platform analytics for the admin."""

from datetime import UTC, datetime, timedelta

from app.routers.admin_dashboard import last_months

from .conftest import create_user, run_sql
from .test_booking_changes import add_booking
from .test_checkout import world

URL = "/api/v1/admin/dashboard"


def admin():
    return create_user("admin", "Platform Admin")[1]


def pay(booking, amount, method="bkash", status="paid", refunded=0):
    run_sql(
        "insert into payments (booking_id, method, status, amount_poisha, refunded_poisha, paid_at) "
        "values (%s, %s, %s, %s, %s, now())",
        (booking, method, status, amount, refunded),
    )


def test_the_last_six_months_run_across_a_year_end():
    now = datetime(2027, 2, 10, tzinfo=UTC)
    assert last_months(now) == ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01", "2027-02"]
    assert last_months(datetime(2026, 12, 3, tzinfo=UTC))[-1] == "2026-12"


def test_only_an_admin_may_read_it(client):
    assert client.get(URL).status_code == 401
    customer = create_user("customer", "Mina")[1]
    assert client.get(URL, headers=customer).status_code == 403
    owner = world()["owner"]
    assert client.get(URL, headers=owner).status_code == 403


def test_a_platform_without_bookings_has_zeros_and_no_chart_data(client):
    headers = admin()
    data = client.get(URL, headers=headers).json()
    assert data == {
        "total_shops": 0,
        "pending_shops": 0,
        "total_users": 1,
        "total_bookings": 0,
        "total_revenue_poisha": 0,
        "monthly": [],
        "top_shops": [],
    }


def test_shops_and_users_are_counted_by_status(client):
    headers = admin()
    world()  # approved
    world(status="pending")
    world(status="pending")
    world(status="suspended")
    data = client.get(URL, headers=headers).json()
    assert (data["total_shops"], data["pending_shops"]) == (1, 2)
    assert data["total_users"] == 1 + 4  # the admin and the four owners


def test_bookings_and_online_revenue_after_refunds(client):
    headers = admin()
    w = world()
    mina = create_user("customer", "Mina")[0]
    now = datetime.now(UTC)
    done = add_booking(w, mina, status="completed", starts_at=now - timedelta(hours=5))
    pay(done, 20000, refunded=5000)  # 150 taka stays
    shop_cash = add_booking(w, mina, status="completed", starts_at=now - timedelta(hours=9))
    pay(shop_cash, 50000, method="pay_at_shop")  # cash at the shop: not counted
    cancelled = add_booking(w, mina, status="cancelled", starts_at=now - timedelta(hours=12))
    pay(cancelled, 30000, status="refunded", refunded=30000)
    failed = add_booking(w, mina, status="pending", starts_at=now + timedelta(days=1))
    pay(failed, 10000, status="failed")  # never paid

    data = client.get(URL, headers=headers).json()
    assert data["total_bookings"] == 3  # the cancelled one is left out
    assert data["total_revenue_poisha"] == 15000


def test_the_monthly_chart_has_six_months_with_zeros_filled_in(client):
    headers = admin()
    w = world()
    mina = create_user("customer", "Mina")[0]
    now = datetime.now(UTC)
    this_month = add_booking(w, mina, status="completed", starts_at=now - timedelta(hours=3))
    pay(this_month, 40000)
    old = add_booking(w, mina, status="completed", starts_at=now - timedelta(days=75))
    pay(old, 25000, refunded=5000)
    long_ago = add_booking(w, mina, status="completed", starts_at=now - timedelta(days=400))
    pay(long_ago, 99000)

    data = client.get(URL, headers=headers).json()
    months = last_months(now)
    assert [row["month"] for row in data["monthly"]] == months
    by_month = {row["month"]: row for row in data["monthly"]}
    assert by_month[months[-1]]["bookings"] == 1 and by_month[months[-1]]["revenue_poisha"] == 40000
    old_month = (now - timedelta(days=75)).strftime("%Y-%m")
    assert by_month[old_month]["bookings"] == 1 and by_month[old_month]["revenue_poisha"] == 20000
    assert sum(row["bookings"] for row in data["monthly"]) == 2  # the old one is outside the six months
    assert data["total_bookings"] == 3 and data["total_revenue_poisha"] == 40000 + 20000 + 99000


def test_top_shops_are_ranked_by_bookings_then_revenue(client):
    headers = admin()
    busy, quiet, rich = world(), world(), world()
    mina = create_user("customer", "Mina")[0]
    now = datetime.now(UTC)
    for hours in (3, 6, 9):
        add_booking(busy, mina, status="completed", starts_at=now - timedelta(hours=hours))
    one = add_booking(quiet, mina, status="completed", starts_at=now - timedelta(hours=3))
    pay(one, 10000)
    two = add_booking(rich, mina, status="completed", starts_at=now - timedelta(hours=3))
    pay(two, 90000)
    add_booking(quiet, mina, status="cancelled", starts_at=now - timedelta(hours=8))

    top = client.get(URL, headers=headers).json()["top_shops"]
    assert [(row["shop_id"], row["bookings"], row["revenue_poisha"]) for row in top] == [
        (str(busy["shop"]), 3, 0),
        (str(rich["shop"]), 1, 90000),
        (str(quiet["shop"]), 1, 10000),
    ]
    assert top[0]["shop_name"] == "Glow Salon"
