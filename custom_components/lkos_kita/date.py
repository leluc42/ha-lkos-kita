"""Date platform: Krankmeldung von/bis, one pair per child.

Same per-child device as select.py/text.py/button.py (see entity.py).
Defaults to today's date, like opening the official app's date picker
fresh would.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from homeassistant.components.date import DateEntity, DateEntityDescription
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from .const import CONF_USERNAME, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry
from .entity import (
    HELPER_ABHOLUNG_DATUM,
    HELPER_BIS,
    HELPER_CHECKIN_MESSAGE_DATUM,
    HELPER_VON,
    HelperChangeNotifier,
    get_krankmeldung_helpers,
    register_krankmeldung_helper,
    resolve_child_device_context,
)

_LOGGER = logging.getLogger(__name__)

VON_DESCRIPTION = DateEntityDescription(key="krankmeldung_von", name="Zeitraum Beginn")
BIS_DESCRIPTION = DateEntityDescription(key="krankmeldung_bis", name="Zeitraum Ende")
ABHOLUNG_DATUM_DESCRIPTION = DateEntityDescription(
    key="abholung_datum", name="Datum", icon="mdi:calendar-account"
)
CHECKIN_MESSAGE_DATUM_DESCRIPTION = DateEntityDescription(
    key="checkin_message_datum", name="Datum", icon="mdi:calendar-edit"
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the von/bis dates for every active child's device."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[DateEntity] = []
    if children:
        legacy_child_name = children[0].get("name")
        legacy_child_id = children[0].get("id")
        entities.append(
            LkosKitaKrankmeldungVonDate(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        entities.append(
            LkosKitaKrankmeldungBisDate(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungVonDate(hass, entry.entry_id, username, child=child))
            entities.append(LkosKitaKrankmeldungBisDate(hass, entry.entry_id, username, child=child))
        entities.append(
            LkosKitaAbholungDatumDate(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        for child in children[1:]:
            entities.append(LkosKitaAbholungDatumDate(hass, entry.entry_id, username, child=child))

        entities.append(
            LkosKitaCheckinMessageDatumDate(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        for child in children[1:]:
            entities.append(LkosKitaCheckinMessageDatumDate(hass, entry.entry_id, username, child=child))

    async_add_entities(entities)


class _LkosKitaKrankmeldungDateBase(RestoreEntity, DateEntity):
    """Shared plumbing: per-child device_info, helper-registry self-registration, restore."""

    _attr_has_entity_name = True
    _attr_icon = "mdi:calendar-start"

    _helper_kind: str
    # Days added to today() for this field's default - 0 for von (today),
    # 1 for bis (today+1, so untouched defaults form a sane one-day range
    # instead of an identical von==bis span real absences rarely are).
    _default_offset_days: int = 0
    _restore_last_value: bool = True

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
        self._attr_native_value = self._default_value()
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    async def async_added_to_hass(self) -> None:
        """Restore the last picked date across a HA restart - bis only.

        ``von`` is always "today" (user request), so it is never restored:
        a stale restored value from a previous day was the reason it did
        not show the current day. ``bis`` is restored only if it is not in
        the past relative to its default. Untouched values roll over to the
        new day at midnight.
        """
        await super().async_added_to_hass()
        if self._restore_last_value:
            last_state = await self.async_get_last_state()
            if last_state is not None and last_state.state not in (None, "unknown", "unavailable"):
                try:
                    restored = date.fromisoformat(last_state.state)
                except ValueError:
                    _LOGGER.debug("Could not restore date value %r", last_state.state)
                else:
                    if restored >= self._default_value():
                        self._attr_native_value = restored

        @callback
        def _midnight(_now: Any) -> None:
            # Always reset, even a manually picked date (user request).
            self._attr_native_value = self._default_value()
            self._state_changed()

        self.async_on_remove(async_track_time_change(self.hass, _midnight, hour=0, minute=0, second=5))

    def _default_value(self) -> date:
        # dt_util.now() = HA's configured timezone, not the container's: the
        # midnight rollover fires at 00:00:05 HA time, when a plain
        # date.today() could still return yesterday if the process TZ differs.
        return dt_util.now().date() + timedelta(days=self._default_offset_days)

    async def async_reset_to_default(self) -> None:
        """Back to today / today+1 (after a report and at midnight)."""
        self._attr_native_value = self._default_value()
        self._state_changed()

    def _state_changed(self) -> None:
        """Write the state (HelperChangeNotifier hooks in here, 0.46.2)."""
        self.async_write_ha_state()

    async def async_set_value(self, value: date) -> None:
        self._attr_native_value = value
        self._state_changed()


class LkosKitaKrankmeldungVonDate(_LkosKitaKrankmeldungDateBase):
    """date.<kind>_krankmeldung_von. Always today; never restored."""

    entity_description = VON_DESCRIPTION
    _helper_kind = HELPER_VON
    _restore_last_value = False

    async def async_set_value(self, value: date) -> None:
        """Set Von; Bis of the same child follows if it would be earlier (0.46.3)."""
        await super().async_set_value(value)
        ctx = getattr(self, "_lkos_helper_ctx", None)
        if ctx is None:
            return
        bis = get_krankmeldung_helpers(*ctx).get(HELPER_BIS)
        current = getattr(bis, "native_value", None)
        if bis is not None and isinstance(current, date) and current < value:
            await bis.async_set_value(value)


class LkosKitaKrankmeldungBisDate(_LkosKitaKrankmeldungDateBase):
    """date.<kind>_krankmeldung_bis. Always today+1 (a one-day absence); never restored."""

    entity_description = BIS_DESCRIPTION
    _helper_kind = HELPER_BIS
    _default_offset_days = 1
    _restore_last_value = False


class LkosKitaAbholungDatumDate(HelperChangeNotifier, _LkosKitaKrankmeldungDateBase):
    """date.<kind>_abholung_datum. Always today by default; never restored.

    Reuses the Krankmeldung date plumbing (dt_util.now() default, midnight
    reset at 00:00:05, helper registry) with its own description/kind.
    """

    entity_description = ABHOLUNG_DATUM_DESCRIPTION
    _attr_translation_key = "abholung_datum"
    _attr_icon = "mdi:calendar-account"
    _helper_kind = HELPER_ABHOLUNG_DATUM
    _restore_last_value = False


class LkosKitaCheckinMessageDatumDate(_LkosKitaKrankmeldungDateBase):
    """date.<kind>_checkin_message_datum. Always today by default; never restored.

    Same behavior as "Abholung Datum" (dt_util.now() default, reset after a
    dry run and at 00:00:05).
    """

    entity_description = CHECKIN_MESSAGE_DATUM_DESCRIPTION
    _attr_translation_key = "checkin_message_datum"
    _attr_icon = "mdi:calendar-edit"
    _helper_kind = HELPER_CHECKIN_MESSAGE_DATUM
    _restore_last_value = False
