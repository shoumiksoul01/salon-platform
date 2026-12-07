from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import close_pool
from .errors import add_error_handlers
from .routers import admin_shops, me, offers, services, shop, shop_media, shops_public, staff, bookings, booking_actions, booking_changes, checkout, notifications, booking_confirmations, dashboard, jobs, reports, owner_reviews, shops_nearby, shops_discovery, customer_reviews, public_media, owner_queue, admin_moderation, customer_queue, admin_dashboard, admin_plans, assistant

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    close_pool()


app = FastAPI(title="Salon Platform API", lifespan=lifespan)
add_error_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().frontend_origin.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "ok"}


# One router file per feature, one line each (docs/workflow.md).
app.include_router(me.router, prefix=API_PREFIX)
app.include_router(shop.router, prefix=API_PREFIX)
app.include_router(shop_media.router, prefix=API_PREFIX)
app.include_router(admin_shops.router, prefix=API_PREFIX)
app.include_router(services.router, prefix=API_PREFIX)
app.include_router(offers.router, prefix=API_PREFIX)
app.include_router(staff.router, prefix=API_PREFIX)
app.include_router(bookings.router, prefix=API_PREFIX)
app.include_router(notifications.router, prefix=API_PREFIX)
app.include_router(booking_confirmations.router, prefix=API_PREFIX)  # before booking_actions: its /{action} route would catch request_confirmation
app.include_router(booking_actions.router, prefix=API_PREFIX)
app.include_router(booking_changes.router, prefix=API_PREFIX)
app.include_router(checkout.router, prefix=API_PREFIX)
app.include_router(dashboard.router, prefix=API_PREFIX)
app.include_router(jobs.router, prefix=API_PREFIX)
app.include_router(reports.router, prefix=API_PREFIX)
app.include_router(owner_reviews.router, prefix=API_PREFIX)
app.include_router(shops_nearby.router, prefix=API_PREFIX)
app.include_router(customer_queue.router, prefix=API_PREFIX)
app.include_router(admin_moderation.router, prefix=API_PREFIX)
app.include_router(admin_dashboard.router, prefix=API_PREFIX)
app.include_router(customer_reviews.router, prefix=API_PREFIX)
app.include_router(shops_discovery.router, prefix=API_PREFIX)  # before shops_public: /shops/{id}/details
app.include_router(public_media.router, prefix=API_PREFIX)
app.include_router(admin_plans.router, prefix=API_PREFIX)
app.include_router(owner_queue.router, prefix=API_PREFIX)
app.include_router(assistant.router, prefix=API_PREFIX)
app.include_router(shops_public.router, prefix=API_PREFIX)  # last: /shops/{id} must not shadow /shops/me