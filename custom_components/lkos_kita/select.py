"""Select platform: Krankmeldung Typ + Grund dropdowns, one pair per child.

Lives on the exact same HA device as that child's sensors/calendar (see
entity.py). Both selects are plain, restart-surviving input helpers - they
do not call the API themselves; the Krankmeldung-Dry-Run-senden button
(button.py) reads their current value when pressed.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_USERNAME,
    KRANKMELDUNG_CAUSE_OPTIONS,
    KRANKMELDUNG_DEFAULT_TYPE,
    KRANKMELDUNG_TYPE_OPTIONS,
)
from .coordinator import LkosKitaConfigEntry
from .entity import HELPER_GRUND, HELPER_TYP, register_krankmeldung_helper, resolve_child_device_context

_LOGGER = logging.getLogger(__name__)

TYP_DESCRIPTION = SelectEntityDescription(
    key="krankmeldung_typ",
    name="Abwesenheitstyp",
    icon="mdi:calendar-alert",
)
GRUND_DESCRIPTION = SelectEntityDescription(
    key="krankmeldung_grund",
    name="Krankheit",
    icon="mdi:clipboard-pulse-outline",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the Typ/Grund selects for every active child's device."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[SelectEntity] = []
    if children:
        legacy_child_name = children[0].get("name")
        entities.append(
            LkosKitaKrankmeldungTypSelect(hass, entry.entry_id, username, legacy_child_name=legacy_child_name)
        )
        entities.append(
            LkosKitaKrankmeldungGrundSelect(hass, entry.entry_id, username, legacy_child_name=legacy_child_name)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungTypSelect(hass, entry.entry_id, username, child=child))
            entities.append(LkosKitaKrankmeldungGrundSelect(hass, entry.entry_id, username, child=child))

    async_add_entities(entities)


class _LkosKitaKrankmeldungSelectBase(RestoreEntity, SelectEntity):
    """Shared plumbing: per-child device_info, helper-registry self-registration, restore."""

    _attr_has_entity_name = True

    _helper_kind: str  # set by subclasses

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
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    async def async_added_to_hass(self) -> None:
        """Restore the last selected option across a HA restart, if valid."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self.options:
            self._attr_current_option = last_state.state

    async def async_select_option(self, option: str) -> None:
        self._attr_current_option = option
        self.async_write_ha_state()

    _default_option: str | None = None

    async def async_reset_to_default(self) -> None:
        """Back to the initial value (after a report)."""
        self._attr_current_option = self._default_option
        self.async_write_ha_state()


class LkosKitaKrankmeldungTypSelect(_LkosKitaKrankmeldungSelectBase):
    """select.<kind>_krankmeldung_typ - Illness/DayOff, default DayOff.

    See const.py KRANKMELDUNG_DEFAULT_TYPE for why this entity-only
    default differs from services.py's own service-call default.
    """

    entity_description = TYP_DESCRIPTION
    _attr_translation_key = "krankmeldung_typ"
    _attr_options = list(KRANKMELDUNG_TYPE_OPTIONS)
    _helper_kind = HELPER_TYP
    _default_option = KRANKMELDUNG_DEFAULT_TYPE
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._attr_current_option = KRANKMELDUNG_DEFAULT_TYPE


class LkosKitaKrankmeldungGrundSelect(_LkosKitaKrankmeldungSelectBase):
    """select.<kind>_krankmeldung_grund - the 17 app-dropdown Cause values.

    Fixed options only (no free text), exactly mirroring the official
    app's dropdown (see const.py KRANKMELDUNG_CAUSE_OPTIONS docstring).
    Defaults to no selection (``current_option is None``) rather than
    pre-picking one of the 17 causes - a cause should be a deliberate
    choice, never an accidental leftover default. services.py enforces
    that one IS chosen whenever Typ=Illness (see its Illness-without-
    Grund ServiceValidationError).
    """

    entity_description = GRUND_DESCRIPTION
    _attr_options = list(KRANKMELDUNG_CAUSE_OPTIONS)
    _helper_kind = HELPER_GRUND

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._attr_current_option = None
