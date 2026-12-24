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
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    ABHOLUNG_NO_PERSON,
    ABHOLUNG_OTHER_PERSON,
    CONF_USERNAME,
    ENTITY_GROUPS,
    KRANKMELDUNG_CAUSE_OPTIONS,
    KRANKMELDUNG_DEFAULT_TYPE,
    KRANKMELDUNG_TYPE_OPTIONS,
)
from .coordinator import LkosKitaConfigEntry
from .entity import (
    HELPER_ABHOLUNG_PERSON,
    HELPER_GRUND,
    HELPER_TYP,
    HelperChangeNotifier,
    add_helper_listener,
    get_krankmeldung_helpers,
    register_krankmeldung_helper,
    resolve_child_device_context,
)
from .pickups import pickup_person_ids

_LOGGER = logging.getLogger(__name__)

TYP_DESCRIPTION = SelectEntityDescription(
    key="krankmeldung_typ",
    name="Typ",
    icon="mdi:calendar-alert",
)
GRUND_DESCRIPTION = SelectEntityDescription(
    key="krankmeldung_grund",
    name="Grund",
    icon="mdi:clipboard-pulse-outline",
)
ABHOLUNG_PERSON_DESCRIPTION = SelectEntityDescription(
    key="abholung_person",
    name="Person",
    icon="mdi:account-arrow-left-outline",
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
        legacy_child_id = children[0].get("id")
        entities.append(
            LkosKitaKrankmeldungTypSelect(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        entities.append(
            LkosKitaKrankmeldungGrundSelect(hass, entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungTypSelect(hass, entry.entry_id, username, child=child))
            entities.append(LkosKitaKrankmeldungGrundSelect(hass, entry.entry_id, username, child=child))
        entities.append(
            LkosKitaAbholungPersonSelect(
                hass, entry.entry_id, username, coordinator=coordinator, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id
            )
        )
        for child in children[1:]:
            entities.append(
                LkosKitaAbholungPersonSelect(hass, entry.entry_id, username, coordinator=coordinator, child=child)
            )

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
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        register_krankmeldung_helper(hass, entry_id, device_identifier, self._helper_kind, self)

    async def async_added_to_hass(self) -> None:
        """Restore the last selected option across a HA restart, if valid."""
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state in self.options:
            self._attr_current_option = last_state.state
            self._after_restore()

    def _after_restore(self) -> None:
        """Hook after a restored value (Typ informs Grund, 0.46.3)."""

    def _state_changed(self) -> None:
        """Write the state (HelperChangeNotifier hooks in here)."""
        self.async_write_ha_state()

    async def async_select_option(self, option: str) -> None:
        self._attr_current_option = option
        self._state_changed()

    _default_option: str | None = None

    async def async_reset_to_default(self) -> None:
        """Back to the initial value (after a report)."""
        self._attr_current_option = self._default_option
        self._state_changed()


class LkosKitaKrankmeldungTypSelect(HelperChangeNotifier, _LkosKitaKrankmeldungSelectBase):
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

    def _after_restore(self) -> None:
        # Grund-Verfuegbarkeit haengt am Typ: nach dem Restore neu schreiben lassen.
        self._notify_helper_change()


class LkosKitaKrankmeldungGrundSelect(_LkosKitaKrankmeldungSelectBase):
    """select.<kind>_krankmeldung_grund - the 16 app-dropdown Cause values.

    Fixed options only (no free text), exactly mirroring the official
    app's dropdown (see const.py KRANKMELDUNG_CAUSE_OPTIONS docstring).
    Defaults to no selection (``current_option is None``) rather than
    pre-picking one of the 16 causes - a cause should be a deliberate
    choice, never an accidental leftover default. services.py enforces
    that one IS chosen whenever Typ=Illness (see its Illness-without-
    Grund ServiceValidationError).
    """

    entity_description = GRUND_DESCRIPTION
    # 0.46.3: Zustands-Uebersetzung (de = Wert, en englisch); Optionen bleiben deutsch.
    _attr_translation_key = "krankmeldung_grund"
    _attr_options = list(KRANKMELDUNG_CAUSE_OPTIONS)
    _helper_kind = HELPER_GRUND

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._attr_current_option = None
        self._registry_hass = args[0] if args else kwargs.get("hass")

    @property
    def available(self) -> bool:
        """Nicht verfuegbar bei Typ Frei (DayOff): der Grund wird dann ignoriert (0.46.3)."""
        typ = get_krankmeldung_helpers(self._registry_hass, self._entry_id, self._device_identifier).get(HELPER_TYP)
        return getattr(typ, "current_option", None) != "DayOff"

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            add_helper_listener(
                self._registry_hass, self._entry_id, self._device_identifier, self.async_write_ha_state
            )
        )


class LkosKitaAbholungPersonSelect(HelperChangeNotifier, SelectEntity):
    """select.<kind>_abholung_person - names from the cached GetPickupPersons list.

    Options = "keine Auswahl" + the names of the coordinator's last good
    pickup-person list (account-wide, same for all children) + "other"
    ("Andere Person", 0.47.1); they follow the list when it changes.
    Fail-open: no/empty list -> "keine Auswahl" and "other" (the free-text
    helper is only available with "other"). The ProxyId behind a name
    is resolved internally by services.py and never shown here; no extra
    attributes. Default "keine Auswahl", never restored.
    """

    _attr_has_entity_name = True
    entity_description = ABHOLUNG_PERSON_DESCRIPTION
    _attr_translation_key = "abholung_person"

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        username: str,
        coordinator: Any,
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
        self._coordinator = coordinator
        self._entry_id = entry_id
        self._device_identifier = device_identifier
        self._attr_current_option = ABHOLUNG_NO_PERSON
        register_krankmeldung_helper(hass, entry_id, device_identifier, HELPER_ABHOLUNG_PERSON, self)

    def _state_changed(self) -> None:
        """Write the state and inform the preview listeners (0.46.2)."""
        self.async_write_ha_state()
        self._notify_helper_change()

    @property
    def options(self) -> list[str]:
        getter = getattr(self._coordinator, "cached_pickup_persons", None)
        names = [
            n
            for n in pickup_person_ids(getter() if getter else None)
            if n not in (ABHOLUNG_NO_PERSON, ABHOLUNG_OTHER_PERSON)
        ]
        return [ABHOLUNG_NO_PERSON, *names, ABHOLUNG_OTHER_PERSON]

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        add_listener = getattr(self._coordinator, "async_add_listener", None)
        if add_listener is not None:
            self.async_on_remove(add_listener(self._handle_coordinator_update))

    def _handle_coordinator_update(self) -> None:
        """Drop a selection that is no longer in the refreshed list."""
        if self._attr_current_option not in self.options:
            self._attr_current_option = ABHOLUNG_NO_PERSON
        self._state_changed()

    async def async_select_option(self, option: str) -> None:
        if option not in self.options:
            raise ServiceValidationError(
                f"'{option}' steht nicht in der aktuellen Abholpersonen-Liste."
            )
        self._attr_current_option = option
        self._state_changed()

    async def async_reset_to_default(self) -> None:
        self._attr_current_option = ABHOLUNG_NO_PERSON
        self._state_changed()
