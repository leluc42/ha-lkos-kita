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

from .const import ABHOLUNG_OTHER_PERSON, CHECKIN_MESSAGE_MAX_LENGTH, CONF_USERNAME, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry
from .entity import (
    HELPER_ABHOLUNG_FREITEXT,
    HELPER_ABHOLUNG_KOMMENTAR,
    HELPER_ABHOLUNG_PERSON,
    HELPER_CHECKIN_MESSAGE_TEXT,
    HELPER_KOMMENTAR,
    HelperChangeNotifier,
    add_helper_listener,
    get_krankmeldung_helpers,
    register_krankmeldung_helper,
    resolve_child_device_context,
)

_LOGGER = logging.getLogger(__name__)

KOMMENTAR_DESCRIPTION = TextEntityDescription(
    key="krankmeldung_kommentar",
    name="Kommentar",
    icon="mdi:comment-text-outline",
)

ABHOLUNG_FREITEXT_DESCRIPTION = TextEntityDescription(
    key="abholung_freitext", name="Freitext", icon="mdi:account-question-outline"
)
ABHOLUNG_KOMMENTAR_DESCRIPTION = TextEntityDescription(
    key="abholung_kommentar", name="Kommentar", icon="mdi:comment-text-outline"
)
CHECKIN_MESSAGE_TEXT_DESCRIPTION = TextEntityDescription(
    key="checkin_message_text", name="Text", icon="mdi:message-text-outline"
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
        legacy_child_id = children[0].get("id")
        entities.append(
            LkosKitaKrankmeldungKommentarText(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungKommentarText(hass, entry.entry_id, username, child=child))
        # Bringzeit/Abholzeit sind seit 0.46.1 time-Entities (time.py).
        for cls in _ABHOLUNG_CLASSES:
            entities.append(
                cls(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
            )
            for child in children[1:]:
                entities.append(cls(hass, entry.entry_id, username, child=child))

        entities.append(LkosKitaCheckinMessageText(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id))
        for child in children[1:]:
            entities.append(LkosKitaCheckinMessageText(hass, entry.entry_id, username, child=child))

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
        legacy_child_id: int | str | None = None,
    ) -> None:
        device_identifier, device_info, _child_id = resolve_child_device_context(
            entry_id,
            username,
            child=child,
            legacy_child_name=legacy_child_name,
            legacy_child_id=legacy_child_id,
            group=ENTITY_GROUPS.get(self.entity_description.key),
            hass=hass,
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


class _LkosKitaAbholungText(TextEntity):
    """Shared plumbing of the Abholung text helpers (default empty, never restored).

    Never restored on purpose: an old comment/time must not silently end up
    in a later report. Reset to empty after a successful dry run.
    """

    _attr_has_entity_name = True
    _helper_kind: str
    _attr_native_max = 255

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
    ) -> None:
        device_identifier, device_info, _child_id = resolve_child_device_context(
            entry_id,
            username,
            child=child,
            legacy_child_name=legacy_child_name,
            legacy_child_id=legacy_child_id,
            group=ENTITY_GROUPS.get(self.entity_description.key),
            hass=hass,
        )
        self._attr_unique_id = f"{device_identifier}_{self.entity_description.key}"
        self._attr_device_info = device_info
        self._attr_native_value = ""
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        self._registry_hass = hass
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    def _state_changed(self) -> None:
        """Write the state (HelperChangeNotifier hooks in here, 0.46.2)."""
        self.async_write_ha_state()

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value
        self._state_changed()

    async def async_reset_to_default(self) -> None:
        self._attr_native_value = ""
        self._state_changed()


class LkosKitaAbholungFreitextText(HelperChangeNotifier, _LkosKitaAbholungText):
    """text.<kind>_abholung_freitext - abweichende Person als Freitext (Alternate).

    0.47.1: nur verfuegbar, wenn im Person-Select "Andere Person" gewaehlt
    ist; folgt dessen Aenderungen ueber den Helfer-Listener.
    """

    entity_description = ABHOLUNG_FREITEXT_DESCRIPTION
    _attr_translation_key = "abholung_freitext"
    _helper_kind = HELPER_ABHOLUNG_FREITEXT

    @property
    def available(self) -> bool:
        person = get_krankmeldung_helpers(
            self._registry_hass, self._entry_id, self._device_identifier
        ).get(HELPER_ABHOLUNG_PERSON)
        return getattr(person, "current_option", None) == ABHOLUNG_OTHER_PERSON

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            add_helper_listener(
                self._registry_hass, self._entry_id, self._device_identifier, self.async_write_ha_state
            )
        )


class LkosKitaAbholungKommentarText(HelperChangeNotifier, _LkosKitaAbholungText):
    """text.<kind>_abholung_kommentar - optional comment."""

    entity_description = ABHOLUNG_KOMMENTAR_DESCRIPTION
    _attr_translation_key = "abholung_kommentar"
    _helper_kind = HELPER_ABHOLUNG_KOMMENTAR


_ABHOLUNG_CLASSES = (
    LkosKitaAbholungFreitextText,
    LkosKitaAbholungKommentarText,
)


class LkosKitaCheckinMessageText(_LkosKitaAbholungText):
    """text.<kind>_checkin_message_text - Text der Check-in Nachricht (dry run).

    Same plumbing as the Abholung text helpers (empty default, never
    restored, reset after a dry run); only the length limit differs.
    """

    entity_description = CHECKIN_MESSAGE_TEXT_DESCRIPTION
    _attr_translation_key = "checkin_message_text"
    _helper_kind = HELPER_CHECKIN_MESSAGE_TEXT
    _attr_native_max = CHECKIN_MESSAGE_MAX_LENGTH
