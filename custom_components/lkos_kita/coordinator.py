"""DataUpdateCoordinator for the LKOS Kita integration."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import LkosKitaApiClient, LkosKitaApiError, LkosKitaAuthError  # noqa: F401 (LkosKitaApiClient re-export for type hints)
from .const import CONF_SESSION_TOKEN, DEFAULT_UPDATE_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)

type LkosKitaConfigEntry = ConfigEntry["LkosKitaCoordinator"]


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
            update_interval=DEFAULT_UPDATE_INTERVAL,
        )
        self.client = client
        self._user_id: int | None = None
        # First child id, used for /users/{child_id}/dailymessages (see
        # api.py get_daily_messages() docstring: this endpoint takes a CHILD
        # id, not the parent's own user id - calling it with the user id was
        # observed live to return 403).
        self._child_id: int | None = None
        # Institution id of the first child, resolved from /users/me
        # together with _child_id. Needed for the optional, more detailed
        # get_attendance_weeks() call - see _fetch_attendance_detail().
        self._institution_id: int | None = None

    def _update_entry_token(self, token: str) -> None:
        if self.config_entry and self.config_entry.data.get(CONF_SESSION_TOKEN) != token:
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_SESSION_TOKEN: token},
            )

    async def _ensure_child_id(self) -> None:
        """Resolve the first child id (and institution id) from /users/me.

        Only runs once per coordinator lifetime - these ids don't change.
        The live Child.State (CheckedIn/CheckedOut/...) does change
        throughout the day though, so it is NOT cached here - see
        _fetch_attendance_state(), which re-fetches /users/me every update.
        """
        if self._child_id is not None:
            return
        try:
            me_data = await self.client.get_me()
        except LkosKitaApiError as err:
            _LOGGER.debug("Could not resolve child id from /users/me: %s", err)
            return
        child_ids = self.client.extract_child_ids(me_data)
        if child_ids:
            self._child_id = child_ids[0]
        else:
            _LOGGER.debug("No children found in /users/me response")
            return
        child = self.client.get_first_child(me_data)
        self._institution_id = self.client.extract_child_institution_id(child)

    async def _fetch_attendance_state(self) -> str | None:
        """Re-fetch /users/me and extract the live Child.State.

        No additional API endpoint is used here - /users/me is already
        called elsewhere by this integration (fetch_user_id/_ensure_child_id)
        - this just also reads it every update cycle so the attendance
        status sensor reflects check-in/check-out changes during the day,
        instead of only the value seen once at setup.
        """
        me_data = await self._safe_call(self.client.get_me)
        child = self.client.get_first_child(me_data)
        return self.client.extract_child_state(child)

    async def _fetch_attendance_detail(self, today: str) -> dict[str, Any] | None:
        """Optional, more detailed attendance day via get_attendance_weeks().

        Needs a resolved institution id (see _ensure_child_id). Non-fatal
        if the endpoint 404s/403s or the institution id is unknown - same
        pattern as mealplan/diary.
        """
        if self._child_id is None or self._institution_id is None:
            return None
        attendance_weeks = await self._safe_call(
            self.client.get_attendance_weeks, self._child_id, self._institution_id
        )
        return self.client.find_attendance_day(attendance_weeks, today)

    async def _fetch_mealplan_and_diary(self, today: str) -> tuple[Any, Any]:
        """Resolve today's mealplan/diary calendar-item ids, then fetch them.

        GET /calendar/details/{id}/mealplan|diary takes a calendar-item Id
        from /calendar/calendaritems/{start}/{end} (BaseCalendarItem.Id),
        NOT a plain date string - see api.py get_mealplan()/get_diary()
        docstrings. A day without a matching item (no mealplan/diary entry
        published yet) is normal and yields None, not an error.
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
        return mealplan, diary

    async def _fetch_daily_messages(self) -> Any:
        """GET /users/{child_id}/dailymessages, using the resolved child id."""
        if self._child_id is None:
            _LOGGER.debug("Skipping dailymessages: no child id resolved from /users/me")
            return None
        return await self._safe_call(self.client.get_daily_messages, self._child_id)

    async def _async_setup(self) -> None:
        """One-time setup: make sure we have a valid session + user/child id."""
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
        await self._ensure_child_id()

    async def _async_update_data(self) -> dict[str, Any]:
        today = date.today().isoformat()
        try:
            if not self.client.session_token:
                token = await self.client.try_logon()
                self._update_entry_token(token)

            if self._user_id is None:
                self._user_id = await self.client.fetch_user_id()
            await self._ensure_child_id()

            mealplan, diary = await self._fetch_mealplan_and_diary(today)
            daily_messages = await self._fetch_daily_messages()
            unread_mail = await self._safe_call(self.client.get_unread_mail_count)
            attendance_state = await self._fetch_attendance_state()
            attendance_detail = await self._fetch_attendance_detail(today)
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
                await self._ensure_child_id()
                mealplan, diary = await self._fetch_mealplan_and_diary(today)
                daily_messages = await self._fetch_daily_messages()
                unread_mail = await self._safe_call(self.client.get_unread_mail_count)
                attendance_state = await self._fetch_attendance_state()
                attendance_detail = await self._fetch_attendance_detail(today)
            except LkosKitaAuthError as reauth_err:
                raise ConfigEntryAuthFailed("Session expired, please re-authenticate") from reauth_err
            except LkosKitaApiError as api_err:
                raise UpdateFailed(f"Error communicating with API: {api_err}") from api_err
        except LkosKitaApiError as err:
            raise UpdateFailed(f"Error communicating with API: {err}") from err

        return {
            "mealplan": mealplan,
            "diary": diary,
            "daily_messages": daily_messages,
            "unread_mail": unread_mail,
            "attendance_state": attendance_state,
            "attendance_detail": attendance_detail,
            "fetched_date": today,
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
