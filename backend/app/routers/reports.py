"""FR-09.2 Booking and earnings report: the owner picks a period and downloads it as CSV.

Response shape = frontend/src/api/reports.ts (`BookingReport`).

  GET /api/v1/shops/me/reports?from=YYYY-MM-DD&to=YYYY-MM-DD        owner    the report (JSON)
  GET /api/v1/shops/me/reports/file?from=YYYY-MM-DD&to=YYYY-MM-DD   owner    the same report as CSV

`from` and `to` are Dhaka calendar days, both included. 400 answers, each with a `code`:
  invalid_range   a date is missing or badly written, or `from` is after `to`
  too_long        more than 92 days
  future          `to` is after today

Earnings = total price of the completed bookings, after offers (the same rule as the dashboard).
Cancelled, no-show and still open bookings are counted but earn nothing. The by-service lines
count the services of completed bookings at their price before offers.
"""

import re
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field

from ..auth import CurrentUser, require_role
from ..booking_rules import DHAKA
from ..db import get_conn
from ..errors import ApiError
from .bookings import _z
from .shop import _load_shop_row

router = APIRouter(tags=["booking and earnings report (FR-09.2)"])
OwnerOnly = Depends(require_role("owner"))

MAX_RANGE_DAYS = 92  # the same number as MAX_RANGE_DAYS in frontend/src/api/reports.ts
BOM = b"\xef\xbb\xbf"  # makes Excel read the file as UTF-8


# --- models --------------------------------------------------------------------


class ReportDay(BaseModel):
    day: str  # a Dhaka day, 'YYYY-MM-DD'
    bookings: int
    completed: int
    cancelled: int
    no_show: int
    earnings_poisha: int


class ReportService(BaseModel):
    service_name: str
    count: int
    amount_poisha: int  # before offers


class BookingReport(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    shop_name: str
    from_: str = Field(alias="from")
    to: str
    generated_at: str
    total_count: int
    completed_count: int
    cancelled_count: int
    no_show_count: int
    open_count: int
    earnings_poisha: int
    discount_poisha: int
    days: list[ReportDay]
    services: list[ReportService]


# --- the period ----------------------------------------------------------------


def _parse_day(value: str | None) -> date:
    if value is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ApiError(400, "invalid_range", "Write both dates as YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ApiError(400, "invalid_range", "Write both dates as YYYY-MM-DD") from None


def _period(from_: str | None, to: str | None) -> tuple[date, date]:
    start, end = _parse_day(from_), _parse_day(to)
    if start > end:
        raise ApiError(400, "invalid_range", "The first day must not be after the last day")
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise ApiError(400, "too_long", f"A report covers at most {MAX_RANGE_DAYS} days")
    if end > datetime.now(UTC).astimezone(DHAKA).date():
        raise ApiError(400, "future", "The last day must not be after today")
    return start, end


def _day_start(day: date) -> datetime:
    """Start of a Dhaka calendar day, in UTC."""
    return datetime(day.year, day.month, day.day, tzinfo=DHAKA).astimezone(UTC)


# --- the report ----------------------------------------------------------------


def _build_report(conn: Connection, user: CurrentUser, from_: str | None, to: str | None) -> BookingReport:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    start, end = _period(from_, to)
    first, after_last = _day_start(start), _day_start(end + timedelta(days=1))

    rows = conn.execute(
        """
        select starts_at, status, total_poisha, discount_poisha
        from bookings
        where shop_id = %s and starts_at >= %s and starts_at < %s
        """,
        (shop["id"], first, after_last),
    ).fetchall()

    counts = {"completed": 0, "cancelled": 0, "no_show": 0, "open": 0}
    earnings = discounts = 0
    per_day: dict[str, dict[str, int]] = {}
    for row in rows:
        day = row["starts_at"].astimezone(DHAKA).date().isoformat()
        line = per_day.setdefault(
            day, {"bookings": 0, "completed": 0, "cancelled": 0, "no_show": 0, "earnings_poisha": 0}
        )
        line["bookings"] += 1
        status = row["status"]
        if status == "completed":
            counts["completed"] += 1
            line["completed"] += 1
            earnings += row["total_poisha"]
            discounts += row["discount_poisha"]
            line["earnings_poisha"] += row["total_poisha"]
        elif status in ("cancelled", "no_show"):
            counts[status] += 1
            line[status] += 1
        else:  # pending, confirmed, arrived, in_service
            counts["open"] += 1

    lines = conn.execute(
        """
        select s.name as service_name, count(*)::int as n, sum(bi.price_poisha)::int as amount
        from booking_items bi
        join bookings b on b.id = bi.booking_id
        join services s on s.id = bi.service_id
        where b.shop_id = %s and b.status = 'completed'
          and b.starts_at >= %s and b.starts_at < %s
        group by s.name
        """,
        (shop["id"], first, after_last),
    ).fetchall()
    # Biggest amount first; the same amount is ordered by name, so the answer never jumps around.
    lines.sort(key=lambda line: (-line["amount"], line["service_name"]))

    return BookingReport(
        shop_name=shop["name"],
        from_=start.isoformat(),
        to=end.isoformat(),
        generated_at=_z(datetime.now(UTC)),
        total_count=len(rows),
        completed_count=counts["completed"],
        cancelled_count=counts["cancelled"],
        no_show_count=counts["no_show"],
        open_count=counts["open"],
        earnings_poisha=earnings,
        discount_poisha=discounts,
        days=[ReportDay(day=day, **per_day[day]) for day in sorted(per_day)],
        services=[
            ReportService(service_name=line["service_name"], count=line["n"], amount_poisha=line["amount"])
            for line in lines
        ],
    )


# --- the CSV file --------------------------------------------------------------


def _cell(value: str | int) -> str:
    """A cell that starts with = + - @ (or a tab or return) can run as a formula when the file
    is opened in Excel, so an apostrophe goes in front of it. Quotes are doubled, as CSV needs."""
    text = str(value)
    if re.match(r"[=+\-@\t\r]", text):
        text = "'" + text
    if re.search(r'[",\n\r]', text):
        text = '"' + text.replace('"', '""') + '"'
    return text


def _taka(poisha: int) -> str:
    return f"{poisha // 100}.{poisha % 100:02d}"


def report_to_csv(report: BookingReport) -> str:
    """The report as CSV text, the same rows as reportToCsv in frontend/src/api/reports.ts.
    The words are English so the file reads the same on every computer; amounts are in taka."""
    lines: list[list[str | int]] = [
        ["Booking and earnings report"],
        ["Shop", report.shop_name],
        ["From", report.from_],
        ["To", report.to],
        ["Created at (UTC)", report.generated_at],
        [],
        ["Summary"],
        ["Bookings", report.total_count],
        ["Completed", report.completed_count],
        ["Cancelled", report.cancelled_count],
        ["No-shows", report.no_show_count],
        ["Still open", report.open_count],
        ["Earnings (BDT)", _taka(report.earnings_poisha)],
        ["Offer discounts on finished bookings (BDT)", _taka(report.discount_poisha)],
        [],
        ["By day"],
        ["Date", "Bookings", "Completed", "Cancelled", "No-shows", "Earnings (BDT)"],
        *(
            [d.day, d.bookings, d.completed, d.cancelled, d.no_show, _taka(d.earnings_poisha)]
            for d in report.days
        ),
        [],
        ["By service (finished bookings)"],
        ["Service", "Bookings", "Amount before offers (BDT)"],
        *([s.service_name, s.count, _taka(s.amount_poisha)] for s in report.services),
    ]
    return "\r\n".join(",".join(_cell(value) for value in line) for line in lines)


# --- endpoints -----------------------------------------------------------------


@router.get("/shops/me/reports", response_model=BookingReport)
def get_report(
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> BookingReport:
    return _build_report(conn, user, from_, to)


@router.get("/shops/me/reports/file")
def download_report(
    from_: str | None = Query(default=None, alias="from"),
    to: str | None = None,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> Response:
    report = _build_report(conn, user, from_, to)
    return Response(
        content=BOM + report_to_csv(report).encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="report-{report.from_}-to-{report.to}.csv"'
        },
    )
