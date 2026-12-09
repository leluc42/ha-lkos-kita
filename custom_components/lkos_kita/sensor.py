"""Sensor platform for the LK Osnabrück Kita integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorEntityDescription
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_USERNAME, DOMAIN
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator

_LOGGER = logging.getLogger(__name__)

SENSOR_DESCRIPTIONS: tuple[SensorEntityDescription, ...] = (
    SensorEntityDescription(
        key="mealplan_today",
        name="Essensplan heute",
        icon="mdi:food-fork-drink",
    ),
    SensorEntityDescription(
        key="diary_today",
        name="Tagesbericht heute",
        icon="mdi:notebook-outline",
    ),
    SensorEntityDescription(
        key="daily_messages",
        name="Tagesmitteilungen",
        icon="mdi:message-text-outline",
    ),
    SensorEntityDescription(
        key="unread_mail",
        name="Ungelesene Nachrichten",
        icon="mdi:email-outline",
        native_unit_of_measurement="",
    ),
    SensorEntityDescription(
        key="attendance_status",
        name="Anwesenheitsstatus",
        icon="mdi:account-check",
    ),
)

# States of Child.State (from /users/me) that count as "present" for icon
# purposes. "CheckedIn" is the only value live-observed so far; others are
# presumed from the enum shape (see docs/recon) but not yet confirmed.
_PRESENT_STATES = {"CheckedIn", "checkedin"}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LkosKitaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up LKOS Kita sensors from a config entry."""
    coordinator = entry.runtime_data
    username = entry.data[CONF_USERNAME]

    async_add_entities(
        LkosKitaSensor(coordinator, description, username, entry.entry_id)
        for description in SENSOR_DESCRIPTIONS
    )


class LkosKitaSensor(CoordinatorEntity[LkosKitaCoordinator], SensorEntity):
    """A single LKOS Kita sensor backed by the shared coordinator data."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: LkosKitaCoordinator,
        description: SensorEntityDescription,
        username: str,
        entry_id: str,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)},
            name=f"LKOS Kita ({username})",
            manufacturer="Assemble/Nemborn (inoffiziell)",
            model="LK Osnabrück Kita",
        )

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.data is not None

    @property
    def icon(self) -> str | None:
        if self.entity_description.key == "attendance_status":
            data = self.coordinator.data or {}
            state = data.get("attendance_state")
            if isinstance(state, str) and state in _PRESENT_STATES:
                return "mdi:account-check"
            return "mdi:account-off"
        return self.entity_description.icon

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        key = self.entity_description.key

        if key == "mealplan_today":
            return _summarize(data.get("mealplan"))
        if key == "diary_today":
            return _summarize(data.get("diary"))
        if key == "daily_messages":
            messages = data.get("daily_messages")
            if isinstance(messages, list):
                return len(messages)
            return None
        if key == "unread_mail":
            unread = data.get("unread_mail")
            if isinstance(unread, dict):
                return unread.get("Count") or unread.get("count")
            if isinstance(unread, int):
                return unread
            return None
        if key == "attendance_status":
            return data.get("attendance_state")
        return None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        key = self.entity_description.key
        if key == "attendance_status":
            detail = data.get("attendance_detail")
            if isinstance(detail, dict):
                return {"raw": detail}
            return {}
        raw = data.get(
            {
                "mealplan_today": "mealplan",
                "diary_today": "diary",
                "daily_messages": "daily_messages",
                "unread_mail": "unread_mail",
            }.get(key, "")
        )
        if isinstance(raw, dict):
            return {"raw": raw}
        return {}


def _summarize(payload: Any) -> str | None:
    """Best-effort short text summary of a mealplan/diary payload.

    Response shapes are NOT verified against a live backend (see api.py
    module docstring) - this stays defensive and never raises.
    """
    if payload is None:
        return None
    if isinstance(payload, str):
        return payload[:255] or None
    if isinstance(payload, dict):
        for field in ("Text", "Description", "Message", "text", "description"):
            if field in payload and payload[field]:
                return str(payload[field])[:255]
        return "verfügbar" if payload else None
    if isinstance(payload, list):
        return f"{len(payload)} Einträge" if payload else None
    return None
