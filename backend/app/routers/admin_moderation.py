"""FR-10.2 The admin moderates reported reviews and complaints; every decision is audited.

Response shape = frontend/src/mocks/adminModeration.ts (`Moderation`), so wiring is only a swap.

  GET  /api/v1/admin/moderation                          admin    reports, complaints, audit log
  POST /api/v1/admin/moderation/reports/{id}/handle      admin    { decision: keep | hide }
  POST /api/v1/admin/moderation/complaints/{id}/handle   admin    { decision: start | resolve | reject,
                                                                   resolution }
  POST /api/v1/shops/me/reviews/{id}/report              owner    { reason }   (files a report)
  POST /api/v1/me/bookings/{id}/complaint                customer { complaint_type, description }

Every admin POST answers with the whole `Moderation` again (the page replaces its data).
  * keep: the report is `dismissed`. hide: the report is `review_hidden`, the review gets
    `is_hidden` (it leaves the public page, the owner's list and the shop rating) and the other open
    reports of the same review are closed the same way.
  * start: an `open` complaint becomes `in_review`. resolve and reject: from `open` or `in_review`;
    the resolution text (1 to 500 characters) is required, else 400 `resolution_required`.
  * Anything else gives 409 `invalid_status`; an unknown id 404 `report_not_found` or
    `complaint_not_found`. Each decision writes an `audit_logs` row (action `report_dismissed`,
    `review_hidden`, `complaint_in_review`, `complaint_resolved`, `complaint_rejected`; details
    `{ target, note }`). The audit list also shows the shop decisions of FR-10.1 (`shop.approve` ...)
    as `shop_approved`, `shop_rejected`, `shop_suspended`. It holds the latest 100 entries.
  * A report is one per reporter and review (409 `already_reported`); a review of another shop is
    404 `review_not_found`. A complaint needs a booking of the customer (404 `booking_not_found`)
    and the description is 1 to 500 characters.
"""

import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from .customer_reviews import refresh_shop_rating
from .owner_reviews import _my_shop

router = APIRouter(tags=["moderation (FR-10.2)"])
AdminOnly = Depends(require_role("admin"))
OwnerOnly = Depends(require_role("owner"))
CustomerOnly = Depends(require_role("customer"))

TEXT_MAX = 500
LIST_MAX = 100
SHOP_ACTIONS = {
    "shop.approve": "shop_approved",
    "shop.reject": "shop_rejected",
    "shop.suspend": "shop_suspended",
}


class ReviewReport(BaseModel):
    id: uuid.UUID
    review_id: uuid.UUID
    reported_by: uuid.UUID
    reason: str
    status: str
    handled_by: uuid.UUID | None
    handled_at: str | None
    created_at: str
    reporter_name: str
    customer_name: str
    shop_name: str
    rating: int
    comment: str


class Complaint(BaseModel):
    id: uuid.UUID
    booking_id: uuid.UUID
    customer_id: uuid.UUID
    complaint_type: str
    description: str
    status: str
    resolution: str | None
    handled_by: uuid.UUID | None
    handled_at: str | None
    created_at: str
    customer_name: str
    shop_name: str
    booking_starts_at: str
    total_poisha: int
    paid_poisha: int


class AuditDetails(BaseModel):
    target: str
    note: str


class AuditLog(BaseModel):
    id: uuid.UUID
    actor_id: uuid.UUID
    actor_name: str
    action: str
    entity_type: str
    entity_id: uuid.UUID
    details: AuditDetails
    created_at: str


class Moderation(BaseModel):
    reports: list[ReviewReport]
    complaints: list[Complaint]
    audit: list[AuditLog]


class ReportDecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["keep", "hide"]


class ComplaintDecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["start", "resolve", "reject"]
    resolution: str = Field(default="", max_length=TEXT_MAX * 2)


class ReportBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    reason: str = Field(min_length=1, max_length=TEXT_MAX)


class ComplaintBody(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    complaint_type: Literal["dispute", "refund"]
    description: str = Field(min_length=1, max_length=TEXT_MAX)


def _z(value: datetime | None) -> str | None:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value else None


# --- reading -------------------------------------------------------------------------


def _moderation(conn: Connection) -> Moderation:
    reports = conn.execute(
        """
        select rr.id, rr.review_id, rr.reported_by, rr.reason, rr.status, rr.handled_by,
               rr.handled_at, rr.created_at, rp.full_name as reporter_name,
               cp.full_name as customer_name, sh.name as shop_name, r.rating, r.comment
        from review_reports rr
        join reviews r on r.id = rr.review_id
        join shops sh on sh.id = r.shop_id
        join profiles rp on rp.id = rr.reported_by
        join profiles cp on cp.id = r.customer_id
        order by (rr.status = 'open') desc, rr.created_at desc, rr.id limit %s
        """,
        (LIST_MAX,),
    ).fetchall()
    complaints = conn.execute(
        """
        select c.id, c.booking_id, c.customer_id, c.complaint_type, c.description, c.status,
               c.resolution, c.handled_by, c.handled_at, c.created_at,
               p.full_name as customer_name, sh.name as shop_name,
               b.starts_at as booking_starts_at, b.total_poisha, b.paid_poisha
        from complaints c
        join bookings b on b.id = c.booking_id
        join shops sh on sh.id = b.shop_id
        join profiles p on p.id = c.customer_id
        order by (c.status in ('open', 'in_review')) desc, c.created_at desc, c.id limit %s
        """,
        (LIST_MAX,),
    ).fetchall()
    audit = conn.execute(
        """
        select a.id, a.actor_id, p.full_name as actor_name, a.action, a.entity_type, a.entity_id,
               a.details, a.created_at, sh.name as shop_name
        from audit_logs a
        join profiles p on p.id = a.actor_id
        left join shops sh on a.entity_type = 'shop' and sh.id = a.entity_id
        where a.entity_id is not null and a.actor_id is not null
          and (a.entity_type in ('review_report', 'complaint') or a.action = any(%s))
        order by a.created_at desc, a.id limit %s
        """,
        (list(SHOP_ACTIONS), LIST_MAX),
    ).fetchall()
    return Moderation(
        reports=[
            ReviewReport(
                **{k: v for k, v in row.items() if k not in ("handled_at", "created_at")},
                handled_at=_z(row["handled_at"]),
                created_at=_z(row["created_at"]),
            )
            for row in reports
        ],
        complaints=[
            Complaint(
                **{
                    k: v
                    for k, v in row.items()
                    if k not in ("handled_at", "created_at", "booking_starts_at")
                },
                handled_at=_z(row["handled_at"]),
                created_at=_z(row["created_at"]),
                booking_starts_at=_z(row["booking_starts_at"]),
            )
            for row in complaints
        ],
        audit=[
            AuditLog(
                id=row["id"],
                actor_id=row["actor_id"],
                actor_name=row["actor_name"],
                action=SHOP_ACTIONS.get(row["action"], row["action"]),
                entity_type=row["entity_type"],
                entity_id=row["entity_id"],
                details=AuditDetails(
                    target=row.get("shop_name") or row["details"].get("target", ""),
                    note=str(row["details"].get("reason") or row["details"].get("note") or ""),
                ),
                created_at=_z(row["created_at"]),
            )
            for row in audit
        ],
    )


def _log(conn, admin, action, entity_type, entity_id, target, note) -> None:
    conn.execute(
        "insert into audit_logs (actor_id, action, entity_type, entity_id, details) "
        "values (%s, %s, %s, %s, %s)",
        (admin.id, action, entity_type, entity_id, Jsonb({"target": target, "note": note})),
    )


@router.get("/admin/moderation", response_model=Moderation, dependencies=[AdminOnly])
def get_moderation(conn: Connection = Depends(get_conn)) -> Moderation:
    return _moderation(conn)


# --- admin decisions -------------------------------------------------------------------


@router.post("/admin/moderation/reports/{report_id}/handle", response_model=Moderation)
def handle_report(
    report_id: uuid.UUID,
    body: ReportDecisionBody,
    admin: CurrentUser = AdminOnly,
    conn: Connection = Depends(get_conn),
) -> Moderation:
    status = "review_hidden" if body.decision == "hide" else "dismissed"
    # The status check is part of the update, so two admins cannot both decide.
    done = conn.execute(
        """
        update review_reports set status = %s, handled_by = %s, handled_at = now()
        where id = %s and status = 'open' returning review_id
        """,
        (status, admin.id, report_id),
    ).fetchone()
    if done is None:
        exists = conn.execute("select 1 from review_reports where id = %s", (report_id,)).fetchone()
        if exists is None:
            raise ApiError(404, "report_not_found", "Report not found")
        raise ApiError(409, "invalid_status", "This report was already handled")
    shop = conn.execute(
        "select sh.id, sh.name from reviews r join shops sh on sh.id = r.shop_id where r.id = %s",
        (done["review_id"],),
    ).fetchone()
    assert shop is not None
    if body.decision == "hide":
        conn.execute("update reviews set is_hidden = true where id = %s", (done["review_id"],))
        conn.execute(
            """
            update review_reports set status = 'review_hidden', handled_by = %s, handled_at = now()
            where review_id = %s and status = 'open'
            """,
            (admin.id, done["review_id"]),
        )
        refresh_shop_rating(conn, shop["id"])
    action = "review_hidden" if body.decision == "hide" else "report_dismissed"
    _log(conn, admin, action, "review_report", report_id, shop["name"], "")
    return _moderation(conn)


@router.post("/admin/moderation/complaints/{complaint_id}/handle", response_model=Moderation)
def handle_complaint(
    complaint_id: uuid.UUID,
    body: ComplaintDecisionBody,
    admin: CurrentUser = AdminOnly,
    conn: Connection = Depends(get_conn),
) -> Moderation:
    note = body.resolution.strip()
    if body.decision != "start":
        if not note:
            raise ApiError(400, "resolution_required", "Write what was decided")
        if len(note) > TEXT_MAX:
            raise ApiError(400, "resolution_too_long", f"At most {TEXT_MAX} characters")
    else:
        note = ""
    status, action, allowed = {
        "start": ("in_review", "complaint_in_review", ("open",)),
        "resolve": ("resolved", "complaint_resolved", ("open", "in_review")),
        "reject": ("rejected", "complaint_rejected", ("open", "in_review")),
    }[body.decision]
    done = conn.execute(
        """
        update complaints set status = %s, resolution = %s, handled_by = %s, handled_at = now()
        where id = %s and status = any(%s) returning customer_id
        """,
        (status, note or None, admin.id, complaint_id, list(allowed)),
    ).fetchone()
    if done is None:
        exists = conn.execute("select 1 from complaints where id = %s", (complaint_id,)).fetchone()
        if exists is None:
            raise ApiError(404, "complaint_not_found", "Complaint not found")
        raise ApiError(409, "invalid_status", "This complaint cannot be changed that way")
    who = conn.execute("select full_name from profiles where id = %s", (done["customer_id"],)).fetchone()
    assert who is not None
    _log(conn, admin, action, "complaint", complaint_id, who["full_name"], note)
    return _moderation(conn)


# --- filing (owner reports a review, customer complains) ---------------------------------


@router.post("/shops/me/reviews/{review_id}/report", status_code=201)
def report_review(
    review_id: uuid.UUID,
    body: ReportBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> dict:
    shop = _my_shop(conn, user)
    found = conn.execute(
        "select 1 from reviews where id = %s and shop_id = %s and not is_hidden",
        (review_id, shop["id"]),
    ).fetchone()
    if found is None:
        raise ApiError(404, "review_not_found", "Review not found")
    # One report per reporter and review. Reports are filed one at a time by a person, so a plain
    # check is enough (the table has no unique index and an old migration is not edited).
    conn.execute("select pg_advisory_xact_lock(hashtext(%s))", (f"report:{review_id}:{user.id}",))
    again = conn.execute(
        "select 1 from review_reports where review_id = %s and reported_by = %s",
        (review_id, user.id),
    ).fetchone()
    if again is not None:
        raise ApiError(409, "already_reported", "You already reported this review")
    row = conn.execute(
        "insert into review_reports (review_id, reported_by, reason) values (%s, %s, %s) "
        "returning id",
        (review_id, user.id, body.reason),
    ).fetchone()
    assert row is not None
    return {"id": str(row["id"]), "status": "open"}


@router.post("/me/bookings/{booking_id}/complaint", status_code=201)
def file_complaint(
    booking_id: uuid.UUID,
    body: ComplaintBody,
    user: CurrentUser = CustomerOnly,
    conn: Connection = Depends(get_conn),
) -> dict:
    found = conn.execute(
        "select 1 from bookings where id = %s and customer_id = %s", (booking_id, user.id)
    ).fetchone()
    if found is None:
        raise ApiError(404, "booking_not_found", "Booking not found")
    row = conn.execute(
        "insert into complaints (booking_id, customer_id, complaint_type, description) "
        "values (%s, %s, %s, %s) returning id",
        (booking_id, user.id, body.complaint_type, body.description),
    ).fetchone()
    assert row is not None
    return {"id": str(row["id"]), "status": "open"}
