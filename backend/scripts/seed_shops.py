"""20 demo shops (Mirpur, Dhanmondi, Gulshan, Banani) for the presentation.

Run from the backend folder with the venv active:

    python -m scripts.seed_shops --list      print the shops and the photo folder name of each
    python -m scripts.seed_shops             add the shops (safe to run again)
    python -m scripts.seed_shops --remove    remove these shops, their photos and their owner logins

It works on the database and the Supabase project in backend/.env, so it is the REAL project when
you run it on your PC.

What each shop gets: an owner login (no password; the account only exists so the shop has an owner),
status approved, a map pin near the middle of its area, opening hours, services that fit its type
(men's, women's or unisex), one staff member without a login, and your photos if you added any.

What it does NOT make: bookings, reviews, ratings, reports or complaints. These are real businesses,
so nothing invented is attached to their names. Only the shop name, area and type are used.
The map pins are approximate and the services and prices are samples, not the shops' real ones.

Photos: put image files (jpg, png or webp, under 2 MB each) in
backend/scripts/demo_photos/<folder>/ where <folder> is the name printed by --list. Run the script
again at any time; photos that are already uploaded are skipped. The first photo is the cover.
"""

import argparse
import re
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg.rows import dict_row

from app.config import get_settings
from app.storage import SHOP_IMAGES_BUCKET, Storage
from app.supabase_admin import AuthAdmin

NAMESPACE = uuid.UUID("5a10a000-0000-4000-8000-00000000d3d1")
PHOTO_DIR = Path(__file__).resolve().parent / "demo_photos"
MAX_PHOTO_BYTES = 2 * 1024 * 1024  # the shop-images bucket limit
CONTENT_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}

CENTRES = {  # latitude, longitude near the middle of each area
    "Mirpur": (23.8069, 90.3687),
    "Dhanmondi": (23.7461, 90.3742),
    "Gulshan": (23.7925, 90.4078),
    "Banani": (23.7940, 90.4043),
}

# area, name, address (only what the list says), type
SHOPS = [
    ("Mirpur", "Waves Lifestyle", "Section 11, Mirpur, Dhaka", "men"),
    ("Mirpur", "Stylish Mens Parlour & Saloon", "Near Mirpur DOHS 1st Gate, Mirpur, Dhaka", "men"),
    ("Mirpur", "Soft Touch Gents Parlor", "Section 10, Mirpur, Dhaka", "men"),
    ("Mirpur", "Hair Matrix Studio - Men's Parlour", "Mirpur 11.5, Dhaka", "men"),
    ("Mirpur", "Freya Makeover and Salon", "Opposite Mirpur DOHS gate, Section 10, Dhaka", "women"),
    ("Dhanmondi", "Menz Crown Premium Salon (Dhanmondi)", "House 39A, Road 8, Dhanmondi, Dhaka", "men"),
    ("Dhanmondi", "GENT'S CARE: PREMIUM SALON DHANMONDI", "House 35, Road 16, Dhanmondi, Dhaka", "men"),
    ("Dhanmondi", "Persona Adams (Mens), Dhanmondi", "House 37, Road 27, Suvastu Zemin Plaza, Dhanmondi, Dhaka", "men"),
    ("Dhanmondi", "Salon 31", "Satmasjid Road, Dhanmondi, Dhaka", "women"),
    ("Dhanmondi", "Glam By Asmita Dhanmondi", "Road 12, Dhanmondi, Dhaka", "women"),
    ("Gulshan", "Menz Crown Premium Salon (Gulshan-2)", "Gulshan Avenue, Gulshan 2, Dhaka", "men"),
    ("Gulshan", "GENT'S CARE: PREMIUM SALON", "Road 113, Gulshan 2, Dhaka", "men"),
    ("Gulshan", "Adonis Mens Grooming Salon", "Rupayan Golden Age, Gulshan 2, Dhaka", "men"),
    ("Gulshan", "Signature Look By Samia", "Gulshan Avenue, Gulshan 2, Dhaka", "women"),
    ("Gulshan", "Privé by Nahila Hedayet", "Road 114, Gulshan 2, Dhaka", "women"),
    ("Banani", "BONZER Grooming Lounge & Salon", "Road 19/A, Banani, Dhaka", "men"),
    ("Banani", "Studio Ombre Men's", "Road 13, Banani, Dhaka", "men"),
    ("Banani", "London Salon Banani", "Road 17, Banani, Dhaka", "men"),
    ("Banani", "Wellness By Moon Flagship", "Banani, Dhaka", "unisex"),
    ("Banani", "Tisha's Beauty Hub (TBH)", "Road 11, Banani, Dhaka", "women"),
]

# Sample services: name, price in taka, minutes, type
MEN = [
    ("Haircut", 300, 30, "men"),
    ("Beard Trim", 150, 20, "men"),
    ("Shave", 200, 20, "men"),
    ("Hair Wash and Style", 150, 20, "men"),
    ("Facial", 1200, 45, "men"),
    ("Hair Spa", 1500, 60, "men"),
]
WOMEN = [
    ("Haircut", 700, 45, "women"),
    ("Hair Colour", 2500, 90, "women"),
    ("Facial", 1500, 60, "women"),
    ("Manicure", 600, 40, "women"),
    ("Pedicure", 800, 50, "women"),
    ("Hair Spa", 2000, 60, "women"),
]
UNISEX = [
    ("Men's Haircut", 400, 30, "men"),
    ("Women's Haircut", 800, 45, "women"),
    ("Beard Trim", 200, 20, "men"),
    ("Facial", 1500, 60, "unisex"),
    ("Manicure", 600, 40, "women"),
    ("Hair Spa", 1800, 60, "unisex"),
]
SERVICES = {"men": MEN, "women": WOMEN, "unisex": UNISEX}
TYPE_WORDS = {"men": "men's grooming", "women": "women's beauty", "unisex": "unisex"}


def folder_name(area: str, name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{area} {name}".lower()).strip("-")


def shop_id(area: str, name: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"demo-shop-{area}-{name}")


def owner_email(area: str, name: str) -> str:
    return f"demo-owner-{folder_name(area, name)}@example.com"


SPREAD = [(-0.004, -0.004), (0.004, -0.004), (0.0, 0.0), (-0.004, 0.004), (0.004, 0.004)]  # about 450 m apart


def pin(area: str, name: str) -> tuple[float, float]:
    # The 5 shops of an area are spread around its centre so no two pins sit on top of each other.
    position = [n for a, n, _, _ in SHOPS if a == area].index(name)
    lat, lng = CENTRES[area]
    d_lat, d_lng = SPREAD[position % len(SPREAD)]
    return round(lat + d_lat, 6), round(lng + d_lng, 6)


def say(text: str) -> None:
    print(text, flush=True)


def photo_files(area: str, name: str) -> list[Path]:
    folder = PHOTO_DIR / folder_name(area, name)
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in CONTENT_TYPES)


def owner_for(conn, auth, area: str, name: str):
    """The owner login of a demo shop: found by its email, created if missing."""
    email = owner_email(area, name)
    row = conn.execute("select id from auth.users where email = %s", (email,)).fetchone()
    if row:
        return row["id"]
    user_id = auth.create_user(email, f"{name} (demo owner)", "01700000000")
    # The signup trigger makes a customer profile; the same step the staff invite uses sets the role.
    conn.execute("update profiles set role = 'owner' where id = %s", (user_id,))
    return user_id


def add_shop(conn, auth, storage, area: str, name: str, address: str, kind: str) -> int:
    sid = shop_id(area, name)
    owner_id = owner_for(conn, auth, area, name)
    lat, lng = pin(area, name)
    description = (
        f"A {TYPE_WORDS[kind]} salon in {area}, Dhaka. Demo listing for the final-year project; "
        "the services and prices are samples."
    )
    conn.execute(
        """
        insert into shops (id, owner_id, name, description, address, area, city, latitude, longitude,
                           gender_category, status, allowed_payment_modes)
        values (%s, %s, %s, %s, %s, %s, 'Dhaka', %s, %s, %s, 'approved',
                array['pay_at_shop', 'deposit', 'full'])
        on conflict (id) do nothing
        """,
        (sid, owner_id, name, description, address, area, lat, lng, kind),
    )
    with conn.cursor() as cur:
        cur.executemany(
            "insert into shop_working_hours (shop_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, '10:00', '21:00', false) on conflict do nothing",
            [(sid, day) for day in range(7)],
        )
        cur.executemany(
            "insert into services (shop_id, name, price_poisha, duration_minutes, gender_category) "
            "select %s, %s, %s, %s, %s "
            "where not exists (select 1 from services where shop_id = %s and lower(name) = lower(%s))",
            [(sid, n, taka * 100, minutes, g, sid, n) for n, taka, minutes, g in SERVICES[kind]],
        )

    staff = conn.execute("select id from staff where shop_id = %s and is_active limit 1", (sid,)).fetchone()
    if staff is None:
        title = "Barber" if kind == "men" else "Stylist"
        staff = conn.execute(
            "insert into staff (shop_id, full_name, phone, role_title) values (%s, %s, '01700000990', %s) "
            "on conflict (shop_id, phone) do update set is_active = true returning id",
            (sid, f"Demo {title}", title),
        ).fetchone()
    service_ids = [
        r["id"] for r in conn.execute("select id from services where shop_id = %s and is_active", (sid,)).fetchall()
    ]
    with conn.cursor() as cur:
        cur.executemany(
            "insert into staff_services (staff_id, service_id) values (%s, %s) on conflict do nothing",
            [(staff["id"], s) for s in service_ids],
        )
        cur.executemany(
            "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, '10:00', '21:00', false) on conflict do nothing",
            [(staff["id"], day) for day in range(7)],
        )
    return add_photos(conn, storage, sid, area, name)


def add_photos(conn, storage, sid, area: str, name: str) -> int:
    # The app stores the storage PATH in shop_images.url and builds the public link from it.
    # Rows an earlier version of this script saved as full links are repaired here.
    prefix = f"/object/public/{SHOP_IMAGES_BUCKET}/"
    for row in conn.execute("select id, url from shop_images where shop_id = %s and url like 'http%%'", (sid,)).fetchall():
        if prefix in row["url"]:
            conn.execute("update shop_images set url = %s where id = %s", (row["url"].split(prefix, 1)[1], row["id"]))
    added = 0
    for number, file in enumerate(photo_files(area, name)):
        if file.stat().st_size > MAX_PHOTO_BYTES:
            say(f"  Skipped {file.name}: larger than 2 MB. Make it smaller and run again.")
            continue
        safe = re.sub(r"[^a-z0-9.]+", "-", file.name.lower())
        path = f"{sid}/demo-{safe}"
        if conn.execute("select 1 from shop_images where shop_id = %s and url = %s", (sid, path)).fetchone():
            continue
        storage.upload(SHOP_IMAGES_BUCKET, path, file.read_bytes(), CONTENT_TYPES[file.suffix.lower()])
        conn.execute(
            "insert into shop_images (shop_id, url, alt_text, sort_order) values (%s, %s, %s, %s)",
            (sid, path, name, number),
        )
        added += 1
    first = conn.execute(
        "select url from shop_images where shop_id = %s order by sort_order, id limit 1", (sid,)
    ).fetchone()
    if first:
        # The shop lists return cover_image_url as it is, so it holds the full public link.
        conn.execute(
            "update shops set cover_image_url = %s where id = %s",
            (storage.public_url(SHOP_IMAGES_BUCKET, first["url"]), sid),
        )
    return added


def remove_shop(conn, storage, area: str, name: str):
    """Deletes the shop and its photos; returns the owner's login id, which the caller deletes after the commit."""
    sid = shop_id(area, name)
    shop = conn.execute("select owner_id from shops where id = %s", (sid,)).fetchone()
    prefix = f"/object/public/{SHOP_IMAGES_BUCKET}/"
    for row in conn.execute("select url from shop_images where shop_id = %s", (sid,)).fetchall():
        storage.delete(SHOP_IMAGES_BUCKET, row["url"].split(prefix, 1)[1] if prefix in row["url"] else row["url"])
    conn.execute("delete from shops where id = %s", (sid,))
    if shop:
        user_id = shop["owner_id"]
    else:
        found = conn.execute("select id from auth.users where email = %s", (owner_email(area, name),)).fetchone()
        user_id = found["id"] if found else None
    return user_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Add or remove the 20 demo shops.")
    parser.add_argument("--list", action="store_true", help="print the shops and their photo folders")
    parser.add_argument("--remove", action="store_true", help="remove the demo shops, photos and owner logins")
    args = parser.parse_args()

    if args.list:
        for area, name, _, kind in SHOPS:
            say(f"{area:10} {kind:7} {name}\n{'':19}photos folder: scripts/demo_photos/{folder_name(area, name)}/")
        return

    settings = get_settings()
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Run this from the backend folder so backend/.env is found.")
    if not settings.supabase_url or not settings.supabase_service_role_key:
        sys.exit("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set in backend/.env.")
    say(f"Database host: {urlparse(settings.database_url).hostname}")
    say("Working. The database is far away, so this takes a few minutes. Please wait, do not press Ctrl+C.")

    auth, storage = AuthAdmin(settings), Storage(settings)
    with psycopg.connect(settings.database_url, row_factory=dict_row, prepare_threshold=None) as conn:
        total = 0
        for number, (area, name, address, kind) in enumerate(SHOPS, start=1):
            with conn.transaction():  # one shop per transaction, so a stop keeps the finished shops
                if args.remove:
                    user_id = remove_shop(conn, storage, area, name)
                else:
                    photos = add_shop(conn, auth, storage, area, name, address, kind)
                    total += photos
                    say(f"[{number}/{len(SHOPS)}] {name} ({area}) done, photos added: {photos}")
            if args.remove:
                if user_id:
                    auth.delete_user(user_id)  # the profile goes with the login; needs the shop gone first
                say(f"[{number}/{len(SHOPS)}] removed: {name}")
    if args.remove:
        say("Done. The demo shops, their photos and their owner logins are removed.")
    else:
        say(f"Done. {len(SHOPS)} shops are in place, photos added this run: {total}.")


if __name__ == "__main__":
    main()
