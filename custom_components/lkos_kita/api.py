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
from urllib.parse import urlencode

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
_SENSITIVE_FIELDS = {
    "password",
    "onetimecode",
    "sessiontoken",
    "token",
    "username",
    "name",
    "displayname",
    "message",
    "lastmessage",
    "text",
    "mobilephone",
    "phone",
    "email",
    "profileimageurl",
    "plaintext",
    "title",
    "subtitle",
    "initials",
    "locations",
    "latitude",
    "longitude",
    "desc",
    "description",
    "metadata",
    # 0.48.0: ScheduleDays/PickupOverride.Alternate = Freitext-Abholperson.
    "alternate",
    # 0.49.0: Messenger-Chat-Ids nie im Debug-Log.
    "chatid",
    "threadid",
}
# Settings lists (roughly 100 entries per child) are only counted in logs.
_COUNTED_FIELDS = {"appconfigurationsettings"}
# Key fragments (lower-case) that mark personal/contact data as well, e.g.
# FirstName, WorkPhone, EmailAddress, StreetName, ZipCode.
_SENSITIVE_SUBSTRINGS = (
    "phone",
    "mail",
    "address",
    "street",
    "zip",
    "postal",
    "city",
    "mobile",
    "contact",
    "subject",
    "body",
    "sender",
    "recipient",
    "comment",
    "cause",
)
_SENSITIVE_SUFFIXES = ("name",)


def _is_sensitive_key(key: Any) -> bool:
    if not isinstance(key, str):
        return False
    low = key.lower()
    return (
        low in _SENSITIVE_FIELDS
        or low.endswith(_SENSITIVE_SUFFIXES)
        or any(frag in low for frag in _SENSITIVE_SUBSTRINGS)
    )


def _redact(obj: Any) -> Any:
    """Return a copy of a JSON-ish body safe to put in debug logs.

    Recursive over dicts and lists. Dict values whose key matches
    `_is_sensitive_key` (case-insensitive) are replaced with a
    `<redacted len=N>`/`<empty>` marker (`<redacted>` for nested
    containers); keys, nesting and list lengths are kept. Top-level
    strings (e.g. a bare non-JSON body) are truncated instead.
    """
    if isinstance(obj, dict):
        redacted = {}
        for key, value in obj.items():
            if isinstance(key, str) and key.lower() in _COUNTED_FIELDS and isinstance(value, (list, dict)):
                redacted[key] = f"<settings n={len(value)}>"
            elif _is_sensitive_key(key):
                if not value:
                    redacted[key] = "<empty>"
                elif isinstance(value, (dict, list)):
                    redacted[key] = "<redacted>"
                else:
                    redacted[key] = f"<redacted len={len(str(value))}>"
            else:
                redacted[key] = _redact_nested(value)
        return redacted
    if isinstance(obj, list):
        return [_redact_nested(item) for item in obj]
    if isinstance(obj, str):
        return obj[:300] + ("...<truncated>" if len(obj) > 300 else "")
    return obj


def _redact_nested(value: Any) -> Any:
    """Recurse into containers; leave scalar strings untouched."""
    if isinstance(value, (dict, list)):
        return _redact(value)
    return value


class LkosKitaApiError(Exception):
    """Generic API error."""

    def __init__(self, message: Any, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LkosKitaAuthError(LkosKitaApiError):
    """Raised for invalid username/password, or an expired/invalid session.

    This is the error that makes the coordinator retry the login (and, if
    that also fails, ask HA to re-authenticate via ConfigEntryAuthFailed).
    It must NOT be raised for a generic 403 on an individual data endpoint
    (e.g. /users/{id}/dailymessages) - see LkosKitaForbiddenError.
    """


class LkosKitaForbiddenError(LkosKitaApiError):
    """Raised for a generic HTTP 403 outside of the OTP-challenge flow.

    Observed live on GET /users/{id}/dailymessages with an otherwise-valid,
    freshly re-logged-in session (confirmed: /users/me succeeded with status
    200 in the same session right before/after). A 403 there means
    "this account/id combination is not permitted for this endpoint"
    (e.g. a dailymessages call with the parent's own user id instead of a
    child id - see get_daily_messages()), NOT "your session expired". It is
    a plain LkosKitaApiError subclass (not LkosKitaAuthError), so the
    coordinator's existing non-fatal endpoint-error handling (_safe_call)
    treats it exactly like the 404s on mealplan/diary: logged and skipped,
    other sensors keep working, and it does NOT trigger a re-logon/
    ConfigEntryAuthFailed loop.

    NOTE: /auth/challenge (OTP submission) ALSO uses plain 403 for a
    completely different, endpoint-specific meaning ("SMS code incorrect",
    per the decompiled AuthActivity). submit_otp() below explicitly catches
    both this and LkosKitaAuthError so that OTP-invalid handling keeps
    working unchanged; this split only changes behaviour for all OTHER
    endpoints, where 403 was previously (incorrectly) fatal.
    """


class LkosKitaInstanceNotTrustedError(LkosKitaApiError):
    """Raised when the server answers 409 'Instance is not trusted'.

    This is the EXPECTED first response for a brand new device/InstanceGuid
    (see instance-trust analysis) - the config flow catches this and starts
    the OTP challenge, it is not a hard failure.
    """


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
        log_path: str | None = None,
    ) -> Any:
        url = f"{BASE_URL}{path}"
        # 0.49.0: ``log_path`` ersetzt den Pfad in Log und Fehlermeldung
        # (Chat-Ids im Query des Messenger-Verlaufs).
        log_url = f"{BASE_URL}{log_path}" if log_path is not None else url
        shown_path = log_path if log_path is not None else path
        headers = self._build_headers()
        _LOGGER.debug(
            "-> %s %s headers=%s params=%s body_fields=%s",
            method,
            log_url,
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
                    log_url,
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
                if resp.status in (401, 406, 410):
                    raise LkosKitaAuthError(data, status_code=resp.status)
                if resp.status == 403:
                    # See LkosKitaForbiddenError docstring: a generic 403 is
                    # an endpoint-permission error, not a session problem.
                    # submit_otp() re-interprets this specifically for the
                    # OTP-challenge endpoint where 403 has a different,
                    # documented meaning ("SMS code incorrect").
                    raise LkosKitaForbiddenError(data, status_code=403)
                if resp.status >= 400:
                    raise LkosKitaApiError(
                        f"HTTP {resp.status}: {_redact(data)}", status_code=resp.status
                    )
                return data
        except aiohttp.ClientError as err:
            if log_path is not None:
                # Fehlertext kann die URL samt Query enthalten: nur den Typ nennen.
                _LOGGER.debug("x- %s %s network error: %s", method, log_url, type(err).__name__)
                raise LkosKitaApiError(
                    f"Network error calling {shown_path}: {type(err).__name__}"
                ) from err
            _LOGGER.debug("x- %s %s network error: %s", method, url, err, exc_info=True)
            raise LkosKitaApiError(f"Network error calling {path}: {err}") from err

    def build_request_preview(
        self,
        method: str,
        path: str,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Build a full request (URL, method, headers, body) WITHOUT sending it.

        DRY-RUN BUILDING BLOCK - deliberately mirrors ``_request()``'s own
        preparation (same ``_build_headers()``, same ``f"{BASE_URL}{path}"``
        URL construction) so the preview is byte-for-byte what a real call
        would send, but returns a plain dict instead of ever calling
        ``self._session.request(...)``. No network I/O happens here, no
        exception handling for HTTP status codes is needed, and the method
        is synchronous on purpose (no ``await``) to make "this never talks
        to the network" obvious at the call site.

        Used by ``services.py``'s ``krankmeldung_dry_run`` service (see
        README section "Experimentelle Krankmeldung (Dry-Run)"). This must
        NEVER be wired to an actual ``self._session.request(...)`` call
        without first verifying the real auth transport (cookie vs.
        header, see module docstring point 1) and response shape against
        a genuine HAR/mitmproxy capture - the write endpoints themselves
        are derived from decompiled code only, never exercised live.
        """
        return {
            "method": method.upper(),
            "url": f"{BASE_URL}{path}",
            "headers": self._build_headers(),
            "params": params,
            "body": json_body,
        }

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
        except (LkosKitaAuthError, LkosKitaForbiddenError) as err:
            # 251 is the generic "wrong form input" status also used by
            # /auth/logon for bad credentials; treat it as OTP-invalid here
            # too since the challenge body has no other user-supplied field
            # that could trigger it. 401/403/406/410 are the statuses the
            # decompiled AuthActivity itself maps to OTP-specific messages
            # (403 here specifically means "SMS code incorrect" - a
            # different meaning than the generic-endpoint-forbidden 403
            # handled by LkosKitaForbiddenError elsewhere, see its
            # docstring).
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

    @staticmethod
    def extract_child_ids(me_data: Any) -> list[int]:
        """Extract child ids from a /users/me response.

        Per the decompiled ``Profile`` model, children are under the
        ``"Children"`` key (list of objects with an int ``"Id"``). Defensive
        about casing since this is reverse-engineered, not documented.
        """
        if not isinstance(me_data, dict):
            return []
        children = (
            me_data.get("Children")
            or me_data.get("children")
            or me_data.get("ChildList")
            or []
        )
        ids: list[int] = []
        for child in children:
            if isinstance(child, dict):
                child_id = child.get("Id") or child.get("id")
                if child_id is not None:
                    ids.append(int(child_id))
        return ids

    @staticmethod
    def find_calendar_item_id(calendar_items: Any, item_type: str) -> str | None:
        """Find the Id of the first calendar item matching item_type.

        ``item_type`` is the raw ``ItemType`` enum name from the decompiled
        ``CalendarItemType`` enum (e.g. ``"MealPlan"``, ``"Diary"``).

        ``calendar_items`` is whatever ``get_calendar_items()`` returned -
        the live, day-wrapped shape (see ``flatten_calendar_items``) or
        (for backward compatibility / tests) an already-flat item list.
        It is flattened here first so individual ``ItemType``s can actually
        be matched instead of comparing against a Day-wrapper dict that
        never has that key.
        """
        items = flatten_calendar_items(calendar_items)
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_type = item.get("ItemType") or item.get("itemType")
            if raw_type == item_type:
                return item.get("Id") or item.get("id")
        return None

    # CalendarItemType values that make up the "Tagesjournal" (daily
    # activity journal) - deliberately NOT "Diary" (that is the existing,
    # separate "Tagesbericht" free-text sensor). Reconstructed from the
    # decompiled ``dk.assemble.bnet.calendar.models.CalendarItemType`` enum.
    _JOURNAL_ITEM_TYPES = ("SleepRegistration", "HealthStatus")

    @staticmethod
    def extract_journal_events(calendar_items: Any, child_id: int | None = None) -> list[dict[str, Any]]:
        """Extract today's SleepRegistration/HealthStatus calendar items.

        This is the "Tagesjournal": individual activity-log events spread
        over the day (nap/awake times via ``SleepRegistration``, and
        diaper changes/meal times/temperature/general comments via
        ``HealthStatus`` - see decompiled
        ``dk.assemble.bnet.feed.model.overview.HealthStatusType``: MealTime,
        DiaperChange, NapTime, Temperature, GeneralComment). It is a
        DIFFERENT feature from the already-implemented ``diary_today``
        sensor (``CalendarItemType.Diary``, a single free-text daily
        report) - both item types coexist independently in the same
        ``/calendar/calendaritems/{start}/{end}`` response.

        Unlike MealPlan/Diary, no separate ``/calendar/details/{id}/...``
        call is needed: per the decompiled
        ``SleepRegistrationCalendarItem``/``HealthStatusCalendarItem``
        model classes, the full payload is already inline on the list
        item, and ``CalendarDetailsFragment.setupHealthStatusView()``
        renders directly from ``this.bci`` (the list item) with no
        further network request for ``HealthStatus``. So this only
        filters/normalizes the already-fetched calendar items list -
        callers must fetch it once via ``get_calendar_items()`` and reuse
        it for mealplan/diary AND this.

        ``calendar_items`` is whatever ``get_calendar_items()`` returned -
        the live, day-wrapped shape (see ``flatten_calendar_items``) or
        (for backward compatibility / tests) an already-flat item list.
        It is flattened here first, otherwise every item would be a
        Day-wrapper dict (keys ``Day``/``CalendarItems``/...) with no
        ``ItemType`` at all, and this would always return an empty list
        even when real SleepRegistration/HealthStatus entries exist.

        ``child_id``, if given, restricts results to items belonging to
        that child. ``HealthStatusCalendarItem`` carries an explicit
        ``ChildId`` field; ``SleepRegistrationCalendarItem`` has none in
        the decompiled model, so association falls back to
        ``BaseCalendarItem.Recipients`` (same mechanism as the decompiled
        ``BaseCalendarItem.isRecipient()``). If an item has neither signal
        at all, it is included rather than dropped (fail open - never
        silently hide a real event just because of a missing/unexpected
        association field).
        """
        items = flatten_calendar_items(calendar_items)
        events: list[dict[str, Any]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            raw_type = item.get("ItemType") or item.get("itemType")
            if raw_type not in LkosKitaApiClient._JOURNAL_ITEM_TYPES:
                continue
            if child_id is not None and not _journal_item_matches_child(item, child_id):
                continue
            events.append(_extract_journal_event(item, raw_type))
        return events

    async def get_calendar_items(self, start_date: str, end_date: str) -> Any:
        """GET /calendar/calendaritems/{start}/{end}.

        Returns a list of calendar-item dicts, each with (per decompiled
        ``BaseCalendarItem``/``CalendarItemType``) at least ``Id`` (a string -
        this is NOT a date, it is the item's own identifier), ``ItemType``
        (e.g. ``"MealPlan"``, ``"Diary"``, ``"DailyMessage"``, ...),
        ``StartDate``/``EndDate``.
        """
        return await self._request("GET", f"/calendar/calendaritems/{start_date}/{end_date}")

    async def get_mealplan(self, item_id: str) -> Any:
        """GET /calendar/details/{item_id}/mealplan.

        IMPORTANT (found via renewed APK recon after live 404s with a plain
        date string): the decompiled call site
        (``CalendarDetailsFragment.getMealPlanItem`` ->
        ``VolleyFeedHandles.getMealPlan(this.bci.Id, ...)``) passes the
        *calendar item's own ``Id``* (a string, from a
        ``/calendar/calendaritems/{start}/{end}`` entry whose ``ItemType`` is
        ``"MealPlan"``), not a plain ``yyyy-MM-dd`` date string. Calling this
        with a raw date (as earlier versions of this integration did) returns
        404, because no such item exists. See ``coordinator.py`` for the
        lookup that resolves today's item id first.
        """
        return await self._request("GET", f"/calendar/details/{item_id}/mealplan")

    async def get_diary(self, item_id: str) -> Any:
        """GET /calendar/details/{item_id}/diary.

        Same caveat as ``get_mealplan``: ``item_id`` must be the ``Id`` of a
        calendar item whose ``ItemType`` is ``"Diary"``, not a raw date.
        """
        return await self._request("GET", f"/calendar/details/{item_id}/diary")

    async def get_daily_messages(self, child_id: int) -> Any:
        """GET /users/{child_id}/dailymessages.

        IMPORTANT (found via renewed APK recon after a live 403 with the
        parent's own user id): the decompiled call site
        (``DailyMessageFragment.fetchData`` ->
        ``volleyFeedHandles.getDailyMessages(it.next().id, this)``) iterates
        ``Profile.getInstance().getAllChildrenWithAccess(...)`` and passes
        each **child's** ``Id`` (``Child.id``, an int) - not the logged-in
        parent's own user id from ``/users/me``. The live 403 observed with
        the parent's user id is consistent with this. Callers must pass a
        child id (see ``coordinator.py``).
        """
        return await self._request("GET", f"/users/{child_id}/dailymessages")

    async def get_bulletin(
        self, user_id: int, child_id: int | None = None, skip: int = 0, take: int = 10
    ) -> Any:
        """GET /users/{userId}/bulletin?skip=..&take=..[&limitToUser={childId}].

        Static-only finding (APK recon, ``VolleyFeedHandles.getBulletinItems``,
        NOT live-confirmed): ``userId`` is the logged-in PARENT's id (as
        from /users/me), ``limitToUser`` the child id (omitted when there is
        none). The app pages with take=10. Response: JSON array of feed items.
        """
        path = f"/users/{user_id}/bulletin?skip={skip}&take={take}"
        if child_id is not None:
            path += f"&limitToUser={child_id}"
        return await self._request("GET", path)

    async def get_attendance_weeks(self, child_id: int, institution_id: int) -> Any:
        """GET /users/{childId}/schedule/attendanceWeeks/{institutionId}.

        Per the decompiled ``AttendanceOverviewDay`` model (see
        docs/recon: fields ``date``, ``actions``, ``media``,
        ``translationKey``, ``translationReplacements``), this returns
        detailed per-day attendance entries (presumably including
        check-in/check-out actions/times), unlike the simple
        ``Child.State`` enum already available from ``/users/me``. The
        exact top-level shape (flat day list vs. nested weeks) is NOT
        verified against a live backend - callers should treat the
        response defensively (see ``find_attendance_day`` below). Not
        fatal if this 404s/403s for an institution that doesn't support
        it - treated like mealplan/diary by the coordinator's
        ``_safe_call``.
        """
        return await self._request(
            "GET", f"/users/{child_id}/schedule/attendanceWeeks/{institution_id}"
        )

    @staticmethod
    def get_first_child(me_data: Any) -> dict[str, Any] | None:
        """Return the first child dict from a /users/me response, if any."""
        if not isinstance(me_data, dict):
            return None
        children = (
            me_data.get("Children")
            or me_data.get("children")
            or me_data.get("ChildList")
            or []
        )
        for child in children:
            if isinstance(child, dict):
                return child
        return None

    @staticmethod
    def is_child_archived(child: dict[str, Any]) -> bool:
        """Return True if a /users/me Children[] entry must be excluded.

        Live-observed shape (2 Children on one account for the SAME
        child, e.g. "Max Muster"): one active entry with
        ``State: "CheckedIn"`` and a real ``Institution`` (e.g. "Kath.
        Kita St. Dionysius"), and one stale/legacy entry for the exact
        same child whose ``IsArchived`` is ``False`` but whose
        ``Institution`` object's own name field is ``"Archive"`` - i.e.
        the archive status lives ONLY in the institution name here, not
        in ``IsArchived``. The institution's name field is
        ``InstitutionName`` (not ``Name``/``name`` as originally assumed)
        - checking the wrong field silently let this stale entry through
        as "active", producing a confusing duplicate entity set for the
        same child (see CHANGELOG). Both ``InstitutionName`` and the
        legacy ``Name``/``name`` fallback are checked (case-insensitively)
        so a future backend variant using either shape is still caught,
        and ``IsArchived`` is still checked independently as its own,
        sufficient exclusion reason (some other archived entry might only
        set that flag and have no/a different institution). Missing
        ``IsArchived``/``Institution`` defaults to "not archived" - this
        keeps single-child, pre-multi-child-support ``/users/me``
        responses (no such fields at all) working exactly as before.
        """
        if not isinstance(child, dict):
            return False
        is_archived = child.get("IsArchived")
        if is_archived is None:
            is_archived = child.get("isArchived")
        if is_archived:
            return True
        institution = child.get("Institution") or child.get("institution")
        if isinstance(institution, dict):
            inst_name = (
                institution.get("InstitutionName")
                or institution.get("institutionName")
                or institution.get("Name")
                or institution.get("name")
            )
            if isinstance(inst_name, str) and inst_name.strip().lower() == "archive":
                return True
        return False

    @classmethod
    def extract_active_children(cls, me_data: Any) -> list[dict[str, Any]]:
        """Return all NON-archived Children[] dicts from a /users/me response.

        See ``is_child_archived`` for the exclusion rule. Order is
        preserved from the API response - callers that need backward
        compatibility with the single-child behaviour (``get_first_child``)
        treat the first entry here as "the" legacy child.
        """
        if not isinstance(me_data, dict):
            return []
        children = (
            me_data.get("Children")
            or me_data.get("children")
            or me_data.get("ChildList")
            or []
        )
        return [
            child
            for child in children
            if isinstance(child, dict) and not cls.is_child_archived(child)
        ]

    @staticmethod
    def extract_child_name(child: dict[str, Any] | None) -> str | None:
        """Extract the child's display name, if present."""
        if not isinstance(child, dict):
            return None
        name = child.get("Name") or child.get("name")
        return str(name) if name else None

    @staticmethod
    def extract_child_state(child: dict[str, Any] | None) -> str | None:
        """Extract the ``Child.State`` enum value (e.g. "CheckedIn").

        Live-observed value: "CheckedIn" (see docs/recon). Other values
        are presumed (e.g. "CheckedOut"/"Absent"/"Unknown") but not yet
        confirmed - this stays a defensive passthrough of whatever string
        the backend sends, not an enum lookup, so new/unknown values still
        surface correctly instead of being swallowed.
        """
        if not isinstance(child, dict):
            return None
        state = child.get("State") or child.get("state")
        return str(state) if state is not None else None

    @staticmethod
    def extract_child_institution_id(child: dict[str, Any] | None) -> int | None:
        """Extract the child's institution id (needed for get_attendance_weeks)."""
        if not isinstance(child, dict):
            return None
        institution_id = (
            child.get("InstitutionId")
            or child.get("institutionId")
            or child.get("InstitutionObjectId")
        )
        if institution_id is None:
            return None
        try:
            return int(institution_id)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def find_attendance_day(attendance_weeks: Any, target_date: str) -> dict[str, Any] | None:
        """Best-effort search for today's AttendanceOverviewDay entry.

        The exact top-level shape of /users/{childId}/schedule/attendanceWeeks
        /{institutionId} is NOT verified against a live backend (no real
        login has been performed past static analysis, see api.py module
        docstring) - this walks any nested list/dict structure defensively
        and returns the first dict whose "Date"/"date" field starts with
        ``target_date`` (an ISO ``yyyy-mm-dd`` string), without assuming a
        specific weeks->days nesting.
        """

        def _walk(node: Any) -> dict[str, Any] | None:
            if isinstance(node, dict):
                date_field = node.get("Date") or node.get("date")
                if isinstance(date_field, str) and date_field.startswith(target_date):
                    return node
                for value in node.values():
                    found = _walk(value)
                    if found is not None:
                        return found
            elif isinstance(node, list):
                for item in node:
                    found = _walk(item)
                    if found is not None:
                        return found
            return None

        return _walk(attendance_weeks)

    async def get_unread_mail_count(self) -> Any:
        """GET /mailsunread."""
        return await self._request("GET", "/mailsunread")

    async def get_mails(self) -> Any:
        """GET /mails -> internal mail list (read-only).

        NOT live-confirmed: the response structure is unknown (see mails.py).
        """
        return await self._request("GET", "/mails")

    async def get_messenger_threads(self) -> Any:
        """GET /ContactBook/GetLatestMessagesForProxyChildrenAndGroups (read-only).

        Thread list with the latest message per thread (``threadId``,
        ``siteId``, ``lastMessage``, ``lastMessageDate``, ``hasUnreadMessage``).
        Static-only finding (APK recon), NOT live-confirmed; no query
        parameters. The thread history is only read by
        ``get_messenger_thread`` when the user enabled the option (0.49.0).
        """
        return await self._request(
            "GET", "/ContactBook/GetLatestMessagesForProxyChildrenAndGroups"
        )

    async def get_messenger_thread(self, institution_id: Any, chat_id: Any) -> Any:
        """GET /ContactBook/GetContactBookByChatId?institutionId=..&chatid=.. (0.49.0).

        Thread history (``ContactBookModel``: ``Posts[]`` with
        ``PublisherName``, ``PublisherIsEmployee``, ``PublishDate``,
        ``Message``). Static-only finding (docs/recon/lkos-kita-messages-recon.md),
        NOT live-confirmed. Probably marks the thread as read on the server,
        therefore only called when the option ``messenger_fetch_sender`` is on
        (coordinator). The chat id never appears in logs or error texts.
        Errors propagate (the coordinator is fail-open).
        """
        query = urlencode({"institutionId": str(institution_id), "chatid": str(chat_id)})
        return await self._request(
            "GET",
            f"/ContactBook/GetContactBookByChatId?{query}",
            log_path="/ContactBook/GetContactBookByChatId?<redacted>",
        )

    async def get_messenger_badges(self, parent_id: int, child_ids: list[int]) -> Any:
        """GET /users/bagdecount/{parentId}?childIds=..&childIds=.. (read-only).

        Unread counters (``MessengerThreads[].UnreadMessagesCount``,
        ``UnreadNemPostCount``). Static-only finding (APK recon, the path
        really is spelled "bagde"); ``childIds`` is a repeated parameter,
        omitted without children. NOT live-confirmed.
        """
        path = f"/users/bagdecount/{parent_id}"
        if child_ids:
            path += "?" + "&".join(f"childIds={cid}" for cid in child_ids)
        return await self._request("GET", path)

    async def get_holiday_periods(self, child_id: int) -> Any:
        """GET /users/{childId}/holidayperiods -> ``HolidayPeriod[]``.

        Static-only finding (APK recon, ``VolleyFeedHandles.getHolidayPeriods``,
        NOT live-confirmed). Fields: ``Id``, ``Name``, ``HolidayStart``,
        ``HolidayEnd``, ``Deadline``, ``ShowFrom``, ``IsComplete``.
        """
        return await self._request("GET", f"/users/{child_id}/holidayperiods")

    async def get_vacation_periods(self, child_id: int) -> Any:
        """GET /users/{childId}/vacationperiods -> ``VacationPeriodWrapper[]``.

        Static-only finding (``VolleyFeedHandles.getVacationPeriods``, NOT
        live-confirmed). Each wrapper has ``ChildId`` and ``VacationPeriods[]``
        (``VacationPeriodId``, ``VacationPeriodName``, ``Days[]``).
        """
        return await self._request("GET", f"/users/{child_id}/vacationperiods")

    async def get_opening_hours(self, institution_id: int) -> Any:
        """GET /institutions/{institutionId}/openinghours -> ``InstitutionOpeningHours``.

        Static-only finding (``VolleyFeedHandles.getOpeningHours``, NOT
        live-confirmed): one object with ``MondayOpen``/``MondayClose`` ...
        ``SundayOpen``/``SundayClose`` time strings.
        """
        return await self._request("GET", f"/institutions/{institution_id}/openinghours")

    async def get_pickup_persons(self, user_id: int) -> Any:
        """GET /users/{parentUserId}/GetPickupPersons -> ``PickupPerson[]``.

        Static-only finding (``VolleyFeedHandles.pickupPersons``, NOT
        live-confirmed): the path placeholder is the logged-in PARENT's own
        id (``Profile.getInstance().id``), so the list is account-level, not
        per child. Fields: ``id``, ``name``, ``ProfileImageId``.
        """
        return await self._request("GET", f"/users/{user_id}/GetPickupPersons")

    async def get_absence_history(self, child_id: int, absence_type: str) -> Any:
        """GET /users/{childId}/absence?type=Illness|DayOff -> ``Illness[]``.

        Static-only finding (``VolleyFeedHandles``, APK recon, NOT
        live-confirmed): the only place where ``Cause`` and ``Comment`` of an
        absence are readable (the calendar item has neither). Fields: ``Id``,
        ``Type``, ``Cause``, ``Comment``, ``Duration``, ``FirstAbsentDay``,
        ``LastAbsentDay``, ``ReturningDate``, ``UserId``.
        """
        return await self._request("GET", f"/users/{child_id}/absence?type={absence_type}")

    async def get_care_schedule(self, child_id: int) -> Any:
        """GET /users/{childId}/schedule -> ``Schedule`` (read-only), fail-open.

        Static-only finding (``VolleyFeedHandles.getSchedule``,
        docs/recon/lkos-kita-pickup-recon.md), NOT live-confirmed. The weekly
        plan is ``RecurringAttendance.Weeks[].Days[]`` (see careschedule.py).
        Any problem yields ``None`` plus one DEBUG line with the status.
        """
        try:
            return await self._request("GET", f"/users/{child_id}/schedule")
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            status = getattr(err, "status_code", None) or type(err).__name__
            _LOGGER.debug("CareSchedule fetch failed (%s)", status)
            return None

    async def get_absence_list(self) -> Any:
        """GET /AbsenceList (read-only structure probe), strictly fail-open.

        Static-only finding (docs/recon/lkos-kita-pickup-sick-details-recon.md,
        ``${BaseUrl}/AbsenceList``, the server-defined list of the NEW absence
        system, flag ``role_has_absence``), NOT live-confirmed. The base is the
        same ``BASE_URL`` as every other call here; whether the app really uses
        this host (vs. the ``${RestAPI}`` host from the brand config) is open.
        Any problem (403/404/timeout/anything else) yields ``None`` plus one
        DEBUG line with the status; nothing propagates.
        """
        try:
            return await self._request("GET", "/AbsenceList")
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            status = getattr(err, "status_code", None) or type(err).__name__
            _LOGGER.debug("AbsenceList fetch failed (%s)", status)
            return None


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


def flatten_calendar_items(raw: Any) -> list[dict[str, Any]]:
    """Flatten a ``/calendar/calendaritems/{start}/{end}`` response.

    ROOT CAUSE FIX (0.9.0): live traffic confirmed the endpoint does NOT
    return a flat list of calendar items. It returns a list of per-day
    "Day wrapper" dicts, each shaped like::

        {"Day": "2026-12-09T00:00:00", "CalendarItems": [ {...}, ... ],
         "DayIcon": ..., ...}

    with the actual items nested under ``CalendarItems``. Every consumer
    (``find_calendar_item_id``, ``extract_journal_events``,
    ``calendar.LkosKitaCalendar.async_get_events``) used to iterate the
    wrapper list directly, as if each wrapper WAS an item - so
    ``item.get("ItemType")`` was always ``None`` (wrappers only have
    ``Day``/``CalendarItems``/``DayIcon``/... keys), and mealplan_today/
    diary_today stayed "unknown", the Tagesjournal stayed empty, and the
    calendar entity never showed a real appointment, regardless of
    whether matching data existed server-side.

    ROOT CAUSE FIX #2 (0.16.2): the 0.9.0 fix only unwrapped ONE level
    of nesting (a flat top-level list of day-wrappers). Live-confirmed
    via debug log for a multi-week range query (2026-12-14..2027-01-13,
    an Absence/``DayOff`` on 14.12. plus several InstitutionHoliday/
    "Winterferien" entries for 23.12.-03.01., both present in the raw
    API response): the backend paginates a range spanning more than one
    week by WEEK, one nesting level deeper than a single-week query -
    a list of week-wrapper dicts, each carrying its own per-day wrappers
    under ``Days``::

        [{"WeekStart": ..., "Days": [
            {"Day": ..., "CalendarItems": [ {...ItemType...}, ... ]},
        ]}, ...]

    The old autodetection only checked whether a TOP-LEVEL element
    carried a ``CalendarItems`` key directly. A week-wrapper has no such
    key (only ``WeekStart``/``Days``), so autodetection silently fell
    through to "already flat" and returned the week-wrapper dicts
    themselves - which have no ``ItemType`` either, so every item was
    dropped, exactly matching the reported "0 events despite confirmed
    raw data" symptom.

    Fixed by replacing the single fixed-depth ``CalendarItems`` check
    with a recursive, depth-agnostic walk: any dict anywhere in the
    structure that carries an ``ItemType``/``itemType`` key is collected
    as an item (and not descended into further); every other dict/list
    is walked into looking for more. This handles the original flat
    list, the single-level day-wrapper list, the week-wrapper-of-
    day-wrappers list confirmed here, and any future nesting variant
    the backend might introduce, without needing a new autodetection
    branch per shape - in keeping with this module's existing
    "never assume one fixed shape, never crash on an unexpected one"
    philosophy (see ``find_calendar_item_id``'s own recursive ``_walk``
    over ``attendanceWeeks`` for the same pattern).

    - Non-list top-level input (``None``, a dict, a string, ...) returns
      ``[]`` - unchanged from before, existing callers rely on this.
    - A genuinely flat list of items (no wrapper at all) still returns
      an equivalent flat list, in the same order - existing tests/
      callers built against a flat list keep working unchanged.
    """
    if not isinstance(raw, list):
        return []

    collected: list[dict[str, Any]] = []

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            if any(isinstance(k, str) and k.lower() == "itemtype" for k in node):
                collected.append(node)
                return
            for value in node.values():
                _walk(value)
        elif isinstance(node, list):
            for entry in node:
                _walk(entry)

    _walk(raw)
    return collected


def _journal_item_matches_child(item: dict[str, Any], child_id: int) -> bool:
    """Best-effort check whether a journal calendar item belongs to child_id.

    See ``LkosKitaApiClient.extract_journal_events`` docstring: tries the
    explicit ``ChildId`` field first (``HealthStatusCalendarItem``), then
    falls back to a ``Recipients`` list match (``BaseCalendarItem``,
    mirroring the decompiled ``isRecipient()``). If neither signal is
    present/usable, this returns True (fail open) rather than silently
    dropping a real event.
    """
    child_field = item.get("ChildId")
    if child_field is None:
        child_field = item.get("childId")
    if child_field is not None:
        try:
            return int(child_field) == child_id
        except (TypeError, ValueError):
            pass  # unexpected type - fall through to Recipients/fail-open

    recipients = item.get("Recipients")
    if recipients is None:
        recipients = item.get("recipients")
    if isinstance(recipients, list) and recipients:
        for recipient in recipients:
            if not isinstance(recipient, dict):
                continue
            recipient_id = recipient.get("Id")
            if recipient_id is None:
                recipient_id = recipient.get("id")
            if recipient_id is None:
                continue
            try:
                if int(recipient_id) == child_id:
                    return True
            except (TypeError, ValueError):
                continue
        return False  # had a usable Recipients list, none matched

    return True  # no association signal at all - fail open


def _extract_journal_event(item: dict[str, Any], raw_type: str) -> dict[str, Any]:
    """Normalize one SleepRegistration/HealthStatus calendar item.

    Defensive by design (reverse-engineered, unverified against a live
    payload): every field lookup is optional and this never raises, even
    if ``item`` has unexpected/missing fields - callers (coordinator.py/
    sensor.py) must never crash because of a single malformed journal
    entry. Field names follow the decompiled
    ``SleepRegistrationCalendarItem``/``HealthStatusCalendarItem`` model
    classes (docs/recon/lkos-kita-api-recon-decompiled.md).
    """
    event: dict[str, Any] = {
        "item_type": raw_type,
        "id": item.get("Id") or item.get("id"),
        "start": item.get("StartDate") or item.get("startDate"),
        "end": item.get("EndDate") or item.get("endDate"),
    }
    try:
        if raw_type == "HealthStatus":
            status_type = item.get("StatusType") or item.get("statusType")
            if status_type:
                event["status_type"] = str(status_type)
            quality = item.get("Quality") or item.get("quality")
            if quality:
                event["quality"] = str(quality)
            info = item.get("TypeSpecificInformation") or item.get("typeSpecificInformation")
            if info:
                event["info"] = str(info)
            comment = item.get("Comment") or item.get("comment")
            if comment:
                event["comment"] = str(comment)
            time_of_status = item.get("TimeOfStatus") or item.get("timeOfStatus")
            if time_of_status:
                event["time"] = str(time_of_status)
        elif raw_type == "SleepRegistration":
            sleep_status = item.get("SleepStatus") or item.get("sleepStatus")
            if sleep_status:
                event["sleep_status"] = str(sleep_status)
            unknown_wakeup = item.get("UnknownWakeupTime")
            if unknown_wakeup is None:
                unknown_wakeup = item.get("unknownWakeupTime")
            if unknown_wakeup is not None:
                event["unknown_wakeup_time"] = bool(unknown_wakeup)
    except Exception:  # pragma: no cover - defensive catch-all, never crash
        pass
    return event


def _json_dumps(obj: dict[str, Any]) -> str:
    import json

    return json.dumps(obj, separators=(",", ":"))
