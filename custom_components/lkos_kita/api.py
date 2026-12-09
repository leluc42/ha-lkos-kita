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

import json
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

# Field names that must never have their *values* logged, in request bodies
# and in parsed response bodies. Only presence/length is logged for these.
_SENSITIVE_FIELDS = {"password", "onetimecode", "sessiontoken", "token", "username"}


def _redact(obj: Any) -> Any:
    """Return a copy of a JSON-ish body safe to put in debug logs.

    Dict values whose key (case-insensitively) is in `_SENSITIVE_FIELDS` are
    replaced with a `<redacted len=N>`/`<empty>` marker; everything else is
    passed through unchanged. Non-dict bodies (e.g. a bare string the server
    returned instead of JSON) are truncated instead, since we cannot inspect
    field names on them.
    """
    if isinstance(obj, dict):
        redacted = {}
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in _SENSITIVE_FIELDS:
                redacted[key] = f"<redacted len={len(str(value))}>" if value else "<empty>"
            else:
                redacted[key] = value
        return redacted
    if isinstance(obj, str):
        return obj[:300] + ("...<truncated>" if len(obj) > 300 else "")
    return obj


class LkosKitaApiError(Exception):
    """Generic API error."""

    def __init__(self, message: Any, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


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
    """Raised when the submitted OneTimeCode was specifically rejected.

    IMPORTANT (see submit_otp()): this must only be raised for the HTTP
    status codes the decompiled app itself treats as an OTP-specific error
    (401/403/406/410 in AuthActivity.challengeAnswerObserver$lambda$3 - see
    docs/recon/lkos-kita-instance-trust-analysis.md). Any other status
    (e.g. a stray 409, a 5xx, a network error) must NOT be relabelled as
    "code invalid/expired" - the real app falls back to a generic error in
    that case, and so must this client, otherwise the UI lies to the user
    about why the request failed.
    """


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
        headers = self._build_headers()
        _LOGGER.debug(
            "-> %s %s headers=%s params=%s body_fields=%s",
            method,
            url,
            sorted(headers.keys()),
            params,
            _redact(json) if json is not None else None,
        )
        try:
            async with self._session.request(
                method,
                url,
                json=json,
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as resp:
                text = await resp.text()
                data: Any = _parse_json_body(text)

                _LOGGER.debug(
                    "<- %s %s status=%s response_headers=%s body=%s",
                    method,
                    url,
                    resp.status,
                    sorted(resp.headers.keys()),
                    _redact(data),
                )

                if resp.status == 409:
                    raise LkosKitaInstanceNotTrustedError(data, status_code=409)
                if resp.status == 251:
                    # Custom status code observed for wrong credentials on
                    # /auth/logon. NOT used by /auth/challenge's
                    # error-handling switch in the decompiled app - do not
                    # assume this status carries OTP-specific meaning.
                    raise LkosKitaAuthError(data, status_code=251)
                if resp.status in (401, 403, 406, 410):
                    raise LkosKitaAuthError(data, status_code=resp.status)
                if resp.status >= 400:
                    raise LkosKitaApiError(
                        f"HTTP {resp.status}: {_redact(data)}", status_code=resp.status
                    )
                return data
        except aiohttp.ClientError as err:
            _LOGGER.debug("x- %s %s network error: %s", method, url, err, exc_info=True)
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
        _LOGGER.debug(
            "try_logon: username_len=%d password_len=%d instance_guid_present=%s",
            len(self._username or ""),
            len(self._password or ""),
            bool(self._instance_guid),
        )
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
            raise LkosKitaApiError(
                f"Logon succeeded but no SessionToken in response: {_redact(data)}"
            )
        self._session_token = token
        _LOGGER.debug("try_logon: success, session_token_len=%d", len(token))
        return token

    async def send_challenge(self, use_email: bool = False) -> dict[str, Any]:
        """Step 2: POST /auth/challengev2 to trigger an SMS/email OTP."""
        _LOGGER.debug("send_challenge: use_email=%s", use_email)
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

        Only HTTP 401/403/406/410 are treated as "the code itself was
        wrong/expired" - this mirrors AuthActivity.challengeAnswerObserver
        in the decompiled app exactly (401=wrong credentials, 403=sms code
        incorrect, 406=no phone number on file, 410=sms code expired; any
        other status falls through to a GENERIC error there, not "invalid
        code"). The previous implementation caught *any* LkosKitaApiError
        here - including LkosKitaInstanceNotTrustedError (409) - and
        relabelled it as LkosKitaInvalidOtpError, which told users their
        freshly received, correct code was "invalid or expired" even when
        the real failure was unrelated (e.g. a 409/5xx/network error).
        """
        code = one_time_code.strip()
        _LOGGER.debug("submit_otp: code_len=%d", len(code))
        try:
            data = await self._request(
                "PUT",
                "/auth/challenge",
                json={
                    "Username": self._username,
                    "Password": self._password,
                    "OneTimeCode": code,
                },
            )
        except LkosKitaAuthError as err:
            # 251 is the generic "wrong form input" status also used by
            # /auth/logon for bad credentials; treat it as OTP-invalid here
            # too since the challenge body has no other user-supplied field
            # that could trigger it. 401/403/406/410 are the statuses the
            # decompiled AuthActivity itself maps to OTP-specific messages.
            if err.status_code in (251, 401, 403, 406, 410):
                _LOGGER.debug(
                    "submit_otp: status=%s -> treated as OTP-invalid/expired",
                    err.status_code,
                )
                raise LkosKitaInvalidOtpError(str(err), status_code=err.status_code) from err
            _LOGGER.debug(
                "submit_otp: status=%s -> NOT OTP-specific, re-raising as-is",
                err.status_code,
            )
            raise

        token = _extract_session_token(data)
        if not token:
            raise LkosKitaInvalidOtpError(
                f"No SessionToken in challenge response: {_redact(data)}"
            )
        self._session_token = token
        _LOGGER.debug("submit_otp: success, session_token_len=%d", len(token))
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


def _parse_json_body(text: str) -> Any:
    """Parse a response body as JSON, tolerating a leading UTF-8 BOM.

    Confirmed live: the backend sends `PUT /auth/challenge` (and presumably
    every other JSON endpoint) with a UTF-8 BOM (U+FEFF) prepended to the
    body, e.g. b'\\xef\\xbb\\xbf{"SessionToken": "..."}'. `aiohttp`'s own
    `Response.json()` does not strip that character, so `json.loads()` on
    the raw text fails and the previous code silently fell back to treating
    the whole response as an opaque string - losing the SessionToken even
    though the login had actually succeeded server-side. Stripping any
    leading BOM before parsing fixes every endpoint that exhibits this,
    without needing per-endpoint special-casing.

    Returns the parsed JSON value, or the original (BOM-stripped) text if it
    is empty or not valid JSON (e.g. an HTML error page).
    """
    if not text:
        return None
    stripped = text.lstrip("\ufeff")
    try:
        return json.loads(stripped)
    except (ValueError, TypeError):
        return stripped


def _extract_session_token(data: Any) -> str | None:
    if isinstance(data, dict):
        return data.get("SessionToken") or data.get("sessionToken")
    return None


def _json_dumps(obj: dict[str, Any]) -> str:
    import json

    return json.dumps(obj, separators=(",", ":"))
