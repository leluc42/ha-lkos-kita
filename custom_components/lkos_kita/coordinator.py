"""DataUpdateCoordinator for the LKOS Kita integration."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import LkosKitaApiClient, LkosKitaApiError, LkosKitaAuthError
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

    def _update_entry_token(self, token: str) -> None:
        if self.config_entry and self.config_entry.data.get(CONF_SESSION_TOKEN) != token:
            self.hass.config_entries.async_update_entry(
                self.config_entry,
                data={**self.config_entry.data, CONF_SESSION_TOKEN: token},
            )

    async def _async_setup(self) -> None:
        """One-time setup: make sure we have a valid session + user id."""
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

    async def _async_update_data(self) -> dict[str, Any]:
        today = date.today().isoformat()
        try:
            if not self.client.session_token:
                token = await self.client.try_logon()
                self._update_entry_token(token)

            if self._user_id is None:
                self._user_id = await self.client.fetch_user_id()

            mealplan = await self._safe_call(self.client.get_mealplan, today)
            diary = await self._safe_call(self.client.get_diary, today)
            daily_messages = await self._safe_call(
                self.client.get_daily_messages, self._user_id
            )
            unread_mail = await self._safe_call(self.client.get_unread_mail_count)
        except LkosKitaAuthError as err:
            _LOGGER.debug("Auth error during update (%s), trying re-logon", err)
            try:
                token = await self.client.try_logon()
                self._update_entry_token(token)
                self._user_id = await self.client.fetch_user_id()
                mealplan = await self._safe_call(self.client.get_mealplan, today)
                diary = await self._safe_call(self.client.get_diary, today)
                daily_messages = await self._safe_call(
                    self.client.get_daily_messages, self._user_id
                )
                unread_mail = await self._safe_call(self.client.get_unread_mail_count)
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
            "fetched_date": today,
        }

    @staticmethod
    async def _safe_call(func, *args):
        """Call an endpoint but don't let one failing endpoint kill all sensors."""
        try:
            return await func(*args)
        except LkosKitaAuthError:
            raise
        except LkosKitaApiError as err:
            _LOGGER.debug("Non-fatal endpoint error: %s", err)
            return None