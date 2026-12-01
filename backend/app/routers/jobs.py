"""FR-05.3 and FR-05.4 The scheduled jobs, started from outside.

  POST /api/v1/internal/jobs/run   header X-Cron-Secret: <CRON_SECRET>

Not for the website: GitHub Actions calls it every 10 minutes (.github/workflows/jobs.yml). It runs, in
this order, the jobs in app/booking_jobs.py and booking_confirmations.py:

  1. asked        customers of bookings inside the shop's confirmation_lead_hours are asked (FR-05.1)
  2. released     bookings nobody confirmed are released 30 minutes before the start (FR-05.3)
  3. no_shows     confirmed bookings nobody arrived for are recorded 30 minutes after the start (FR-05.4)

and answers with how many it did of each: `{ "asked": 0, "released": 1, "no_shows": 0 }`. Running it
more often than needed is harmless. When CRON_SECRET is empty the endpoint answers 503
`cron_not_configured`; a missing or wrong secret is 401 `invalid_cron_secret`.
"""

import secrets
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header
from psycopg import Connection
from pydantic import BaseModel

from ..booking_jobs import mark_no_shows, release_unconfirmed
from ..config import Settings, get_settings
from ..db import get_conn
from ..errors import ApiError
from .booking_confirmations import request_due_confirmations

router = APIRouter(tags=["scheduled jobs (FR-05.3, FR-05.4)"])


class JobCounts(BaseModel):
    asked: int
    released: int
    no_shows: int


@router.post("/internal/jobs/run", response_model=JobCounts)
def run_jobs(
    x_cron_secret: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    conn: Connection = Depends(get_conn),
) -> JobCounts:
    if not settings.cron_secret:
        raise ApiError(503, "cron_not_configured", "The scheduled jobs are not switched on")
    if not x_cron_secret or not secrets.compare_digest(x_cron_secret, settings.cron_secret):
        raise ApiError(401, "invalid_cron_secret", "Wrong or missing secret")
    now = datetime.now(UTC)
    return JobCounts(
        asked=request_due_confirmations(conn, now),
        released=release_unconfirmed(conn, now),
        no_shows=mark_no_shows(conn, now),
    )
