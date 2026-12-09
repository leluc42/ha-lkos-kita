"""The LK Osnabrück Kita integration."""
from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LkosKitaApiClient
from .const import (
    CONF_INSTANCE_GUID,
    CONF_PASSWORD,
    CONF_SESSION_TOKEN,
    CONF_USERNAME,
    PLATFORMS,
)
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> bool:
    """Set up LK Osnabrück Kita from a config entry."""
    session = async_get_clientsession(hass)
    client = LkosKitaApiClient(
        session,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        instance_guid=entry.data.get(CONF_INSTANCE_GUID, ""),
        session_token=entry.data.get(CONF_SESSION_TOKEN),
    )

    coordinator = LkosKitaCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
