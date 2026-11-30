"""FR-01.5 Manage staff and availability: the owner's staff list, their logins and weekly schedule.

Response shapes = frontend/src/api/staff.ts (`OwnerStaff`, `StaffAvailability`, `StaffSchedule`).
Adding a staff member creates a Supabase login (email) with role staff and emails a link to set
a password. The email is the login id and cannot be changed here.
"""

import re
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from psycopg import Connection
from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..auth import CurrentUser, require_role
from ..db import get_conn
from ..errors import ApiError
from ..supabase_admin import AuthAdmin, get_auth_admin
from .shop import _load_shop_row

router = APIRouter(prefix="/shops/me/staff", tags=["staff and availability (FR-01.5)"])
OwnerOnly = Depends(require_role("owner"))

# Same limits as frontend/src/pages/owner/StaffPage.tsx.
NAME_MIN, NAME_MAX = 2, 60
ROLE_MIN, ROLE_MAX = 2, 40
MAX_SERVICES = 50
PHONE_PATTERN = re.compile(r"^01[3-9]\d{8}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
TIME_PATTERN = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
LABEL_MAX = 100
REASON_MAX = 200
MAX_BREAKS = 20
MAX_TIME_OFF = 50

# A new staff member starts with 10:00 to 20:00, closed on Friday (as in the mock).
DEFAULT_OPENS, DEFAULT_CLOSES, DEFAULT_CLOSED_DAY = "10:00", "20:00", 5


# --- models --------------------------------------------------------------------


class OwnerStaff(BaseModel):
    id: uuid.UUID
    shop_id: uuid.UUID
    user_id: uuid.UUID | None
    full_name: str
    phone: str
    email: str | None
    role_title: str
    is_active: bool
    service_ids: list[uuid.UUID]
    upcoming_count: int  # bookings still to come (pending or confirmed)


class StaffFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str
    phone: str
    role_title: str
    service_ids: list[uuid.UUID] = Field(min_length=1, max_length=MAX_SERVICES)

    @field_validator("full_name")
    @classmethod
    def check_name(cls, value: str) -> str:
        value = value.strip()
        if not NAME_MIN <= len(value) <= NAME_MAX:
            raise ValueError(f"full_name must be {NAME_MIN} to {NAME_MAX} characters")
        return value

    @field_validator("phone")
    @classmethod
    def check_phone(cls, value: str) -> str:
        # Same rule as normaliseStaffPhone in the frontend: no spaces, hyphens or +88.
        value = re.sub(r"^\+?88", "", re.sub(r"[\s-]", "", value))
        if not PHONE_PATTERN.match(value):
            raise ValueError("phone must be a Bangladeshi mobile number")
        return value

    @field_validator("role_title")
    @classmethod
    def check_role(cls, value: str) -> str:
        value = value.strip()
        if not ROLE_MIN <= len(value) <= ROLE_MAX:
            raise ValueError(f"role_title must be {ROLE_MIN} to {ROLE_MAX} characters")
        return value

    @field_validator("service_ids")
    @classmethod
    def no_duplicates(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        return list(dict.fromkeys(value))


class StaffCreate(StaffFields):
    email: str

    @field_validator("email")
    @classmethod
    def check_email(cls, value: str) -> str:
        value = value.strip().lower()
        if len(value) > 254 or not EMAIL_PATTERN.match(value):
            raise ValueError("email is not valid")
        return value


class StaffUpdate(StaffFields):
    """The email is the login id, so it is not part of an update (extra fields are refused)."""


class ActiveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    is_active: bool


def _check_time(value: str) -> str:
    if not TIME_PATTERN.match(value):
        raise ValueError("time must look like 09:30")
    return value


class HourRow(BaseModel):
    day_of_week: int = Field(ge=0, le=6)  # 0 = Sunday
    opens_at: str
    closes_at: str
    is_closed: bool

    @field_validator("opens_at", "closes_at")
    @classmethod
    def check_times(cls, value: str) -> str:
        return _check_time(value)

    @model_validator(mode="after")
    def check_order(self) -> "HourRow":
        if not self.is_closed and self.opens_at >= self.closes_at:
            raise ValueError("opens_at must be before closes_at")
        return self


class BreakRow(BaseModel):
    id: str = ""  # sent by the frontend, ignored: the server makes its own ids
    day_of_week: int | None = Field(default=None, ge=0, le=6)  # null = every working day
    starts_at: str
    ends_at: str
    label: str = Field(max_length=LABEL_MAX)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def check_times(cls, value: str) -> str:
        return _check_time(value)

    @model_validator(mode="after")
    def check_order(self) -> "BreakRow":
        if self.starts_at >= self.ends_at:
            raise ValueError("a break must end after it starts")
        return self


class TimeOffRow(BaseModel):
    id: str = ""
    starts_at: datetime
    ends_at: datetime
    reason: str = Field(max_length=REASON_MAX)

    @field_validator("starts_at", "ends_at")
    @classmethod
    def needs_zone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("send the time with a time zone (ISO 8601, UTC)")
        return value

    @model_validator(mode="after")
    def check_order(self) -> "TimeOffRow":
        if self.ends_at <= self.starts_at:
            raise ValueError("blocked time must end after it starts")
        return self


class StaffSchedule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hours: list[HourRow]
    breaks: list[BreakRow] = Field(max_length=MAX_BREAKS)
    time_off: list[TimeOffRow] = Field(max_length=MAX_TIME_OFF)

    @model_validator(mode="after")
    def check_week(self) -> "StaffSchedule":
        if sorted(row.day_of_week for row in self.hours) != list(range(7)):
            raise ValueError("hours must have exactly one row for each day 0 to 6")
        return self


class StaffAvailability(BaseModel):
    member: OwnerStaff
    schedule: StaffSchedule


# --- database helpers -----------------------------------------------------------

_STAFF_SELECT = """
    select s.id, s.shop_id, s.user_id, s.full_name, s.phone, s.email, s.role_title, s.is_active,
           coalesce((select array_agg(ss.service_id order by ss.service_id)
                       from staff_services ss where ss.staff_id = s.id), '{}') as service_ids,
           (select count(*) from bookings b
             where b.staff_id = s.id and b.status in ('pending', 'confirmed')
               and b.starts_at > now()) as upcoming_count
    from staff s
    where s.shop_id = %s
"""


def _my_shop_id(conn: Connection, user: CurrentUser) -> uuid.UUID:
    shop = _load_shop_row(conn, user.id)
    if shop is None:
        raise ApiError(404, "shop_not_found", "Create your shop first")
    return shop["id"]


def _staff_view(conn: Connection, shop_id: uuid.UUID, staff_id: uuid.UUID) -> OwnerStaff:
    row = conn.execute(_STAFF_SELECT + " and s.id = %s", (shop_id, staff_id)).fetchone()
    if row is None:
        raise ApiError(404, "staff_not_found", "This shop has no such staff member")
    return OwnerStaff(**row)


def _check_phone_free(
    conn: Connection, shop_id: uuid.UUID, phone: str, except_id: uuid.UUID | None
) -> None:
    taken = conn.execute(
        "select 1 from staff where shop_id = %s and phone = %s and id is distinct from %s",
        (shop_id, phone, except_id),
    ).fetchone()
    if taken:
        raise ApiError(409, "phone_taken", "Another staff member already uses this number")


def _check_services(conn: Connection, shop_id: uuid.UUID, service_ids: list[uuid.UUID]) -> None:
    found = conn.execute(
        "select id from services where shop_id = %s and id = any(%s)", (shop_id, service_ids)
    ).fetchall()
    if len(found) != len(service_ids):
        raise ApiError(422, "invalid_services", "Choose only services of your own shop")


def _set_services(conn: Connection, staff_id: uuid.UUID, service_ids: list[uuid.UUID]) -> None:
    conn.execute("delete from staff_services where staff_id = %s", (staff_id,))
    for service_id in service_ids:
        conn.execute(
            "insert into staff_services (staff_id, service_id) values (%s, %s)",
            (staff_id, service_id),
        )


def _schedule(conn: Connection, staff_id: uuid.UUID) -> StaffSchedule:
    hours = conn.execute(
        """
        select day_of_week, is_closed, to_char(opens_at, 'HH24:MI') as opens_at,
               to_char(closes_at, 'HH24:MI') as closes_at
        from staff_hours where staff_id = %s order by day_of_week
        """,
        (staff_id,),
    ).fetchall()
    breaks = conn.execute(
        """
        select id::text as id, day_of_week, to_char(starts_at, 'HH24:MI') as starts_at,
               to_char(ends_at, 'HH24:MI') as ends_at, label
        from staff_breaks where staff_id = %s order by day_of_week nulls first, starts_at
        """,
        (staff_id,),
    ).fetchall()
    time_off = conn.execute(
        """
        select id::text as id, starts_at, ends_at, reason
        from staff_time_off where staff_id = %s order by starts_at
        """,
        (staff_id,),
    ).fetchall()
    return StaffSchedule(hours=hours, breaks=breaks, time_off=time_off)


# --- endpoints ------------------------------------------------------------------


@router.get("", response_model=list[OwnerStaff])
def list_staff(
    user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)
) -> list[OwnerStaff]:
    shop_id = _my_shop_id(conn, user)
    rows = conn.execute(_STAFF_SELECT + " order by s.created_at, s.full_name", (shop_id,)).fetchall()
    return [OwnerStaff(**row) for row in rows]


@router.post("", response_model=OwnerStaff, status_code=201)
def create_staff(
    body: StaffCreate,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    auth_admin: AuthAdmin = Depends(get_auth_admin),
) -> OwnerStaff:
    shop_id = _my_shop_id(conn, user)
    _check_phone_free(conn, shop_id, body.phone, None)
    _check_services(conn, shop_id, body.service_ids)

    login_id = auth_admin.create_user(body.email, body.full_name, body.phone)
    try:
        updated = conn.execute(
            "update public.profiles set role = 'staff' where id = %s", (login_id,)
        ).rowcount
        if updated != 1:
            raise ApiError(502, "profile_missing", "The login was created without a profile")
        staff_id = conn.execute(
            """
            insert into staff (shop_id, user_id, full_name, phone, email, role_title)
            values (%s, %s, %s, %s, %s, %s) returning id
            """,
            (shop_id, login_id, body.full_name, body.phone, body.email, body.role_title),
        ).fetchone()["id"]
        _set_services(conn, staff_id, body.service_ids)
        for day in range(7):
            conn.execute(
                "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at, is_closed) "
                "values (%s, %s, %s, %s, %s)",
                (staff_id, day, DEFAULT_OPENS, DEFAULT_CLOSES, day == DEFAULT_CLOSED_DAY),
            )
        conn.commit()
    except Exception as error:
        conn.rollback()
        auth_admin.delete_user(login_id)  # no login without a staff record
        if isinstance(error, UniqueViolation):
            raise ApiError(
                409, "phone_taken", "Another staff member already uses this number"
            ) from error
        raise

    # If the email cannot be sent the staff member can still use "Forgot password" on the login page.
    auth_admin.send_password_link(body.email)
    return _staff_view(conn, shop_id, staff_id)


@router.put("/{staff_id}", response_model=OwnerStaff)
def update_staff(
    staff_id: uuid.UUID,
    body: StaffUpdate,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> OwnerStaff:
    shop_id = _my_shop_id(conn, user)
    current = _staff_view(conn, shop_id, staff_id)
    _check_phone_free(conn, shop_id, body.phone, staff_id)
    _check_services(conn, shop_id, body.service_ids)

    try:
        conn.execute(
            "update staff set full_name = %s, phone = %s, role_title = %s where id = %s",
            (body.full_name, body.phone, body.role_title, staff_id),
        )
    except UniqueViolation as error:
        raise ApiError(409, "phone_taken", "Another staff member already uses this number") from error
    _set_services(conn, staff_id, body.service_ids)
    if current.user_id:  # keep the staff member's own profile in step
        conn.execute(
            "update public.profiles set full_name = %s, phone = %s where id = %s",
            (body.full_name, body.phone, current.user_id),
        )
    return _staff_view(conn, shop_id, staff_id)


@router.put("/{staff_id}/active", response_model=OwnerStaff)
def set_active(
    staff_id: uuid.UUID,
    body: ActiveBody,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
    auth_admin: AuthAdmin = Depends(get_auth_admin),
) -> OwnerStaff:
    shop_id = _my_shop_id(conn, user)
    current = _staff_view(conn, shop_id, staff_id)
    if current.user_id:  # a deactivated staff member cannot log in again
        auth_admin.set_banned(current.user_id, not body.is_active)
    conn.execute("update staff set is_active = %s where id = %s", (body.is_active, staff_id))
    return _staff_view(conn, shop_id, staff_id)


@router.get("/{staff_id}/availability", response_model=StaffAvailability)
def get_availability(
    staff_id: uuid.UUID, user: CurrentUser = OwnerOnly, conn: Connection = Depends(get_conn)
) -> StaffAvailability:
    shop_id = _my_shop_id(conn, user)
    member = _staff_view(conn, shop_id, staff_id)
    return StaffAvailability(member=member, schedule=_schedule(conn, staff_id))


@router.put("/{staff_id}/schedule", response_model=StaffSchedule)
def save_schedule(
    staff_id: uuid.UUID,
    body: StaffSchedule,
    user: CurrentUser = OwnerOnly,
    conn: Connection = Depends(get_conn),
) -> StaffSchedule:
    """Replaces the whole schedule. It applies to new bookings; bookings already made stay."""
    shop_id = _my_shop_id(conn, user)
    _staff_view(conn, shop_id, staff_id)  # 404 for a staff member of another shop

    conn.execute("delete from staff_hours where staff_id = %s", (staff_id,))
    for row in body.hours:
        conn.execute(
            "insert into staff_hours (staff_id, day_of_week, opens_at, closes_at, is_closed) "
            "values (%s, %s, %s, %s, %s)",
            (staff_id, row.day_of_week, row.opens_at, row.closes_at, row.is_closed),
        )
    conn.execute("delete from staff_breaks where staff_id = %s", (staff_id,))
    for item in body.breaks:
        conn.execute(
            "insert into staff_breaks (staff_id, day_of_week, starts_at, ends_at, label) "
            "values (%s, %s, %s, %s, %s)",
            (staff_id, item.day_of_week, item.starts_at, item.ends_at, item.label.strip()),
        )
    conn.execute("delete from staff_time_off where staff_id = %s", (staff_id,))
    for block in body.time_off:
        conn.execute(
            "insert into staff_time_off (staff_id, starts_at, ends_at, reason) "
            "values (%s, %s, %s, %s)",
            (staff_id, block.starts_at, block.ends_at, block.reason.strip()),
        )
    return _schedule(conn, staff_id)
