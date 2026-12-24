"""Time platform: Abholung Bringzeit/Abholzeit, one pair per child (0.46.1).

Replaces the former text helpers ``text.<kind>_abholung_bringzeit`` /
``_abholzeit`` (HH:MM strings). Same behavior as before:

- prefilled from the coordinator data (no extra API call): Bringzeit with
  today's check-in time, Abholzeit with today's check-out time, as long as
  the user has not set a value; a user value is never overwritten;
- reset (empty, auto-fill again) after a dry run and at 00:00:05;
- never restored after a restart (the value comes from the coordinator).

The Abholung button (button.py) reads ``native_value`` (``datetime.time`` or
``None``) via the helper registry and passes it as ``HH:MM`` to services.py.
"""
from __future__ import annotations

import logging
import re
from datetime import time
from typing import Any

from homeassistant.components.time import TimeEntity, TimeEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.util import dt as dt_util

from .common import format_hhmm  # noqa: F401 - re-export (button/sensor)
from .const import CONF_USERNAME, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry
from .entity import (
    HELPER_ABHOLUNG_ABHOLZEIT,
    HELPER_ABHOLUNG_ANKUNFT,
    HelperChangeNotifier,
    register_krankmeldung_helper,
    resolve_child_device_context,
)

_LOGGER = logging.getLogger(__name__)

_HHMM = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")

# Keys wie bei den frueheren text-Entities (Gruppe, translation_key, Helfer-Art);
# die unique_id bekommt das Suffix "_time", damit sie sich eindeutig von den
# entfernten text-Eintraegen unterscheidet.
BRINGZEIT_DESCRIPTION = TimeEntityDescription(
    key="abholung_ankunft", name="Bringzeit", icon="mdi:clock-in"
)
ABHOLZEIT_DESCRIPTION = TimeEntityDescription(
    key="abholung_abholzeit", name="Abholzeit", icon="mdi:clock-out"
)
UNIQUE_ID_SUFFIX = "_time"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create Bringzeit/Abholzeit for every active child's Abholung device."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[TimeEntity] = []
    if children:
        legacy = children[0]
        for cls in (LkosKitaAbholungBringzeitTime, LkosKitaAbholungAbholzeitTime):
            entities.append(
                cls(
                    hass, entry.entry_id, username,
                    legacy_child_name=legacy.get("name"), legacy_child_id=legacy.get("id"),
                    coordinator=coordinator, child_id=legacy.get("id"),
                )
            )
            for child in children[1:]:
                entities.append(
                    cls(hass, entry.entry_id, username, child=child, coordinator=coordinator)
                )
    async_add_entities(entities)


class _LkosKitaAbholungAutoTime(HelperChangeNotifier, TimeEntity):
    """Shared plumbing: device, helper registry, auto-fill, resets."""

    _attr_has_entity_name = True
    _helper_kind: str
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
        device_identifier, device_info, _cid = resolve_child_device_context(
            entry_id,
            username,
            child=child,
            legacy_child_name=legacy_child_name,
            legacy_child_id=legacy_child_id,
            group=ENTITY_GROUPS.get(self.entity_description.key),
            hass=hass,
        )
        self._attr_unique_id = (
            f"{device_identifier}_{self.entity_description.key}{UNIQUE_ID_SUFFIX}"
        )
        self._attr_device_info = device_info
        self._attr_native_value = None
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        self._coordinator = coordinator
        self._child_id = child_id if child_id is not None else (child or {}).get("id")
        self._user_set = False
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._apply_auto()
        if self._coordinator is not None:
            add_listener = getattr(self._coordinator, "async_add_listener", None)
            if add_listener is not None:
                self.async_on_remove(add_listener(self._handle_coordinator_update))

        @callback
        def _midnight(_now: Any) -> None:
            # Stale data of the previous day must not refill right now.
            self._user_set = False
            self._attr_native_value = None
            self._state_changed()

        self.async_on_remove(async_track_time_change(self.hass, _midnight, hour=0, minute=0, second=5))

    def _auto_time_today(self) -> time | None:
        """Today's value from the coordinator data, else None (fail-open)."""
        try:
            data = getattr(self._coordinator, "data", None)
            if not isinstance(data, dict) or self._child_id is None:
                return None
            child_data = (data.get("children") or {}).get(str(self._child_id))
            if not isinstance(child_data, dict):
                return None
            if child_data.get(self._data_date_key) != dt_util.now().date().isoformat():
                return None
            value = child_data.get(self._data_time_key)
            match = _HHMM.match(value) if isinstance(value, str) else None
            if match is None:
                return None
            return time(int(match.group(1)), int(match.group(2)))
        except Exception:  # noqa: BLE001 - a helper default must never break anything
            _LOGGER.debug("Could not read check-in/out time", exc_info=True)
            return None

    def _apply_auto(self) -> bool:
        """Auto-fill while untouched; returns True if the value changed."""
        if self._user_set:
            return False
        value = self._auto_time_today()
        if value == self._attr_native_value:
            return False
        self._attr_native_value = value
        return True

    def _state_changed(self) -> None:
        """Write the state once in HA and inform the preview listeners (0.46.2)."""
        if self.hass is not None:
            self.async_write_ha_state()
        self._notify_helper_change()

    @callback
    def _handle_coordinator_update(self) -> None:
        if self._apply_auto():
            self._state_changed()

    async def async_set_value(self, value: time | None) -> None:
        self._user_set = True
        self._attr_native_value = value
        self._state_changed()

    async def async_reset_to_default(self) -> None:
        self._user_set = False
        self._attr_native_value = None
        self._apply_auto()
        self._state_changed()


class LkosKitaAbholungBringzeitTime(_LkosKitaAbholungAutoTime):
    """time.<kind>_abholung_bringzeit (Arrive), prefilled with today's check-in time."""

    entity_description = BRINGZEIT_DESCRIPTION
    _attr_translation_key = "abholung_ankunft"
    _helper_kind = HELPER_ABHOLUNG_ANKUNFT
    _data_time_key = "checkin_time"
    _data_date_key = "checkin_date"


class LkosKitaAbholungAbholzeitTime(_LkosKitaAbholungAutoTime):
    """time.<kind>_abholung_abholzeit (Leave), prefilled with today's check-out time."""

    entity_description = ABHOLZEIT_DESCRIPTION
    _attr_translation_key = "abholung_abholzeit"
    _helper_kind = HELPER_ABHOLUNG_ABHOLZEIT
    _data_time_key = "checkout_time"
    _data_date_key = "checkout_date"
