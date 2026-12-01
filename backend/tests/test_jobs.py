"""FR-05.3 and FR-05.4 The endpoint that runs the scheduled jobs."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import Settings, get_settings
from app.main import app

from .conftest import create_user
from .test_booking_changes import add_booking, row
from .test_checkout import world

URL = "/api/v1/internal/jobs/run"
SECRET = "a-long-random-test-secret"


@pytest.fixture
def secret_on():
    app.dependency_overrides[get_settings] = lambda: Settings(cron_secret=SECRET)
    yield
    app.dependency_overrides.pop(get_settings, None)


def minutes(n):
    return datetime.now(UTC) + timedelta(minutes=n)


def test_switched_off_without_a_secret(client):
    app.dependency_overrides[get_settings] = lambda: Settings(cron_secret="")
    try:
        response = client.post(URL, headers={"X-Cron-Secret": ""})
    finally:
        app.dependency_overrides.pop(get_settings, None)
    assert response.status_code == 503 and response.json()["code"] == "cron_not_configured"


def test_wrong_or_missing_secret_is_refused(client, secret_on):
    assert client.post(URL).status_code == 401
    wrong = client.post(URL, headers={"X-Cron-Secret": "nope"})
    assert wrong.status_code == 401 and wrong.json()["code"] == "invalid_cron_secret"


def test_a_normal_user_cannot_run_it(client, secret_on):
    _, headers = create_user("owner", "Owner")
    assert client.post(URL, headers=headers).status_code == 401


def test_it_runs_all_three_jobs(client, secret_on):
    w = world()
    mina, _ = create_user("customer", "Mina")
    ask = add_booking(w, mina, starts_at=minutes(90), minutes=5)  # inside the 2 h lead time
    release = add_booking(w, mina, starts_at=minutes(20), minutes=5, requested=True)
    no_show = add_booking(w, mina, starts_at=minutes(-60), minutes=5)

    response = client.post(URL, headers={"X-Cron-Secret": SECRET})
    assert response.status_code == 200
    assert response.json() == {"asked": 1, "released": 1, "no_shows": 1}
    assert row(release)[0] == "cancelled" and row(release)[3] == "system"
    assert row(no_show)[0] == "no_show"
    assert row(ask)[0] == "confirmed"

    again = client.post(URL, headers={"X-Cron-Secret": SECRET})
    assert again.json() == {"asked": 0, "released": 0, "no_shows": 0}
