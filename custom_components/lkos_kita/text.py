"""Text platform: Krankmeldung Kommentar, one per child.

Optional free-text field - same per-child device as select.py/date.py/
button.py (see entity.py). Defaults to an empty string.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.components.text import TextEntity, TextEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import CHECKIN_MESSAGE_MAX_LENGTH, CONF_USERNAME, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry
from .entity import (
    HELPER_ABHOLUNG_ABHOLZEIT,
    HELPER_ABHOLUNG_ANKUNFT,
    HELPER_ABHOLUNG_FREITEXT,
    HELPER_ABHOLUNG_KOMMENTAR,
    HELPER_CHECKIN_MESSAGE_TEXT,
    HELPER_KOMMENTAR,
    register_krankmeldung_helper,
    resolve_child_device_context,
)

_LOGGER = logging.getLogger(__name__)

_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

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
ABHOLUNG_ANKUNFT_DESCRIPTION = TextEntityDescription(
    key="abholung_ankunft", name="Bringzeit", icon="mdi:clock-in"
)
ABHOLUNG_ABHOLZEIT_DESCRIPTION = TextEntityDescription(
    key="abholung_abholzeit", name="Abholzeit", icon="mdi:clock-out"
)

CHECKIN_MESSAGE_TEXT_DESCRIPTION = TextEntityDescription(
    key="checkin_message_text", name="Text", icon="mdi:message-text-outline"
)

# Empty or HH:MM (server-side validation in services.py is authoritative).
TIME_PATTERN = r"^(([01]\d|2[0-3]):[0-5]\d)?$"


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
        for cls in _ABHOLUNG_CLASSES:
            extra: dict[str, Any] = {"coordinator": coordinator} if issubclass(cls, _LkosKitaAbholungAutoTimeText) else {}
            entities.append(
                cls(
                    hass,
                    entry.entry_id,
                    username,
                    legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id,
                    **({**extra, "child_id": children[0].get("id")} if extra else {}),
                )
            )
            for child in children[1:]:
                entities.append(cls(hass, entry.entry_id, username, child=child, **extra))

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
        )
        self._attr_unique_id = f"{device_identifier}_{self.entity_description.key}"
        self._attr_device_info = device_info
        self._attr_native_value = ""
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    async def async_set_value(self, value: str) -> None:
        self._attr_native_value = value
        self.async_write_ha_state()

    async def async_reset_to_default(self) -> None:
        self._attr_native_value = ""
        self.async_write_ha_state()


class LkosKitaAbholungFreitextText(_LkosKitaAbholungText):
    """text.<kind>_abholung_freitext - abweichende Person als Freitext (Alternate)."""

    entity_description = ABHOLUNG_FREITEXT_DESCRIPTION
    _attr_translation_key = "abholung_freitext"
    _helper_kind = HELPER_ABHOLUNG_FREITEXT


class LkosKitaAbholungKommentarText(_LkosKitaAbholungText):
    """text.<kind>_abholung_kommentar - optional comment."""

    entity_description = ABHOLUNG_KOMMENTAR_DESCRIPTION
    _attr_translation_key = "abholung_kommentar"
    _helper_kind = HELPER_ABHOLUNG_KOMMENTAR


class _LkosKitaAbholungAutoTimeText(_LkosKitaAbholungText):
    """Time helper (HH:MM) prefilled from the coordinator data (no extra API call).

    Subclasses name the coordinator keys in ``_data_time_key`` / ``_data_date_key``.
    The value is prefilled as long as the user has not typed anything. A user value is never
    overwritten. Reset (empty, auto-fill again) after a dry run and at
    00:00:05. Never restored after a restart: the value comes from the
    coordinator data again.
    """

    _attr_native_max = 5
    _attr_pattern = TIME_PATTERN
    _data_time_key: str
    _data_date_key: str

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
        coordinator: Any = None,
        child_id: Any = None,
    ) -> None:
        super().__init__(
            hass, entry_id, username, child=child, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id
        )
        self._coordinator = coordinator
        self._child_id = child_id if child_id is not None else (child or {}).get("id")
        self._user_set = False

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._apply_checkin()
        if self._coordinator is not None:
            add_listener = getattr(self._coordinator, "async_add_listener", None)
            if add_listener is not None:
                self.async_on_remove(add_listener(self._handle_coordinator_update))

        @callback
        def _midnight(_now: Any) -> None:
            # Stale data of the previous day must not refill right now.
            self._user_set = False
            self._attr_native_value = ""
            self._write_state()

        self.async_on_remove(async_track_time_change(self.hass, _midnight, hour=0, minute=0, second=5))

    def _checkin_time_today(self) -> str | None:
        """Today's value from the coordinator data, else None (fail-open)."""
        try:
            data = getattr(self._coordinator, "data", None)
            if not isinstance(data, dict) or self._child_id is None:
                return None
            child_data = (data.get("children") or {}).get(str(self._child_id))
            if not isinstance(child_data, dict):
                return None
            value = child_data.get(self._data_time_key)
            if child_data.get(self._data_date_key) != dt_util.now().date().isoformat():
                return None
            if not isinstance(value, str) or not _HHMM.match(value):
                return None
            return value
        except Exception:  # noqa: BLE001 - a helper default must never break anything
            _LOGGER.debug("Could not read check-in time", exc_info=True)
            return None

    def _apply_checkin(self) -> bool:
        """Auto-fill while untouched; returns True if the value changed."""
        if self._user_set:
            return False
        value = self._checkin_time_today() or ""
        if value == self._attr_native_value:
            return False
        self._attr_native_value = value
        return True

    def _write_state(self) -> None:
        if self.hass is not None:
            self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._apply_checkin():
            self._write_state()

    async def async_set_value(self, value: str) -> None:
        self._user_set = True
        await super().async_set_value(value)

    async def async_reset_to_default(self) -> None:
        self._user_set = False
        self._attr_native_value = ""
        self._apply_checkin()
        self._write_state()


class LkosKitaAbholungAnkunftText(_LkosKitaAbholungAutoTimeText):
    """text.<kind>_abholung_ankunft - "Abholung Bringzeit" (Arrive), HH:MM.

    Time at which the child is brought to the Kita that day; prefilled with
    today's check-in time.
    """

    entity_description = ABHOLUNG_ANKUNFT_DESCRIPTION
    _attr_translation_key = "abholung_ankunft"
    _helper_kind = HELPER_ABHOLUNG_ANKUNFT
    _data_time_key = "checkin_time"
    _data_date_key = "checkin_date"


class LkosKitaAbholungAbholzeitText(_LkosKitaAbholungAutoTimeText):
    """text.<kind>_abholung_abholzeit - "Abholung Abholzeit" (Leave), HH:MM.

    Pickup time; prefilled with today's check-out time (EndDate of a
    CheckedOut item) as long as the user has not typed anything.
    """

    entity_description = ABHOLUNG_ABHOLZEIT_DESCRIPTION
    _attr_translation_key = "abholung_abholzeit"
    _helper_kind = HELPER_ABHOLUNG_ABHOLZEIT
    _data_time_key = "checkout_time"
    _data_date_key = "checkout_date"


_ABHOLUNG_CLASSES = (
    LkosKitaAbholungFreitextText,
    LkosKitaAbholungKommentarText,
    LkosKitaAbholungAnkunftText,
    LkosKitaAbholungAbholzeitText,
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
