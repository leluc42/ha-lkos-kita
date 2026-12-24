"""DataUpdateCoordinator for the LKOS Kita integration."""
from __future__ import annotations

import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.entity_registry import async_get as async_get_entity_registry
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from homeassistant.util import dt as dt_util

from .api import LkosKitaApiClient, LkosKitaApiError, LkosKitaAuthError  # noqa: F401 (LkosKitaApiClient re-export for type hints)
from .absences import describe_absence_list_structure
from .careschedule import describe_care_schedule_structure
from .common import get_ci
from .holidays import fallback_periods, vacation_days_from_attendance
from .mails import describe_structure
from .messenger import describe_structure as describe_messenger_structure
from .messenger import extract_latest_sender, latest_thread_ref
from .checkin import earliest_checkin_time, latest_checkout_time
from .const import (
    CARE_SCHEDULE_KEY,
    CONF_CARE_SCHEDULE_DISABLED_MARKER,
    CONF_MESSENGER_FETCH_SENDER,
    CONF_SESSION_TOKEN,
    DEFAULT_MESSENGER_FETCH_SENDER,
    CONF_UPDATE_INTERVAL_MINUTES,
    DEFAULT_UPDATE_INTERVAL,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

# Rarely changing optional data (holidays, opening hours, pickup persons)
# is refetched at most once per SLOW_TTL_SECONDS; after a failure the next
# attempt happens after SLOW_RETRY_SECONDS.
SLOW_TTL_SECONDS = 3600
SLOW_RETRY_SECONDS = 600
# Absence history (Cause/Comment for calendar events) is refreshed more often.
ABSENCE_HISTORY_TTL_SECONDS = 900
# Mailbox list: at most once per poll interval (fallback when unknown).
MAIL_TTL_SECONDS = 900
# GET /AbsenceList structure probe: long TTL after a success, exponential
# negative cache (10 min doubling up to 6 h) after a failure.
ABSENCE_LIST_TTL_SECONDS = 6 * 3600
ABSENCE_LIST_RETRY_MIN_SECONDS = 600
ABSENCE_LIST_RETRY_MAX_SECONDS = 6 * 3600
# GET /users/{child}/schedule (Betreuungsplan, 0.48.0): same caching as above.
CARE_SCHEDULE_TTL_SECONDS = 6 * 3600
CARE_SCHEDULE_RETRY_MIN_SECONDS = 600
CARE_SCHEDULE_RETRY_MAX_SECONDS = 6 * 3600

type LkosKitaConfigEntry = ConfigEntry["LkosKitaCoordinator"]


def _update_interval_from_options(entry: LkosKitaConfigEntry) -> timedelta:
    """Poll interval from ``entry.options``, falling back to the default.

    Existing config entries created before this option existed have no
    ``update_interval_minutes`` key in ``options`` at all - ``dict.get``
    on it then returns ``None`` (NOT the key itself with a None value),
    so those installations keep polling at DEFAULT_UPDATE_INTERVAL (15
    min) exactly as before, until the user actively sets the option via
    the options flow (see config_flow.py).
    """
    minutes = entry.options.get(CONF_UPDATE_INTERVAL_MINUTES)
    if minutes is None:
        return DEFAULT_UPDATE_INTERVAL
    return timedelta(minutes=minutes)


def _ha_today_iso() -> str:
    """Fetch day in HA's configured timezone (not the container's)."""
    return dt_util.now().date().isoformat()


class LkosKitaCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetches mealplan/diary/attendance/messages once per interval."""

    def __init__(
        self, hass: HomeAssistant, entry: LkosKitaConfigEntry, client: LkosKitaApiClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=_update_interval_from_options(entry),
        )
        self.client = client
        self._user_id: int | None = None
        # All NON-archived children, resolved once from /users/me (see
        # _ensure_children()). Each entry is {"id", "institution_id",
        # "name"}. Order is preserved from the API response; entities.py/
        # sensor.py/calendar.py treat children[0] as "the" legacy child -
        # the one whose entity/unique_ids must stay unchanged from the
        # single-child era (see those modules for the back-compat split).
        self._children: list[dict[str, Any]] = []
        # Kept for backward compatibility with any external code reading
        # these directly; always mirrors children[0] once resolved (or
        # None if there are no active children at all).
        self._child_id: int | None = None
        self._institution_id: int | None = None
        # key -> (valid-until monotonic time, value), see _cached_slow().
        self._slow_cache: dict[str, tuple[float, Any]] = {}

    def _update_entry_token(self, token: str) -> None:
        if self.config_entry and self.config_entry.data.get(CONF_SESSION_TOKEN) != token:
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_SESSION_TOKEN: token},
            )

    @property
    def children(self) -> list[dict]:
        """All currently-known, non-archived children (see _ensure_children).

        Returns a copy; callers (sensor.py/calendar.py async_setup_entry)
        must not mutate it. Empty list if there are no active children at
        all, or if /users/me could not be resolved yet - callers must
        handle that (create zero entities, never crash) rather than assume
        at least one entry.
        """
        return list(self._children)

    async def _ensure_children(self) -> None:
        """Resolve all NON-archived children (and their institution ids).

        Only runs once per coordinator lifetime - these ids don't change.
        The live Child.State (CheckedIn/CheckedOut/...) does change
        throughout the day though, so it is NOT cached here - see
        _fetch_all_children_data(), which re-fetches /users/me every
        update.

        children[0] (if any) is treated as "the" legacy child by
        sensor.py/calendar.py: it keeps the exact unique_ids/device used
        before multi-child support existed. Archived children (IsArchived
        or Institution.Name == "Archive", see api.py is_child_archived)
        are excluded entirely - they never get entities.
        """
        if self._children:
            return
        try:
            me_data = await self.client.get_me()
        except LkosKitaApiError as err:
            _LOGGER.debug("Could not resolve children from /users/me: %s", err)
            return
        active_children = self.client.extract_active_children(me_data)
        children: list[dict] = []
        for child in active_children:
            child_id = get_ci(child, "Id")
            if child_id is None:
                continue
            children.append(
                {
                    "id": int(child_id),
                    "institution_id": self.client.extract_child_institution_id(child),
                    "name": self.client.extract_child_name(child),
                }
            )
        if not children:
            _LOGGER.debug("No active (non-archived) children found in /users/me response")
            return
        self._children = children
        # Legacy single-child attrs, mirrored from children[0] for any
        # external code that still reads them directly.
        self._child_id = children[0]["id"]
        self._institution_id = children[0]["institution_id"]

    async def _fetch_mealplan_and_diary(self, today: str) -> tuple[Any, Any, Any]:
        """Resolve today's mealplan/diary calendar-item ids, then fetch them.

        GET /calendar/details/{id}/mealplan|diary takes a calendar-item Id
        from /calendar/calendaritems/{start}/{end} (BaseCalendarItem.Id),
        NOT a plain date string - see api.py get_mealplan()/get_diary()
        docstrings. A day without a matching item (no mealplan/diary entry
        published yet) is normal and yields None, not an error.

        This endpoint is account-wide, not per-child (the decompiled API
        has no child-id parameter for it) - the same mealplan/diary is
        therefore shown on every child's sensors, identically. This is a
        known API limitation, not an oversight.

        Also returns the raw ``calendar_items`` list (3rd tuple element)
        so callers can reuse the SAME already-fetched response for the
        "Tagesjournal" (SleepRegistration/HealthStatus items, see
        api.py's ``extract_journal_events``) without a second network
        call - unlike MealPlan/Diary, those item types need no separate
        detail fetch, just filtering of this list.
        """
        calendar_items = await self._safe_call(self.client.get_calendar_items, today, today)
        mealplan_item_id = self.client.find_calendar_item_id(calendar_items, "MealPlan")
        diary_item_id = self.client.find_calendar_item_id(calendar_items, "Diary")

        mealplan = (
            await self._safe_call(self.client.get_mealplan, mealplan_item_id)
            if mealplan_item_id
            else None
        )
        diary = (
            await self._safe_call(self.client.get_diary, diary_item_id)
            if diary_item_id
            else None
        )
        return mealplan, diary, calendar_items

    async def _fetch_all_children_data(
        self, today: str, calendar_items: Any = None
    ) -> dict[str, dict]:
        """Per-child data: live attendance state/detail + daily messages.

        Re-fetches /users/me once per update (for the live Child.State,
        same reasoning as the old _fetch_attendance_state()) and then, for
        every known active child, fetches its dailymessages and (if an
        institution id is known) its detailed attendance day. Returns a
        dict keyed by the child's id as a string (JSON-friendly, and what
        sensor.py/calendar.py look up with str(child["id"])).

        ``calendar_items`` is the SAME list already fetched by
        ``_fetch_mealplan_and_diary`` for today - reused here (no extra
        network call) to build each child's "Tagesjournal"
        (SleepRegistration/HealthStatus events, see api.py's
        ``extract_journal_events``). ``None``/missing is tolerated (e.g.
        if that fetch itself failed) and simply yields an empty journal
        list for every child, never a crash.

        Never raises for a single child's endpoint failing - follows the
        same non-fatal _safe_call() pattern as everything else here, so
        one child's dailymessages/attendance 403/404 cannot break the
        other children's sensors.
        """
        me_data = await self._safe_call(self.client.get_me)
        active_children = self.client.extract_active_children(me_data) if me_data else []
        state_by_id: dict[int, Any] = {}
        for child in active_children:
            raw_id = get_ci(child, "Id")
            if raw_id is not None:
                state_by_id[int(raw_id)] = self.client.extract_child_state(child)

        result: dict[str, dict] = {}
        for child_idx, child in enumerate(self._children):
            child_id = child["id"]
            daily_messages = await self._fetch_daily_messages(child_id)
            attendance_state = state_by_id.get(child_id)
            attendance_detail, attendance_weeks = await self._fetch_attendance(
                child_id, child["institution_id"], today
            )
            journal = self.client.extract_journal_events(calendar_items, child_id)
            checkin_today = dt_util.now().date()
            try:
                checkin_time = earliest_checkin_time(
                    calendar_items, child_id, checkin_today, dt_util.DEFAULT_TIME_ZONE
                )
            except Exception:  # noqa: BLE001 - fail-open, only feeds a helper default
                checkin_time = None
            try:
                checkout_time = latest_checkout_time(
                    calendar_items, child_id, checkin_today, dt_util.DEFAULT_TIME_ZONE
                )
            except Exception:  # noqa: BLE001 - fail-open, only feeds a helper default
                checkout_time = None
            bulletin = await self._fetch_bulletin(child_id)
            holidays = await self._fetch_holidays(child_id)
            try:
                holiday_fallback = fallback_periods(
                    calendar_items,
                    vacation_days_from_attendance(attendance_weeks),
                    checkin_today,
                )
            except Exception:  # noqa: BLE001 - fail-open, only feeds the Ferien sensor
                holiday_fallback = []
            opening_hours = await self._fetch_opening_hours(child["institution_id"])
            pickup_persons = await self._fetch_pickup_persons()
            care_schedule = await self._maybe_fetch_care_schedule(child_idx, child_id)
            result[str(child_id)] = {
                "care_schedule": care_schedule,
                "bulletin": bulletin,
                "holidays": holidays,
                "holiday_fallback": holiday_fallback,
                "opening_hours": opening_hours,
                "pickup_persons": pickup_persons,
                "name": child["name"],
                "daily_messages": daily_messages,
                "attendance_state": attendance_state,
                "attendance_detail": attendance_detail,
                "journal": journal,
                "checkin_time": checkin_time,
                "checkin_date": checkin_today.isoformat(),
                "checkout_time": checkout_time,
                "checkout_date": checkin_today.isoformat(),
            }
        return result

    async def _fetch_bulletin(self, child_id: int) -> Any:
        """GET /users/{parent}/bulletin?limitToUser={child}, strictly fail-open.

        Any problem (HTTP error incl. 401/403/404, network, missing user
        id, anything unexpected) yields ``None`` and never propagates: the
        bulletin is an optional extra and must not affect the other
        sensors or trigger a re-logon/auth failure of the whole update.
        """
        try:
            user_id = self._user_id
            if user_id is None:
                return None
            return await self.client.get_bulletin(user_id, child_id=child_id)
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("Bulletin fetch failed (non-fatal): %r", err)
            return None

    async def _cached_slow(
        self, key: str, fetch, ttl: float = SLOW_TTL_SECONDS
    ) -> Any:
        """Strictly fail-open fetch for rarely changing data, cached 1 h.

        ``fetch`` is a zero-arg coroutine function. Any exception yields
        the previous good value (or ``None``) and a retry after
        ``SLOW_RETRY_SECONDS``; nothing propagates, so optional extras can
        neither lengthen every poll nor trigger a re-logon.
        """
        now = time.monotonic()
        cache = self.__dict__.setdefault("_slow_cache", {})
        cached = cache.get(key)
        if cached is not None and now < cached[0]:
            return cached[1]
        try:
            value = await fetch()
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("Optional fetch %s failed (non-fatal): %r", key, err)
            cache[key] = (now + SLOW_RETRY_SECONDS, cached[1] if cached else None)
            return cached[1] if cached else None
        cache[key] = (now + ttl, value)
        return value

    async def _fetch_absence_list(self) -> Any:
        """GET /AbsenceList structure probe, read-only, fail-open, no entity.

        Cached 6 h after a success; after a failure (``None``) the next try
        waits 10 min, doubling per consecutive failure up to 6 h. Per real
        success exactly one DEBUG line ``AbsenceList structure: ...`` (type,
        length, key names only, never contents). Structure NOT live-confirmed.
        """
        now = time.monotonic()
        state = self.__dict__.setdefault(
            "_absence_list_state", {"until": 0.0, "value": None, "fails": 0}
        )
        if now < state["until"]:
            return state["value"]
        try:
            raw = await self.client.get_absence_list()
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("AbsenceList fetch failed (%s)", type(err).__name__)
            raw = None
        if raw is None:
            state["fails"] += 1
            backoff = min(
                ABSENCE_LIST_RETRY_MIN_SECONDS * 2 ** (state["fails"] - 1),
                ABSENCE_LIST_RETRY_MAX_SECONDS,
            )
            state["until"] = now + backoff
            return state["value"]
        _LOGGER.debug("AbsenceList structure: %s", describe_absence_list_structure(raw))
        state.update(until=now + ABSENCE_LIST_TTL_SECONDS, value=raw, fails=0)
        return raw

    def _care_schedule_enabled(self, child_idx: int, child_id: int) -> bool:
        """Ist der Betreuungsplan-Sensor dieses Kindes aktiviert? (0.49.4)

        Nur mit Merker (Einmal-Deaktivierung gelaufen), vorhandenem
        Registry-Eintrag und ``disabled_by`` None. Neuinstallation (noch kein
        Eintrag), fehlender Merker oder jeder Fehler -> False (kein Abruf).
        """
        try:
            entry = getattr(self, "config_entry", None)
            hass = getattr(self, "hass", None)
            if entry is None or hass is None:
                return False
            if not entry.data.get(CONF_CARE_SCHEDULE_DISABLED_MARKER):
                return False
            device = entry.entry_id if child_idx == 0 else f"{entry.entry_id}_{child_id}"
            registry = async_get_entity_registry(hass)
            entity_id = registry.async_get_entity_id(
                "sensor", DOMAIN, f"{device}_{CARE_SCHEDULE_KEY}"
            )
            if entity_id is None:
                return False
            reg_entry = registry.async_get(entity_id)
            return reg_entry is not None and reg_entry.disabled_by is None
        except Exception:  # noqa: BLE001 - im Zweifel kein Abruf
            return False

    async def _maybe_fetch_care_schedule(self, child_idx: int, child_id: int) -> Any:
        """GET /schedule nur, wenn der Betreuungsplan des Kindes aktiviert ist (0.49.4)."""
        if not self._care_schedule_enabled(child_idx, child_id):
            return None
        return await self._fetch_care_schedule(child_id)

    async def _fetch_care_schedule(self, child_id: int) -> Any:
        """GET /users/{child}/schedule (Betreuungsplan), read-only, fail-open.

        Per child: cached 6 h after a success; after a failure the previous
        good value stays and the next try waits 10 min, doubling up to 6 h.
        Only the first successful fetch per child logs one DEBUG line
        ``CareSchedule structure: ...`` (key names/counts, never values).
        Structure NOT live-confirmed.
        """
        now = time.monotonic()
        states = self.__dict__.setdefault("_care_schedule_state", {})
        state = states.setdefault(
            child_id, {"until": 0.0, "value": None, "fails": 0, "logged": False}
        )
        if now < state["until"]:
            return state["value"]
        try:
            raw = await self.client.get_care_schedule(child_id)
        except Exception as err:  # noqa: BLE001 - deliberate fail-open
            _LOGGER.debug("CareSchedule fetch failed (%s)", type(err).__name__)
            raw = None
        if raw is None:
            state["fails"] += 1
            state["until"] = now + min(
                CARE_SCHEDULE_RETRY_MIN_SECONDS * 2 ** (state["fails"] - 1),
                CARE_SCHEDULE_RETRY_MAX_SECONDS,
            )
            return state["value"]
        if not state["logged"]:
            _LOGGER.debug(
                "CareSchedule structure: %s", describe_care_schedule_structure(raw)
            )
            state["logged"] = True
        state.update(until=now + CARE_SCHEDULE_TTL_SECONDS, value=raw, fails=0)
        return raw

    async def _fetch_mailbox(self) -> Any:
        """GET /mails, strictly fail-open, cached for one poll interval.

        Account-level. Logs only the response structure (type, length, key
        names of the first entry) at DEBUG, never contents. Structure NOT
        live-confirmed.
        """

        async def _get() -> Any:
            raw = await self.client.get_mails()
            _LOGGER.debug("Mails response structure: %s", describe_structure(raw))
            return raw

        ttl = getattr(self, "_mail_ttl", None)
        if not isinstance(ttl, (int, float)) or ttl <= 0:
            interval = getattr(self, "update_interval", None)
            ttl = max(interval.total_seconds() - 5, 1) if interval else MAIL_TTL_SECONDS
        return await self._cached_slow("mails", _get, ttl=ttl)

    @staticmethod
    async def _log_structure(label: str, call) -> Any:
        """Await ``call``; log exactly one structure line (also on failure).

        Without the failure line a 403/404 left no trace at all under the
        "structure" search term (only the generic "Optional fetch ... failed").
        """
        try:
            raw = await call
        except Exception as err:  # noqa: BLE001 - re-raised, only logged
            _LOGGER.debug("%s structure: fetch failed (%r)", label, err)
            raise
        _LOGGER.debug("%s structure: %s", label, describe_messenger_structure(raw))
        return raw

    async def _fetch_messenger(self) -> dict[str, Any]:
        """Messenger thread list + badge counts, read-only, fail-open.

        Account-level, cached for one poll interval minus 5 s (like the
        mailbox); after a failure (403/404/timeout/anything) the next try
        happens after ``SLOW_RETRY_SECONDS`` (negative cache). Only the
        response structure is logged at DEBUG, never contents. The thread
        history is only read via ``_fetch_messenger_senders`` when the option
        ``messenger_fetch_sender`` is on (0.49.0). Structure NOT live-confirmed.
        """
        ttl = getattr(self, "_mail_ttl", None)
        if not isinstance(ttl, (int, float)) or ttl <= 0:
            interval = getattr(self, "update_interval", None)
            ttl = max(interval.total_seconds() - 5, 1) if interval else MAIL_TTL_SECONDS
        child_ids = [c["id"] for c in getattr(self, "_children", [])]

        async def _threads() -> Any:
            return await self._log_structure(
                "Messenger threads", self.client.get_messenger_threads()
            )

        async def _badges() -> Any:
            return await self._log_structure(
                "Messenger badges",
                self.client.get_messenger_badges(self._user_id, child_ids),
            )

        threads = await self._cached_slow("messenger_threads", _threads, ttl=ttl)
        badges = None
        if self._user_id is not None:
            badges = await self._cached_slow("messenger_badges", _badges, ttl=ttl)
        senders = await self._fetch_messenger_senders(threads, child_ids)
        return {"threads": threads, "badges": badges, "child_ids": child_ids, "senders": senders}

    async def _fetch_messenger_senders(self, threads: Any, child_ids: list[int]) -> dict[str, Any]:
        """Optional (0.49.0): sender of each child's newest message, read-only.

        Only with the option ``messenger_fetch_sender`` ON (default OFF);
        otherwise ``GetContactBookByChatId`` is never called (it might mark
        the thread as read for the staff). At most one call per new message:
        cached per chat id with the timestamp of its newest message; a thread
        shared by several children (group) is fetched once. Errors are
        fail-open and NOT retried for the same message. Logs only the
        structure (``Messenger thread structure: ...``) or the error type,
        never names, texts or chat ids. Returns ``{thread key: {"sender",
        "sender_is_staff"}}`` for ``summarize_messenger``.
        """
        entry = getattr(self, "config_entry", None)
        options = getattr(entry, "options", None) or {}
        if not options.get(CONF_MESSENGER_FETCH_SENDER, DEFAULT_MESSENGER_FETCH_SENDER):
            return {}
        cache = self.__dict__.setdefault("_messenger_sender_cache", {})
        result: dict[str, Any] = {}
        for child_id in child_ids or [None]:
            try:
                ref = latest_thread_ref(threads, child_id, child_ids)
            except Exception:  # noqa: BLE001 - fail-open
                ref = None
            if not ref or not ref["chat_id"] or not ref["institution_id"]:
                continue
            cached = cache.get(ref["chat_id"])
            if cached is None or cached[0] != ref["key"]:
                details = None
                try:
                    raw = await self.client.get_messenger_thread(
                        ref["institution_id"], ref["chat_id"]
                    )
                    _LOGGER.debug(
                        "Messenger thread structure: %s", describe_messenger_structure(raw)
                    )
                    details = extract_latest_sender(raw)
                except Exception as err:  # noqa: BLE001 - deliberate fail-open
                    _LOGGER.debug(
                        "Messenger thread structure: fetch failed (%s)",
                        getattr(err, "status_code", None) or type(err).__name__,
                    )
                cached = (ref["key"], details)
                cache[ref["chat_id"]] = cached
            if cached[1]:
                result[ref["key"]] = cached[1]
        return result

    async def _fetch_holidays(self, child_id: int) -> dict[str, Any]:
        """Holiday + vacation periods of one child, fail-open, cached 1 h."""

        async def _both() -> dict[str, Any]:
            result: dict[str, Any] = {}
            for name, method in (
                ("holiday", "get_holiday_periods"),
                ("vacation", "get_vacation_periods"),
            ):
                try:
                    result[name] = await getattr(self.client, method)(child_id)
                except Exception as err:  # noqa: BLE001 - deliberate fail-open
                    _LOGGER.debug("%s fetch failed (non-fatal): %r", method, err)
                    result[name] = None
            return result

        return await self._cached_slow(f"holidays:{child_id}", _both)

    async def _fetch_opening_hours(self, institution_id: int | None) -> Any:
        """GET /institutions/{id}/openinghours, fail-open, cached 1 h."""
        if institution_id is None:
            return None
        return await self._cached_slow(
            f"opening_hours:{institution_id}",
            lambda: self.client.get_opening_hours(institution_id),
        )

    async def _fetch_pickup_persons(self) -> Any:
        """GET /users/{parent}/GetPickupPersons, fail-open, cached 1 h.

        Account-level (the path takes the parent's id), shared by all
        children's sensors.
        """
        user_id = getattr(self, "_user_id", None)
        if user_id is None:
            return None
        return await self._cached_slow(
            "pickup_persons", lambda: self.client.get_pickup_persons(user_id)
        )

    def cached_pickup_persons(self) -> Any:
        """Last good raw ``GetPickupPersons`` result (no I/O), else ``None``.

        Read by the Abholung helper entities/dry run; fail-open: an
        unavailable or empty list simply leaves free text as the only way.
        """
        cached = self.__dict__.get("_slow_cache", {}).get("pickup_persons")
        return cached[1] if cached else None

    async def async_fetch_absence_history(self, child_id: int, absence_type: str) -> Any:
        """Absence history of one child/type (Cause/Comment), fail-open.

        Called by calendar.py only when a requested window contains an
        Absence item. The endpoint is not windowed, so the result is cached
        per child and type (15 min) and shared by every calendar request.
        Any error yields ``None``/the previous value, never an exception.
        """
        return await self._cached_slow(
            f"absence:{child_id}:{absence_type}",
            lambda: self.client.get_absence_history(child_id, absence_type),
            ttl=ABSENCE_HISTORY_TTL_SECONDS,
        )

    async def _fetch_attendance(
        self, child_id: int, institution_id, today: str
    ) -> tuple[Any, Any]:
        """One ``attendanceWeeks`` call -> ``(today's day, raw weeks)``.

        The raw weeks are kept for the holiday fallback (vacation days), so
        no additional API call is needed. Both ``None`` without institution id
        or on a non-fatal error.
        """
        if institution_id is None:
            return None, None
        attendance_weeks = await self._safe_call(
            self.client.get_attendance_weeks, child_id, institution_id
        )
        return self.client.find_attendance_day(attendance_weeks, today), attendance_weeks

    async def _fetch_attendance_detail(
        self, child_id: int, institution_id, today: str
    ):
        """Optional, more detailed attendance day via get_attendance_weeks().

        Non-fatal if the endpoint 404s/403s or the institution id is
        unknown - same pattern as mealplan/diary.
        """
        return (await self._fetch_attendance(child_id, institution_id, today))[0]

    async def _fetch_daily_messages(self, child_id: int) -> Any:
        """GET /users/{child_id}/dailymessages, for one specific child."""
        return await self._safe_call(self.client.get_daily_messages, child_id)

    async def _async_setup(self) -> None:
        """One-time setup: make sure we have a valid session + user/children."""
        if not self.client.session_token:
            try:
                token = await self.client.try_logon()
                self._update_entry_token(token)
            except LkosKitaAuthError as err:
                raise ConfigEntryAuthFailed("Logon rejected, please re-authenticate") from err
            except LkosKitaApiError as err:
                raise UpdateFailed(f"Could not log in: {err}") from err
        if self._user_id is None:
            self._user_id = await self.client.fetch_user_id()
        await self._ensure_children()

    async def _async_update_data(self) -> dict[str, Any]:
        today = _ha_today_iso()
        try:
            if not self.client.session_token:
                token = await self.client.try_logon()
                self._update_entry_token(token)

            if self._user_id is None:
                self._user_id = await self.client.fetch_user_id()
            await self._ensure_children()

            mealplan, diary, calendar_items = await self._fetch_mealplan_and_diary(today)
            unread_mail = await self._safe_call(self.client.get_unread_mail_count)
            mailbox = await self._fetch_mailbox()
            messenger = await self._fetch_messenger()
            await self._fetch_absence_list()
            children_data = await self._fetch_all_children_data(today, calendar_items)
        except LkosKitaAuthError as err:
            # Only a real 401/406/410/251 (LkosKitaAuthError) lands here - a
            # generic 403 on a single endpoint (e.g. dailymessages, see
            # api.py LkosKitaForbiddenError) is handled as a non-fatal
            # endpoint error by _safe_call above instead and never reaches
            # this except block, so it can no longer abort the whole
            # integration the way it used to.
            _LOGGER.debug("Auth error during update (%s), trying re-logon", err)
            try:
                token = await self.client.try_logon()
                self._update_entry_token(token)
                self._user_id = await self.client.fetch_user_id()
                await self._ensure_children()
                mealplan, diary, calendar_items = await self._fetch_mealplan_and_diary(today)
                unread_mail = await self._safe_call(self.client.get_unread_mail_count)
                mailbox = await self._fetch_mailbox()
                messenger = await self._fetch_messenger()
                await self._fetch_absence_list()
                children_data = await self._fetch_all_children_data(today, calendar_items)
            except LkosKitaAuthError as reauth_err:
                raise ConfigEntryAuthFailed("Session expired, please re-authenticate") from reauth_err
            except LkosKitaApiError as api_err:
                raise UpdateFailed(f"Error communicating with API: {api_err}") from api_err
        except LkosKitaApiError as err:
            raise UpdateFailed(f"Error communicating with API: {err}") from err

        # Backward compatibility: the top-level flat keys below always
        # mirror the LEGACY child (children[0], or empty/None if there are
        # no active children at all) - this is exactly what the
        # single-child-era sensors/calendar read, so their values are
        # unaffected by multi-child support. Additional children's data
        # lives only under "children"; see sensor.py/calendar.py for how
        # per-child entities read it.
        legacy_key = str(self._children[0]["id"]) if self._children else None
        legacy_data = children_data.get(legacy_key, {}) if legacy_key else {}

        return {
            "mealplan": mealplan,
            "diary": diary,
            "daily_messages": legacy_data.get("daily_messages"),
            "unread_mail": unread_mail,
            "mailbox": mailbox,
            "messenger": messenger,
            "attendance_state": legacy_data.get("attendance_state"),
            "attendance_detail": legacy_data.get("attendance_detail"),
            "journal": legacy_data.get("journal"),
            "bulletin": legacy_data.get("bulletin"),
            "holidays": legacy_data.get("holidays"),
            "holiday_fallback": legacy_data.get("holiday_fallback"),
            "opening_hours": legacy_data.get("opening_hours"),
            "pickup_persons": legacy_data.get("pickup_persons"),
            "care_schedule": legacy_data.get("care_schedule"),
            "fetched_date": today,
            "children": children_data,
        }

    async def async_fetch_calendar_range(self, start_date: str, end_date: str) -> Any:
        """Fetch /calendar/calendaritems for an arbitrary date range.

        Used by calendar.py's CalendarEntity.async_get_events(), which needs
        whatever range HA asks for (not just "today" like
        _fetch_mealplan_and_diary() above). Reuses the coordinator's
        existing login/session-refresh logic instead of duplicating it:
        logs in first if there is no session yet, retries once after a
        LkosKitaAuthError (mirrors _async_update_data()'s re-logon branch),
        and raises ConfigEntryAuthFailed if that retry also fails so HA's
        reauth flow kicks in exactly like it does for the regular update.

        Returns None (non-fatal) for any other LkosKitaApiError - a 404/403
        on a given range should not break the calendar entity, same
        reasoning as _safe_call() for the sensor-backing data below.
        """
        try:
            if not self.client.session_token:
                token = await self.client.try_logon()
                self._update_entry_token(token)
            return await self.client.get_calendar_items(start_date, end_date)
        except LkosKitaAuthError:
            try:
                token = await self.client.try_logon()
                self._update_entry_token(token)
                return await self.client.get_calendar_items(start_date, end_date)
            except LkosKitaAuthError as err:
                raise ConfigEntryAuthFailed(
                    "Session expired, please re-authenticate"
                ) from err
            except LkosKitaApiError as err:
                _LOGGER.debug(
                    "Non-fatal error re-fetching calendar range %s..%s: %s",
                    start_date,
                    end_date,
                    err,
                )
                return None
        except LkosKitaApiError as err:
            _LOGGER.debug(
                "Non-fatal error fetching calendar range %s..%s: %s", start_date, end_date, err
            )
            return None

    @staticmethod
    async def _safe_call(func, *args):
        """Call an endpoint but don't let one failing endpoint kill all sensors.

        Any LkosKitaApiError that is NOT a real LkosKitaAuthError is
        treated as non-fatal here - this includes the 404s on mealplan/diary
        for days without an entry AND a generic 403 (LkosKitaForbiddenError,
        a LkosKitaApiError subclass, e.g. on dailymessages): both are
        endpoint-specific, not session-level, failures.
        """
        try:
            return await func(*args)
        except LkosKitaAuthError:
            raise
        except LkosKitaApiError as err:
            _LOGGER.debug("Non-fatal endpoint error: %s", err)
            return None
