"""FR-10.3 Commission and subscription plans (admin only).

Response shape = frontend/src/api/adminPlans.ts (`CommissionPlan`). The list calls answer with the
whole list after the change, like the mock does, so the page needs no second request.

  GET  /api/v1/admin/plans
  POST /api/v1/admin/plans                      { name, plan_type, commission_percent, monthly_fee_poisha }
  PUT  /api/v1/admin/plans/{plan_id}            the same body; the plan type of an existing plan never changes
  PUT  /api/v1/admin/plans/{plan_id}/active     { is_active }
  PUT  /api/v1/admin/shops/{shop_id}/plan       { plan_id | null }   (gives a shop a plan, or takes it away)

A `commission` plan has `commission_percent` (0 to 100, two decimals) and no fee; a `subscription` plan
has `monthly_fee_poisha` (a whole number, 0 or more) and no percent. The name is 1 to 80 characters and
unique, whatever the letter case. Every change writes a row to `audit_logs` (`plan.create`,
`plan.update`, `plan.activate`, `plan.deactivate`, `shop.plan_assign`).

Errors: 400 `invalid_value` (the number is missing or out of range, or the type does not fit the
plan), 400 `name_required`, 404 `plan_not_found`, 404 `shop_not_found`, 409 `name_taken`,
409 `plan_inactive` (only an active plan can be given to a shop).

Not done: nothing takes the commission or the fee from the money yet; the plan is only recorded on the shop.
"""

import uuid
from datetime import UTC
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError

router = APIRouter(tags=["commission and subscription plans (FR-10.3)"])
AdminOnly = Depends(require_role("admin"))

NAME_MAX = 80
PlanType = Literal["commission", "subscription"]

_SELECT = "select id, name, plan_type, commission_percent, monthly_fee_poisha, is_active, created_at from commission_plans"


class CommissionPlan(BaseModel):
    id: uuid.UUID
    name: str
    plan_type: PlanType
    commission_percent: float | None
    monthly_fee_poisha: int | None
    is_active: bool
    created_at: str


class PlanBody(BaseModel):
    name: str
    plan_type: PlanType
    commission_percent: float | None = None
    monthly_fee_poisha: int | None = None


class ActiveBody(BaseModel):
    is_active: bool


class ShopPlanBody(BaseModel):
    plan_id: uuid.UUID | None


class ShopPlan(BaseModel):
    shop_id: uuid.UUID
    plan_id: uuid.UUID | None


def _plans(conn: Connection) -> list[CommissionPlan]:
    rows = conn.execute(f"{_SELECT} order by created_at, id").fetchall()
    return [
        CommissionPlan(
            id=row["id"],
            name=row["name"],
            plan_type=row["plan_type"],
            commission_percent=float(row["commission_percent"]) if row["commission_percent"] is not None else None,
            monthly_fee_poisha=row["monthly_fee_poisha"],
            is_active=row["is_active"],
            created_at=row["created_at"].astimezone(UTC).isoformat().replace("+00:00", "Z"),
        )
        for row in rows
    ]


def _checked(body: PlanBody, plan_type: str) -> tuple[str, Decimal | None, int | None]:
    """The trimmed name and the one value that fits the plan type (the other is stored as null)."""
    name = body.name.strip()
    if not name:
        raise ApiError(400, "name_required", "Give the plan a name")
    if len(name) > NAME_MAX:
        raise ApiError(400, "invalid_value", f"The name can have at most {NAME_MAX} characters")
    if plan_type == "commission":
        percent = body.commission_percent
        if percent is None or not 0 <= percent <= 100:
            raise ApiError(400, "invalid_value", "A commission plan needs a percent from 0 to 100")
        return name, Decimal(str(round(percent, 2))), None
    fee = body.monthly_fee_poisha
    if fee is None or fee < 0:
        raise ApiError(400, "invalid_value", "A subscription plan needs a monthly fee of 0 or more")
    return name, None, fee


def _name_free(conn: Connection, name: str, own_id: uuid.UUID | None = None) -> None:
    taken = conn.execute(
        "select 1 from commission_plans where lower(name) = lower(%s) and id is distinct from %s", (name, own_id)
    ).fetchone()
    if taken:
        raise ApiError(409, "name_taken", "Another plan already has this name")


def _audit(conn: Connection, admin: CurrentUser, action: str, entity: str, entity_id: uuid.UUID, details: dict) -> None:
    conn.execute(
        "insert into audit_logs (actor_id, action, entity_type, entity_id, details) values (%s, %s, %s, %s, %s)",
        (admin.id, action, entity, entity_id, Jsonb(details)),
    )


@router.get("/admin/plans", response_model=list[CommissionPlan])
def list_plans(admin: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)) -> list[CommissionPlan]:
    return _plans(conn)


@router.post("/admin/plans", response_model=list[CommissionPlan], status_code=201)
def create_plan(body: PlanBody, admin: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)) -> list[CommissionPlan]:
    name, percent, fee = _checked(body, body.plan_type)
    _name_free(conn, name)
    plan_id = conn.execute(
        "insert into commission_plans (name, plan_type, commission_percent, monthly_fee_poisha) "
        "values (%s, %s, %s, %s) returning id",
        (name, body.plan_type, percent, fee),
    ).fetchone()["id"]
    _audit(conn, admin, "plan.create", "commission_plan", plan_id, {"name": name, "plan_type": body.plan_type})
    return _plans(conn)


def _existing(conn: Connection, plan_id: uuid.UUID) -> dict:
    row = conn.execute(f"{_SELECT} where id = %s for update", (plan_id,)).fetchone()
    if row is None:
        raise ApiError(404, "plan_not_found", "Plan not found")
    return row


@router.put("/admin/plans/{plan_id}", response_model=list[CommissionPlan])
def update_plan(
    plan_id: uuid.UUID, body: PlanBody, admin: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)
) -> list[CommissionPlan]:
    plan = _existing(conn, plan_id)
    if body.plan_type != plan["plan_type"]:
        raise ApiError(400, "invalid_value", "The type of a plan cannot be changed")
    name, percent, fee = _checked(body, plan["plan_type"])
    _name_free(conn, name, plan_id)
    conn.execute(
        "update commission_plans set name = %s, commission_percent = %s, monthly_fee_poisha = %s where id = %s",
        (name, percent, fee, plan_id),
    )
    _audit(
        conn, admin, "plan.update", "commission_plan", plan_id,
        {"from": {"name": plan["name"], "commission_percent": str(plan["commission_percent"]),
                  "monthly_fee_poisha": plan["monthly_fee_poisha"]},
         "to": {"name": name, "commission_percent": str(percent), "monthly_fee_poisha": fee}},
    )
    return _plans(conn)


@router.put("/admin/plans/{plan_id}/active", response_model=list[CommissionPlan])
def set_plan_active(
    plan_id: uuid.UUID, body: ActiveBody, admin: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)
) -> list[CommissionPlan]:
    plan = _existing(conn, plan_id)
    if plan["is_active"] != body.is_active:
        conn.execute("update commission_plans set is_active = %s where id = %s", (body.is_active, plan_id))
        _audit(conn, admin, "plan.activate" if body.is_active else "plan.deactivate", "commission_plan", plan_id,
               {"name": plan["name"]})
    return _plans(conn)


@router.put("/admin/shops/{shop_id}/plan", response_model=ShopPlan)
def set_shop_plan(
    shop_id: uuid.UUID, body: ShopPlanBody, admin: CurrentUser = AdminOnly, conn: Connection = Depends(get_conn)
) -> ShopPlan:
    """Gives a shop a plan (an active one), or takes its plan away with `plan_id` null.
    Shops that are still drafts are not the admin's to see, so they answer 404 like the other admin calls."""
    shop = conn.execute(
        "select id, commission_plan_id from shops where id = %s and status <> 'draft' for update", (shop_id,)
    ).fetchone()
    if shop is None:
        raise ApiError(404, "shop_not_found", "Shop not found")
    if body.plan_id is not None:
        plan = conn.execute("select is_active from commission_plans where id = %s", (body.plan_id,)).fetchone()
        if plan is None:
            raise ApiError(404, "plan_not_found", "Plan not found")
        if not plan["is_active"]:
            raise ApiError(409, "plan_inactive", "Only an active plan can be given to a shop")
    if shop["commission_plan_id"] != body.plan_id:
        conn.execute("update shops set commission_plan_id = %s where id = %s", (body.plan_id, shop_id))
        _audit(
            conn, admin, "shop.plan_assign", "shop", shop_id,
            {"from": str(shop["commission_plan_id"]) if shop["commission_plan_id"] else None,
             "to": str(body.plan_id) if body.plan_id else None},
        )
    return ShopPlan(shop_id=shop_id, plan_id=body.plan_id)
