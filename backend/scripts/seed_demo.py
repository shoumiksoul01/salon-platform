"""Demo data for the final presentation.

Run from the backend folder with the venv active:

    python -m scripts.seed_demo              add the demo data
    python -m scripts.seed_demo --remove     remove the demo bookings, reviews, report and complaint

It works on the database in DATABASE_URL (backend/.env), so it is the real Supabase project when
you run it on your PC. It only ADDS rows for the shop of the owner account called "Owner Demo"
(change it with --owner-name) and fills in blanks; it never overwrites a value you set.

Safe to run twice: every demo booking has a fixed id, so a second run adds nothing new. Reviews,
the report and the complaint belong to those bookings. Services, staff, hours and the offer are
looked up by name before they are added.

What it makes (for the shop): approved status and a map pin if missing, opening hours, a few
services, at least two staff members (without logins), one offer, 6 finished visits with reviews
and owner replies, one cancelled and one no-show booking, 3 upcoming bookings (one with a sandbox
deposit), one review report from the owner and one complaint from a customer. It makes no accounts
and no photos: use the accounts you already have, and add photos in the app.
"""

import argparse
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlparse

import psycopg
from psycopg.errors import ExclusionViolation
from psycopg.rows import dict_row

from app.config import get_settings

DHAKA = timezone(timedelta(hours=6))  # Bangladesh has no daylight saving time
NAMESPACE = uuid.UUID("5a10a000-0000-4000-8000-00000000d3d0")

SERVICES = [  # name, price in taka, minutes
    ("Haircut", 500, 30),
    ("Beard Trim", 250, 20),
    ("Hair Spa", 1500, 60),
    ("Facial", 1200, 45),
    ("Manicure", 600, 40),
]

# (days from today, hour, service numbers, staff number, status, customer number, rating, comment, reply)
PAST = [
    (-1, 11, [0], 0, "completed", 0, 5, "Quick, clean and friendly. Booked online and walked straight in.", "Thank you, see you again!"),
    (-2, 12, [0, 1], 1, "completed", 1, 5, "Great haircut and beard trim. No waiting at all.", "Glad you liked it."),
    (-3, 15, [2], 0, "completed", 2, 4, "The hair spa was lovely. The room was a bit warm.", "Thanks, we will fix the cooling."),
    (-4, 11, [3], 1, "completed", 0, 5, "Best facial I have had in Dhaka.", None),
    (-5, 14, [4], 0, "completed", 1, 4, "Good manicure and fair price.", None),
    (-6, 16, [0], 1, "completed", 2, 3, "Good cut, but I waited ten minutes past my time.", "Sorry about the wait. We are improving."),
]
OTHER = [  # status, days, hour, services, staff, customer
    ("cancelled", -1, 17, [3], 0, 1),
    ("no_show", -2, 16, [1], 1, 0),
]
UPCOMING = [  # days, hour, services, staff, customer, payment mode
    (1, 14, [0, 1], 0, 0, "pay_at_shop"),
    (2, 11, [2], 1, 1, "pay_at_shop"),
    (3, 16, [3], 0, 2, "deposit"),
]


def booking_id(n: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"demo-booking-{n}")


def when(day: int, hour: int) -> datetime:
    today = datetime.now(DHAKA).date()
    return datetime.combine(today + timedelta(days=day), time(hour, 0), tzinfo=DHAKA)


def refresh_rating(conn, shop_id) -> None:
    conn.execute(
        """
        update shops set
          rating_average = coalesce(
            (select round(avg(rating)::numeric, 1) from reviews
              where shop_id = %(s)s and not is_hidden), 0),
          review_count = (select count(*) from reviews where shop_id = %(s)s and not is_hidden)
        where id = %(s)s
        """,
        {"s": shop_id},
    )


def find_shop(conn, owner_name: str) -> dict:
    shop = conn.execute(
        "select s.* from shops s join profiles p on p.id = s.owner_id "
        "where p.full_name = %s order by s.created_at limit 1",
        (owner_name,),
    ).fetchone()
    if shop is None:
        sys.exit(f"No shop found for an owner called {owner_name!r}. Use --owner-name.")
    return shop


def remove(conn, shop_id) -> None:
    ids = [booking_id(n) for n in range(30)]
    for table, column in (("reviews", "booking_id"), ("complaints", "booking_id"), ("refunds", "booking_id"),
                          ("payments", "booking_id")):
        conn.execute(f"delete from {table} where {column} = any(%s)", (ids,))
    deleted = conn.execute("delete from bookings where id = any(%s) returning id", (ids,)).fetchall()
    refresh_rating(conn, shop_id)
    print(f"Removed {len(deleted)} demo bookings with their reviews, report, complaint and payments.")


def say(text: str) -> None:
    print(text, flush=True)


def add(conn, shop: dict) -> None:
    shop_id = shop["id"]
    say("Working. The database is far away, so this takes one to two minutes. Please wait, do not press Ctrl+C.")

    # The shop: approved, with a map pin and every payment mode, only where blank.
    conn.execute(
        """
        update shops set
          status = 'approved',
          approval_reason = null,
          description = case when description = '' then
            'A friendly unisex salon in Mirpur. Haircuts, grooming, facials and spa, with online booking and a live queue.'
            else description end,
          address = case when address = '' then 'Mirpur 10, Dhaka' else address end,
          area = case when area = '' then 'Mirpur' else area end,
          latitude = coalesce(latitude, 23.806900),
          longitude = coalesce(longitude, 90.368700),
          allowed_payment_modes = array['pay_at_shop', 'deposit', 'full'],
          updated_at = now()
        where id = %s
        """,
        (shop_id,),
    )

    # Opening hours: Saturday to Thursday 10:00 to 20:00 for the days that have no row yet.
    for day in range(7):
        conn.execute(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, '10:00', '20:00', %s) on conflict do nothing",
            (shop_id, day, day == 5),  # Friday (5) closed
        )

    say("Shop details and opening hours done.")

    # Staff: at least two active members; new ones have no login.
    staff = conn.execute(
        "select id from staff where shop_id = %s and is_active order by created_at", (shop_id,)
    ).fetchall()
    for number, name, phone, title in ((1, "Demo Stylist", "01700000901", "Stylist"),
                                       (2, "Demo Barber", "01700000902", "Barber")):
        if len(staff) >= 2:
            break
        row = conn.execute(
            "insert into staff (shop_id, full_name, phone, role_title) values (%s, %s, %s, %s) "
            "on conflict (shop_id, phone) do update set is_active = true returning id",
            (shop_id, name, phone, title),
        ).fetchone()
        staff.append(row)
    staff_ids = [row["id"] for row in staff]

    # Services, by name.
    for name, taka, minutes in SERVICES:
        exists = conn.execute(
            "select 1 from services where shop_id = %s and lower(name) = lower(%s)", (shop_id, name)
        ).fetchone()
        if not exists:
            conn.execute(
                "insert into services (shop_id, name, price_poisha, duration_minutes) values (%s, %s, %s, %s)",
                (shop_id, name, taka * 100, minutes),
            )
    services = [
        conn.execute(
            "select id, name, price_poisha, duration_minutes from services "
            "where shop_id = %s and lower(name) = lower(%s) and is_active",
            (shop_id, name),
        ).fetchone()
        for name, _, _ in SERVICES
    ]
    if any(s is None for s in services):
        sys.exit("A demo service exists but is switched off. Switch it on in the Services page and run again.")

    # Every staff member can do every service, and works Saturday to Thursday 10:00 to 20:00,
    # only where nothing is set yet.
    for sid in staff_ids:
        for service in services:
            conn.execute(
                "insert into staff_services (staff_id, service_id) values (%s, %s) on conflict do nothing",
                (sid, service["id"]),
            )
        has_hours = conn.execute("select 1 from staff_hours where staff_id = %s", (sid,)).fetchone()
        if not has_hours:
            for day in range(7):
                conn.execute(
                    "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at, is_closed) "
                    "values (%s, %s, '10:00', '20:00', %s)",
                    (sid, day, day == 5),
                )

    say("Staff and services done.")

    # One offer on the first two services.
    title = "Weekend Special: 15% off"
    offer = conn.execute("select id from offers where shop_id = %s and title = %s", (shop_id, title)).fetchone()
    if offer is None:
        now = datetime.now(DHAKA)
        offer = conn.execute(
            "insert into offers (shop_id, title, offer_type, discount_percent, starts_at, ends_at) "
            "values (%s, %s, 'percentage', 15, %s, %s) returning id",
            (shop_id, title, now - timedelta(days=7), now + timedelta(days=30)),
        ).fetchone()
        for service in services[:2]:
            conn.execute(
                "insert into offer_services (offer_id, service_id) values (%s, %s) on conflict do nothing",
                (offer["id"], service["id"]),
            )

    say("Offer done. Adding bookings and reviews...")
    customers = conn.execute(
        "select id from profiles where role = 'customer' order by created_at limit 3"
    ).fetchall()
    if not customers:
        sys.exit("There is no customer account. Register one in the app first.")
    owner_id = shop["owner_id"]

    def customer(n: int):
        return customers[n % len(customers)]["id"]

    def make_booking(n, day, hour, picks, staff_n, status, cust_n, mode="pay_at_shop", offer_id=None):
        """Inserts one demo booking (skipped if it exists or the time is taken). Returns True if added."""
        bid = booking_id(n)
        items = [services[i] for i in picks]
        subtotal = sum(s["price_poisha"] for s in items)
        discount = subtotal * 15 // 100 if offer_id else 0
        total = subtotal - discount
        start = when(day, hour)
        end = start + timedelta(minutes=sum(s["duration_minutes"] for s in items))
        finished = status == "completed"
        paid = total if finished else (total * shop["deposit_percent"] // 100 if mode == "deposit" else 0)
        method = "bkash" if mode == "deposit" else "pay_at_shop"
        pay_status = "paid" if paid > 0 else "pending"
        try:
            with conn.transaction():  # savepoint: a taken time only skips this booking
                row = conn.execute(
                    "insert into bookings (id, shop_id, customer_id, staff_id, offer_id, starts_at, ends_at, "
                    "status, subtotal_poisha, discount_poisha, total_poisha, paid_poisha, payment_method, "
                    "payment_mode, payment_status, cancelled_by, cancel_reason) "
                    "values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "on conflict (id) do nothing returning id",
                    (bid, shop_id, customer(cust_n), staff_ids[staff_n % len(staff_ids)], offer_id, start, end,
                     status, subtotal, discount, total, paid, method, mode, pay_status,
                     "customer" if status == "cancelled" else None,
                     "Plans changed" if status == "cancelled" else None),
                ).fetchone()
                if row is None:
                    return False
                for s in items:
                    conn.execute(
                        "insert into booking_items (booking_id, service_id, price_poisha, duration_minutes) "
                        "values (%s, %s, %s, %s)",
                        (bid, s["id"], s["price_poisha"], s["duration_minutes"]),
                    )
                if paid > 0:
                    conn.execute(
                        "insert into payments (booking_id, method, status, amount_poisha, transaction_ref, paid_at) "
                        "values (%s, %s, 'paid', %s, %s, %s)",
                        (bid, method, paid, f"DEMO-{n}" if mode == "deposit" else None, start),
                    )
                return True
        except ExclusionViolation:
            return False

    added = 0
    for n, (day, hour, picks, staff_n, status, cust_n, rating, comment, reply) in enumerate(PAST):
        offer_id = offer["id"] if n == 1 else None  # the second visit used the offer
        if make_booking(n, day, hour, picks, staff_n, status, cust_n, offer_id=offer_id):
            added += 1
        review = conn.execute(
            "insert into reviews (shop_id, booking_id, customer_id, rating, comment, owner_reply, owner_replied_at, "
            "created_at) select %s, id, customer_id, %s, %s, %s, %s, starts_at + interval '3 hours' "
            "from bookings where id = %s and status = 'completed' on conflict (booking_id) do nothing "
            "returning id",
            (shop_id, rating, comment, reply, datetime.now(DHAKA) if reply else None, booking_id(n)),
        ).fetchone()
    for k, (status, day, hour, picks, staff_n, cust_n) in enumerate(OTHER):
        if make_booking(10 + k, day, hour, picks, staff_n, status, cust_n):
            added += 1
    for k, (day, hour, picks, staff_n, cust_n, mode) in enumerate(UPCOMING):
        if make_booking(20 + k, day, hour, picks, staff_n, "confirmed", cust_n, mode=mode):
            added += 1

    say("Bookings and reviews done. Saving...")
    refresh_rating(conn, shop_id)

    # One report from the owner on the 3-star review, one complaint from a customer about that visit.
    low = conn.execute("select id from reviews where booking_id = %s", (booking_id(5),)).fetchone()
    if low and not conn.execute(
        "select 1 from review_reports where review_id = %s and reason like 'Demo:%%'", (low["id"],)
    ).fetchone():
        conn.execute(
            "insert into review_reports (review_id, reported_by, reason) values (%s, %s, %s)",
            (low["id"], owner_id, "Demo: the review says we were late, but the customer arrived late."),
        )
    complaint_booking = booking_id(4)
    if conn.execute("select 1 from bookings where id = %s", (complaint_booking,)).fetchone() and not conn.execute(
        "select 1 from complaints where booking_id = %s and description like 'Demo:%%'", (complaint_booking,)
    ).fetchone():
        conn.execute(
            "insert into complaints (booking_id, customer_id, complaint_type, description) values (%s,%s,'dispute',%s)",
            (complaint_booking, customer(1), "Demo: the manicure was shorter than the time I paid for."),
        )

    print(f"Shop: {shop['name']} (owner account: {args.owner_name})")
    print(f"Services: {len(services)}, staff: {len(staff_ids)}, bookings added this run: {added}")
    print("Done. Open the site as the owner, customer and admin and check the pages.")


parser = argparse.ArgumentParser(description="Add or remove demo data for the presentation.")
parser.add_argument("--owner-name", default="Owner Demo", help="full name of the shop owner account")
parser.add_argument("--remove", action="store_true", help="remove the demo bookings, reviews, report and complaint")
args = parser.parse_args()

url = get_settings().database_url
if not url:
    sys.exit("DATABASE_URL is not set. Run this from the backend folder so backend/.env is found.")
print(f"Database host: {urlparse(url).hostname}")

with psycopg.connect(url, row_factory=dict_row, prepare_threshold=None) as connection:
    chosen = find_shop(connection, args.owner_name)
    if args.remove:
        remove(connection, chosen["id"])
    else:
        add(connection, chosen)
