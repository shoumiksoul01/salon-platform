"""Logins on Supabase Auth, managed with the admin API (service role key).

Used by FR-01.5: the shop owner adds a staff member, the backend creates the login and
Supabase emails the staff member a link to set a password (the Reset password page).
"""

import uuid

import httpx
from fastapi import Depends

from .config import Settings, get_settings
from .errors import ApiError


class AuthAdmin:
    def __init__(self, settings: Settings) -> None:
        self._base = settings.supabase_url.rstrip("/")
        self._key = settings.supabase_service_role_key
        first_origin = settings.frontend_origin.split(",")[0].strip().rstrip("/")
        self._reset_url = f"{first_origin}/reset-password"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", "apikey": self._key}

    def _check_configured(self) -> None:
        if not self._base or not self._key:
            raise ApiError(503, "auth_not_configured", "Logins are not configured on the server")

    def create_user(self, email: str, full_name: str, phone: str) -> uuid.UUID:
        """Creates a confirmed login without a password. The database trigger creates the
        profile row (role customer); the caller then sets the role to staff."""
        self._check_configured()
        try:
            response = httpx.post(
                f"{self._base}/auth/v1/admin/users",
                headers=self._headers(),
                json={
                    "email": email,
                    "email_confirm": True,
                    "user_metadata": {"full_name": full_name, "phone": phone},
                },
                timeout=15,
            )
        except httpx.HTTPError as error:
            raise ApiError(502, "auth_unavailable", "Could not reach the login service") from error
        if response.status_code in (409, 422) and (
            "already" in response.text.lower() or "exists" in response.text.lower()
        ):
            raise ApiError(409, "email_taken", "This email already has an account")
        if not response.is_success:
            raise ApiError(502, "auth_unavailable", "Could not create the login")
        try:
            return uuid.UUID(response.json()["id"])
        except (KeyError, ValueError) as error:
            raise ApiError(502, "auth_unavailable", "Could not create the login") from error

    def send_password_link(self, email: str) -> bool:
        """Emails the "set your password" link. False when it could not be sent."""
        try:
            self._check_configured()
            response = httpx.post(
                f"{self._base}/auth/v1/recover",
                headers=self._headers(),
                params={"redirect_to": self._reset_url},
                json={"email": email},
                timeout=15,
            )
            return response.is_success
        except (httpx.HTTPError, ApiError):
            return False

    def delete_user(self, user_id: uuid.UUID) -> None:
        """Best effort: used to undo a login when saving the staff member failed."""
        try:
            httpx.delete(
                f"{self._base}/auth/v1/admin/users/{user_id}", headers=self._headers(), timeout=15
            )
        except httpx.HTTPError:
            pass

    def set_banned(self, user_id: uuid.UUID, banned: bool) -> None:
        """A banned login cannot sign in again (a deactivated staff member)."""
        self._check_configured()
        try:
            response = httpx.put(
                f"{self._base}/auth/v1/admin/users/{user_id}",
                headers=self._headers(),
                json={"ban_duration": "876000h" if banned else "none"},
                timeout=15,
            )
        except httpx.HTTPError as error:
            raise ApiError(502, "auth_unavailable", "Could not reach the login service") from error
        if not response.is_success:
            raise ApiError(502, "auth_unavailable", "Could not change the login")


def get_auth_admin(settings: Settings = Depends(get_settings)) -> AuthAdmin:
    return AuthAdmin(settings)
