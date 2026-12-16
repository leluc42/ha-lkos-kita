"""Text platform: Krankmeldung Kommentar, one per child.

Optional free-text field - same per-child device as select.py/date.py/
button.py (see entity.py). Defaults to an empty string.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.text import TextEntity, TextEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import CONF_USERNAME
from .coordinator import LkosKitaConfigEntry
from .entity import HELPER_KOMMENTAR, register_krankmeldung_helper, resolve_child_device_context

_LOGGER = logging.getLogger(__name__)

KOMMENTAR_DESCRIPTION = TextEntityDescription(
    key="krankmeldung_kommentar",
    name="Abwesenheitskommentar",
    icon="mdi:comment-text-outline",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the Kommentar text helper for every active child's device."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[TextEntity] = []
    if children:
        legacy_child_name = children[0].get("name")
        entities.append(
            LkosKitaKrankmeldungKommentarText(hass, entry.entry_id, username, legacy_child_name=legacy_child_name)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungKommentarText(hass, entry.entry_id, username, child=child))

    async_add_entities(entities)


class LkosKitaKrankmeldungKommentarText(RestoreEntity, TextEntity):
    """text.<kind>_krankmeldung_kommentar - optional free text, default empty."""

    _attr_has_entity_name = True
    entity_description = KOMMENTAR_DESCRIPTION

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
    ) -> None:
        device_identifier, device_info, _child_id = resolve_child_device_context(
            entry_id, username, child=child, legacy_child_name=legacy_child_name
        )
        self._attr_unique_id = f"{device_identifier}_{self.entity_description.key}"
        self._attr_device_info = device_info
        self._attr_native_value = ""
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        register_krankmeldung_helper(hass, entry_id, device_identifier, HELPER_KOMMENTAR, self)

    async def async_added_to_hass(self) -> None:
        """Restore the last typed comment across a HA restart."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state not in (None, "unknown", "unavailable"):
            self._attr_native_value = last_state.state

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value
        self.async_write_ha_state()

    async def async_reset_to_default(self) -> None:
        """Back to empty (after a report)."""
        self._attr_native_value = ""
        self.async_write_ha_state()
