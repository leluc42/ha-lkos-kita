"""Button platform: Krankmeldung Dry-Run senden, one per child.

Reads the CURRENT values of that child's five Krankmeldung helper
entities (select.py Typ/Grund, date.py von/bis, text.py Kommentar - see
entity.py's helper registry) and runs the exact same dry-run logic as the
``lkos_kita.krankmeldung_dry_run`` service (see services.py's
``async_krankmeldung_dry_run_for_identifier``). The result still only
ever lands in a persistent_notification - nothing is sent to the real
API, same DRY-RUN-only guarantee as the service.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from .const import CONF_USERNAME, DOMAIN, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry
from .entity import (
    ABHOLUNG_HELPER_KINDS,
    CHECKIN_MESSAGE_HELPER_KINDS,
    HELPER_CHECKIN_MESSAGE_DATUM,
    HELPER_CHECKIN_MESSAGE_TEXT,
    HELPER_ABHOLUNG_ABHOLZEIT,
    HELPER_ABHOLUNG_ANKUNFT,
    HELPER_ABHOLUNG_DATUM,
    HELPER_ABHOLUNG_FREITEXT,
    HELPER_ABHOLUNG_KOMMENTAR,
    HELPER_ABHOLUNG_PERSON,
    HELPER_BIS,
    HELPER_GRUND,
    HELPER_KOMMENTAR,
    HELPER_TYP,
    HELPER_VON,
    get_krankmeldung_helpers,
    resolve_child_device_context,
)
from .const import ABHOLUNG_NO_PERSON, ABHOLUNG_OTHER_PERSON
from .common import format_hhmm
from .services import (
    async_abholung_dry_run_for_identifier,
    async_checkin_message_dry_run_for_identifier,
    async_krankmeldung_dry_run_for_identifier,
)

_LOGGER = logging.getLogger(__name__)

SEND_DESCRIPTION = ButtonEntityDescription(
    key="krankmeldung_dry_run_senden",
    name="Melden",
    icon="mdi:send-clock-outline",
)
ABHOLUNG_BUTTON_DESCRIPTION = ButtonEntityDescription(
    key="abholung_dry_run_senden",
    name="Melden",
    icon="mdi:account-arrow-left",
)
CHECKIN_MESSAGE_BUTTON_DESCRIPTION = ButtonEntityDescription(
    key="checkin_message_dry_run_senden",
    name="Melden",
    icon="mdi:message-arrow-right-outline",
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the Dry-Run-senden button for every active child's device."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children

    entities: list[ButtonEntity] = []
    if children:
        legacy_child_name = children[0].get("name")
        legacy_child_id = children[0].get("id")
        entities.append(
            LkosKitaKrankmeldungDryRunButton(entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id, hass=hass)
        )
        for child in children[1:]:
            entities.append(LkosKitaKrankmeldungDryRunButton(entry.entry_id, username, child=child, hass=hass))
        entities.append(
            LkosKitaAbholungDryRunButton(entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id, hass=hass)
        )
        for child in children[1:]:
            entities.append(LkosKitaAbholungDryRunButton(entry.entry_id, username, child=child, hass=hass))

        entities.append(
            LkosKitaCheckinMessageButton(entry.entry_id, username, legacy_child_name=legacy_child_name, legacy_child_id=legacy_child_id, hass=hass)
        )
        for child in children[1:]:
            entities.append(LkosKitaCheckinMessageButton(entry.entry_id, username, child=child, hass=hass))

    async_add_entities(entities)


class LkosKitaKrankmeldungDryRunButton(ButtonEntity, RestoreEntity):
    """button.<kind>_krankmeldung_dry_run_senden.

    Mixes in RestoreEntity too (per project convention for every new
    Krankmeldung entity) to restore the last-pressed timestamp across a
    restart, even though - unlike the other four helpers - it has no
    user-entered value of its own to lose.
    """

    _attr_has_entity_name = True
    entity_description = SEND_DESCRIPTION

    def __init__(
        self,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
        hass: HomeAssistant | None = None,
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

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last_state = await self.async_get_last_state()
        if last_state is not None and last_state.state not in (None, "unknown", "unavailable"):
            self._attr_native_value = last_state.state

    async def async_press(self) -> None:
        """Read the five sibling helper entities' current values and run the dry run."""
        helpers = get_krankmeldung_helpers(self.hass, self._entry_id, self._device_identifier)
        missing = [
            kind
            for kind in (HELPER_TYP, HELPER_GRUND, HELPER_VON, HELPER_BIS, HELPER_KOMMENTAR)
            if kind not in helpers
        ]
        if missing:
            raise ServiceValidationError(
                "Krankmeldung-Helfer-Entities fehlen (noch nicht geladen?): "
                f"{', '.join(missing)}"
            )

        typ_entity = helpers[HELPER_TYP]
        grund_entity = helpers[HELPER_GRUND]
        von_entity = helpers[HELPER_VON]
        bis_entity = helpers[HELPER_BIS]
        kommentar_entity = helpers[HELPER_KOMMENTAR]

        await async_krankmeldung_dry_run_for_identifier(
            self.hass,
            self._entry_id,
            self._device_identifier,
            absence_type=typ_entity.current_option,
            first_day=von_entity.native_value,
            last_day=bis_entity.native_value,
            comment=kommentar_entity.native_value or None,
            cause=grund_entity.current_option,
        )

        # Report went through (validation errors raise above and keep the
        # values for correction): put all five helpers back to their defaults.
        for entity in (typ_entity, grund_entity, von_entity, bis_entity, kommentar_entity):
            await entity.async_reset_to_default()


class LkosKitaAbholungDryRunButton(ButtonEntity):
    """button.<kind>_abholung_dry_run_senden ("Abholung melden") - DRY RUN only.

    Reads the six sibling Abholung helpers' current values and runs the
    same shared logic as the ``lkos_kita.abholung_dry_run`` service.
    Success resets all six helpers; a ServiceValidationError keeps them.
    """

    _attr_has_entity_name = True
    entity_description = ABHOLUNG_BUTTON_DESCRIPTION
    _attr_translation_key = "abholung_dry_run_senden"

    def __init__(
        self,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
        hass: HomeAssistant | None = None,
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

    async def async_press(self) -> None:
        helpers = get_krankmeldung_helpers(self.hass, self._entry_id, self._device_identifier)
        missing = [kind for kind in ABHOLUNG_HELPER_KINDS if kind not in helpers]
        if missing:
            raise ServiceValidationError(
                "Abholung-Helfer-Entities fehlen (noch nicht geladen?): "
                f"{', '.join(missing)}"
            )

        person = helpers[HELPER_ABHOLUNG_PERSON].current_option
        await async_abholung_dry_run_for_identifier(
            self.hass,
            self._entry_id,
            self._device_identifier,
            day=helpers[HELPER_ABHOLUNG_DATUM].native_value,
            person=None if person == ABHOLUNG_NO_PERSON else person,
            # 0.47.1: Freitext nur bei "Andere Person" (sonst nicht verfuegbar).
            alternate=(helpers[HELPER_ABHOLUNG_FREITEXT].native_value or None)
            if person == ABHOLUNG_OTHER_PERSON
            else None,
            comment=helpers[HELPER_ABHOLUNG_KOMMENTAR].native_value or None,
            arrive=format_hhmm(helpers[HELPER_ABHOLUNG_ANKUNFT].native_value),
            leave=format_hhmm(helpers[HELPER_ABHOLUNG_ABHOLZEIT].native_value),
        )

        for kind in ABHOLUNG_HELPER_KINDS:
            await helpers[kind].async_reset_to_default()


class LkosKitaCheckinMessageButton(ButtonEntity):
    """button.<kind>_checkin_message_dry_run_senden ("Check-in Nachricht melden").

    DRY RUN only: reads the text and date helpers and runs the shared logic
    of ``lkos_kita.send_checkin_message``; nothing is sent. Success resets
    both helpers, a ServiceValidationError keeps them.
    """

    _attr_has_entity_name = True
    entity_description = CHECKIN_MESSAGE_BUTTON_DESCRIPTION
    _attr_translation_key = "checkin_message_dry_run_senden"

    def __init__(
        self,
        entry_id: str,
        username: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
        hass: HomeAssistant | None = None,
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

    async def async_press(self) -> None:
        helpers = get_krankmeldung_helpers(self.hass, self._entry_id, self._device_identifier)
        missing = [kind for kind in CHECKIN_MESSAGE_HELPER_KINDS if kind not in helpers]
        if missing:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="checkin_message_helpers_missing",
                translation_placeholders={"missing": ", ".join(missing)},
            )
        await async_checkin_message_dry_run_for_identifier(
            self.hass,
            self._entry_id,
            self._device_identifier,
            message=helpers[HELPER_CHECKIN_MESSAGE_TEXT].native_value,
            day=helpers[HELPER_CHECKIN_MESSAGE_DATUM].native_value,
        )
        for kind in CHECKIN_MESSAGE_HELPER_KINDS:
            await helpers[kind].async_reset_to_default()
