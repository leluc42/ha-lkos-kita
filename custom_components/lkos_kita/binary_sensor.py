"""Per-child "Kita geöffnet" binary sensor (0.36.0).

State = ``is_on`` while the current HA-local time lies inside today's opening
window (from the coordinator's cached ``opening_hours`` payload, see
``openinghours.compute_open_now``). Missing/unusable data -> ``None``
(unknown). Attributes: ``next_open`` / ``next_close`` as ISO strings. The
state is re-evaluated whenever the coordinator updates; holidays/closure days
are not used (no unambiguous source).
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import CONF_USERNAME, ENTITY_GROUPS
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator
from .entity import resolve_child_device_context
from .openinghours import compute_open_now

OPEN_NOW_DESCRIPTION = BinarySensorEntityDescription(
    key="open_now",
    name="Geöffnet",
    icon="mdi:door-open",
    translation_key="open_now",
)


class LkosKitaOpenNowBinarySensor(CoordinatorEntity[LkosKitaCoordinator], BinarySensorEntity):
    """Is the child's institution open right now?"""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        description: BinarySensorEntityDescription,
        username: str,
        entry_id: str,
        child: dict[str, Any] | None = None,
        legacy_child_name: str | None = None,
        legacy_child_id: int | str | None = None,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._child = child
        ctx = resolve_child_device_context(
            entry_id,
            username,
            child,
            legacy_child_name,
            legacy_child_id=legacy_child_id,
            group=ENTITY_GROUPS.get(description.key),
            hass=getattr(coordinator, "hass", None),
        )
        self._attr_device_info = ctx.device_info
        if child is None:
            self._attr_unique_id = f"{entry_id}_{description.key}"
        else:
            self._attr_unique_id = f"{entry_id}_{child['id']}_{description.key}"

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None

    def _raw(self) -> Any:
        data = self.coordinator.data or {}
        if self._child is None:
            return data.get("opening_hours")
        children = data.get("children") or {}
        return (children.get(str(self._child["id"])) or {}).get("opening_hours")

    def _state(self) -> dict[str, Any] | None:
        try:
            return compute_open_now(self._raw(), dt_util.now())
        except Exception:  # noqa: BLE001 - fail-open: unexpected shape -> unknown
            return None

    @property
    def is_on(self) -> bool | None:
        state = self._state()
        return None if state is None else state["is_open"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        state = self._state()
        if state is None:
            return {}
        return {
            key: (state[key].isoformat() if state[key] else None)
            for key in ("next_open", "next_close")
        }


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """One "Kita geöffnet" entity per active child (own device, like the sensors)."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]
    children = coordinator.children
    entities: list[LkosKitaOpenNowBinarySensor] = []
    if children:
        entities.append(
            LkosKitaOpenNowBinarySensor(
                coordinator,
                OPEN_NOW_DESCRIPTION,
                username,
                entry.entry_id,
                legacy_child_name=children[0].get("name"),
                legacy_child_id=children[0].get("id"),
            )
        )
        entities.extend(
            LkosKitaOpenNowBinarySensor(
                coordinator, OPEN_NOW_DESCRIPTION, username, entry.entry_id, child=child
            )
            for child in children[1:]
        )
    async_add_entities(entities)
