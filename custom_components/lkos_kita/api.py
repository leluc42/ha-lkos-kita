"""Reverse-engineered API client for the "LK Osnabrück Kita" app.

IMPORTANT / UNVERIFIED: this client is built entirely from static analysis of
the Android APK (jadx decompilation) plus one live round-trip that confirmed
the "Instance is not trusted" (409) gate and the Assemble-Metadata header
requirement. **No real login (past the 2FA/instance-trust gate) has been
performed.** Two things in particular remain unverified against a live
backend and are called out inline below:

1. Whether the `SessionToken` returned by `PUT /auth/challenge` must be sent
   back as a request header (and if so, which one) or whether the server
   relies purely on a session cookie set via `Set-Cookie`. The decompiled code
   never builds an explicit `Authorization`/`X-SessionToken` header for normal
   requests, which points at a cookie-based session carried by the app's
   Apache-HttpClient stack. This client defends against either possibility:
   it keeps the aiohttp ClientSession's cookie jar across requests (handles
   the cookie case automatically) AND additionally sends the token in the
   `Assemble-Metadata.token` field and in a speculative `X-SessionToken`
   header (harmless if the server ignores it). If your first real login
   still returns 401 on follow-up calls, capture the real app's traffic
   (e.g. mitmproxy) and adjust `_build_headers()` accordingly.
2. The exact difference between `/auth/challenge` and `/auth/challengev2`,
   and whether `UseEmail=False` reliably means "send an SMS code" for a given
   account (some accounts may only have an email on file). The config flow
   therefore lets the user request a resend / is written to tolerate a
   validation error from the server without assuming which channel is used.

Every method that talks to the network is documented with the endpoint path
that the recon derived from the decompiled Java, see the project README.
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp

from .const import (
    APP_TYPE,
    APP_VERSION,
    BASE_URL,
    DEFAULT_LANGUAGE,
    HEADER_METADATA,
    USER_AGENT,
)

_LOGGER = logging.getLogger(__name__)


class LkosKitaApiError(Exception):
    """Generic API error."""


class LkosKitaAuthError(LkosKitaApiError):
    """Raised for invalid username/password."""


class LkosKitaInstanceNotTrustedError(LkosKitaApiError):
    """Raised when the server answers 409 'Instance is not trusted'.

    This is the EXPECTED first response for a brand new device/InstanceGuid
    (see instance-trust analysis) - the config flow catches this and starts
    the OTP challenge, it is not a hard failure.
    """


class LkosKitaOtpRequiredError(LkosKitaApiError):
    """Raised to signal the caller that an OTP challenge was sent."""


class LkosKitaInvalidOtpError(LkosKitaApiError):
    """Raised when the submitted OneTimeCode was rejected."""


class LkosKitaApiClient:
    """Thin async client around the private apilkos.nemborn.com REST API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        username: str,
        password: str,
        instance_guid: str = "",
        session_token: str | None = None,
    ) -> None:
        self._session = session
        self._username = username
        self._password = password
        self._instance_guid = instance_guid
        self._session_token = session_token
        self._user_id: int | None = None

    # ------------------------------------------------------------------
    # Low-level request plumbing
    # ------------------------------------------------------------------

    def _build_headers(self) -> dict[str, str]:
        """Build the headers every request needs.

        UNVERIFIED: see module docstring point 1. We send the token via the
        Assemble-Metadata.token field (confirmed shape) AND a speculative
        X-SessionToken header. Cookies are handled automatically because the
        caller is expected to pass in a aiohttp.ClientSession with a cookie
        jar enabled (the default) that persists across calls.
        """
        metadata = {
            "platform": "home_assistant",
            "app": APP_TYPE,
            "v": APP_VERSION,
            "language": DEFAULT_LANGUAGE,
            "token": self._session_token or "",
        }
        headers = {
            HEADER_METADATA: _json_dumps(metadata),
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
        }
        if self._session_token:
            # Speculative; see module docstring. Remove if confirmed unused.
            headers["X-SessionToken"] = self._session_token
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{BASE_URL}{path}"
        try:
            async with self._session.request(
                method,
                url,
                json=json,
                params=params,
                headers=self._build_headers(),
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                text = await resp.text()
                data: Any = None
                if text:
                    try:
                        data = await resp.json(content_type=None)
                    except (aiohttp.ContentTypeError, ValueError):
                        data = text

                if resp.status == 409:
                    raise LkosKitaInstanceNotTrustedError(data)
                if resp.status == 251:
                    # Custom status code observed for wrong credentials.
                    raise LkosKitaAuthError(data)
                if resp.status in (401, 403):
                    raise LkosKitaAuthError(data)
                if resp.status >= 400:
                    raise LkosKitaApiError(f"HTTP {resp.status}: {data}")
                return data
        except aiohttp.ClientError as err:
            raise LkosKitaApiError(f"Network error calling {path}: {err}") from err

    # ------------------------------------------------------------------
    # Auth flow (see instance-trust analysis doc for the full 6-step flow)
    # ------------------------------------------------------------------

    async def try_logon(self) -> str:
        """Step 1: POST /auth/logon with the stored (possibly empty) InstanceGuid.

        Returns the SessionToken on success. Raises
        LkosKitaInstanceNotTrustedError on 409 (expected on first login from a
        new "device") or LkosKitaAuthError on wrong credentials.
        """
        data = await self._request(
            "POST",
            "/auth/logon",
            json={
                "Username": self._username,
                "Password": self._password,
                "InstanceGuid": self._instance_guid or "",
            },
        )
        token = _extract_session_token(data)
        if not token:
            raise LkosKitaApiError(f"Logon succeeded but no SessionToken in response: {data}")
        self._session_token = token
        return token

    async def send_challenge(self, use_email: bool = False) -> dict[str, Any]:
        """Step 2: POST /auth/challengev2 to trigger an SMS/email OTP."""
        return await self._request(
            "POST",
            "/auth/challengev2",
            json={
                "Username": self._username,
                "Password": self._password,
                "UseEmail": use_email,
            },
        )

    async def submit_otp(self, one_time_code: str) -> str:
        """Step 3: PUT /auth/challenge with the user-entered OTP code.

        Returns the SessionToken on success.
        """
        try:
            data = await self._request(
                "PUT",
                "/auth/challenge",
                json={
                    "Username": self._username,
                    "Password": self._password,
                    "OneTimeCode": one_time_code,
                },
            )
        except LkosKitaApiError as err:
            raise LkosKitaInvalidOtpError(str(err)) from err

        token = _extract_session_token(data)
        if not token:
            raise LkosKitaInvalidOtpError(f"No SessionToken in challenge response: {data}")
        self._session_token = token
        return token

    async def register_instance(self) -> str:
        """Step 4: POST /apps/instances (authenticated) -> server-issued InstanceGuid."""
        data = await self._request("POST", "/apps/instances")
        guid = None
        if isinstance(data, dict):
            guid = data.get("InstanceGuid") or data.get("instanceGuid")
        if not guid:
            raise LkosKitaApiError(f"No InstanceGuid in /apps/instances response: {data}")
        self._instance_guid = guid
        return guid

    async def fetch_user_id(self) -> int:
        """GET /users/me -> own profile, used to get the userId for the approval call."""
        data = await self._request("GET", "/users/me")
        user_id = None
        if isinstance(data, dict):
            user_id = data.get("id") or data.get("Id") or data.get("userId")
        if user_id is None:
            raise LkosKitaApiError(f"No user id in /users/me response: {data}")
        self._user_id = int(user_id)
        return self._user_id

    async def approve_instance(self, approval_name: str = "Home Assistant") -> None:
        """Step 5: POST /users/{userId}/apps/approvals - register the new InstanceGuid."""
        if self._user_id is None:
            await self.fetch_user_id()
        await self._request(
            "POST",
            f"/users/{self._user_id}/apps/approvals",
            json={
                "ApprovalName": approval_name,
                "InstanceGuid": self._instance_guid,
            },
        )

    @property
    def instance_guid(self) -> str:
        return self._instance_guid or ""

    @property
    def session_token(self) -> str | None:
        return self._session_token

    # ------------------------------------------------------------------
    # Data endpoints used by sensors/coordinator
    # ------------------------------------------------------------------

    async def get_me(self) -> dict[str, Any]:
        return await self._request("GET", "/users/me")

    async def get_calendar_items(self, start_date: str, end_date: str) -> Any:
        """GET /calendar/calendaritems/{start}/{end}."""
        return await self._request("GET", f"/calendar/calendaritems/{start_date}/{end_date}")

    async def get_mealplan(self, date: str) -> Any:
        """GET /calendar/details/{date}/mealplan."""
        return await self._request("GET", f"/calendar/details/{date}/mealplan")

    async def get_diary(self, date: str) -> Any:
        """GET /calendar/details/{date}/diary."""
        return await self._request("GET", f"/calendar/details/{date}/diary")

    async def get_daily_messages(self, user_id: int) -> Any:
        """GET /users/{id}/dailymessages."""
        return await self._request("GET", f"/users/{user_id}/dailymessages")

    async def get_attendance_weeks(self, child_id: int, institution_id: int) -> Any:
        """GET /users/{childId}/schedule/attendanceWeeks/{institutionId}."""
        return await self._request(
            "GET", f"/users/{child_id}/schedule/attendanceWeeks/{institution_id}"
        )

    async def get_unread_mail_count(self) -> Any:
        """GET /mailsunread."""
        return await self._request("GET", "/mailsunread")


def _extract_session_token(data: Any) -> str | None:
    if isinstance(data, dict):
        return data.get("SessionToken") or data.get("sessionToken")
    return None


def _json_dumps(obj: dict[str, Any]) -> str:
    import json

    return json.dumps(obj, separators=(",", ":"))
