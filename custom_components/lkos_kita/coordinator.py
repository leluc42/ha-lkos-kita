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
from .const import DEFAULT_UPDATE_INTERVAL, DOMAIN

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

    async def _async_setup(self) -> None:
        """One-time setup: make sure we have a valid session + user id."""
        try:
            await self.client.try_logon()
        except LkosKitaAuthError as err:
            raise ConfigEntryAuthFailed("Logon rejected, please re-authenticate") from err
        except LkosKitaApiError as err:
            raise UpdateFailed(f"Could not log in: {err}") from err
        self._user_id = await self.client.fetch_user_id()

    async def _async_update_data(self) -> dict[str, Any]:
        today = date.today().isoformat()
        try:
            if self._user_id is None:
                self._user_id = await self.client.fetch_user_id()

            mealplan = await self._safe_call(self.client.get_mealplan, today)
            diary = await self._safe_call(self.client.get_diary, today)
            daily_messages = await self._safe_call(
                self.client.get_daily_messages, self._user_id
            )
            unread_mail = await self._safe_call(self.client.get_unread_mail_count)
        except LkosKitaAuthError as err:
            # Session expired - there is no documented refresh endpoint, so a
            # full re-auth (and, if the instance got un-trusted, a fresh 2FA
            # round) is required. Surfacing ConfigEntryAuthFailed makes HA
            # prompt the user through the config flow's reauth step.
            raise ConfigEntryAuthFailed("Session expired, please re-authenticate") from err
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
