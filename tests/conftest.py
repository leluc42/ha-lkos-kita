"""Load custom_components.lkos_kita modules for testing with minimal HA mocks.
"""
import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = ROOT / "custom_components" / "lkos_kita"

# --- Define lightweight Home Assistant mocks before importing component files ---

ha_pkg = types.ModuleType("homeassistant")
sys.modules.setdefault("homeassistant", ha_pkg)

ha_exceptions = types.ModuleType("homeassistant.exceptions")


class ConfigEntryAuthFailed(Exception):
    pass


ha_exceptions.ConfigEntryAuthFailed = ConfigEntryAuthFailed
sys.modules["homeassistant.exceptions"] = ha_exceptions

ha_config_entries = types.ModuleType("homeassistant.config_entries")


class ConfigFlowResult(dict):
    pass


class ConfigFlow:
    def __init_subclass__(cls, domain=None, **kwargs):
        cls.domain = domain

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        pass

    def async_show_form(self, step_id, data_schema, errors=None):
        return ConfigFlowResult({"type": "form", "step_id": step_id, "errors": errors or {}})

    def async_create_entry(self, title, data):
        return ConfigFlowResult({"type": "create_entry", "title": title, "data": data})


class ConfigEntry:
    def __init__(self, data, entry_id="test_entry"):
        self.data = data
        self.entry_id = entry_id
        self.runtime_data = None


ha_config_entries.ConfigFlow = ConfigFlow
ha_config_entries.ConfigFlowResult = ConfigFlowResult
ha_config_entries.ConfigEntry = ConfigEntry
sys.modules["homeassistant.config_entries"] = ha_config_entries

from typing import Any, Generic, TypeVar

ha_update_coordinator = types.ModuleType("homeassistant.helpers.update_coordinator")

T = TypeVar("T")


class UpdateFailed(Exception):
    pass


class DataUpdateCoordinator(Generic[T]):
    def __init__(self, hass, logger, name, config_entry, update_interval):
        self.hass = hass
        self.logger = logger
        self.name = name
        self.config_entry = config_entry
        self.update_interval = update_interval
        self.data: T | None = None

    async def async_config_entry_first_refresh(self):
        if hasattr(self, "_async_setup"):
            await self._async_setup()
        self.data = await self._async_update_data()
        return self.data


ha_update_coordinator.UpdateFailed = UpdateFailed
ha_update_coordinator.DataUpdateCoordinator = DataUpdateCoordinator
sys.modules["homeassistant.helpers.update_coordinator"] = ha_update_coordinator

ha_core = types.ModuleType("homeassistant.core")


class FakeConfigEntriesManager:
    def async_update_entry(self, entry, data):
        entry.data = data

    async def async_forward_entry_setups(self, entry, platforms):
        pass


class HomeAssistant:
    def __init__(self):
        self.config_entries = FakeConfigEntriesManager()


ha_core.HomeAssistant = HomeAssistant
sys.modules["homeassistant.core"] = ha_core

ha_device_registry_for_init = types.ModuleType("homeassistant.helpers.device_registry")


class DeviceEntry:
    """Minimal stand-in for homeassistant.helpers.device_registry.DeviceEntry."""

    def __init__(self, identifiers):
        self.identifiers = identifiers


ha_device_registry_for_init.DeviceEntry = DeviceEntry
sys.modules["homeassistant.helpers.device_registry"] = ha_device_registry_for_init

ha_aiohttp = types.ModuleType("homeassistant.helpers.aiohttp_client")


def async_get_clientsession(hass):
    return getattr(hass, "client_session", None)


ha_aiohttp.async_get_clientsession = async_get_clientsession
sys.modules["homeassistant.helpers.aiohttp_client"] = ha_aiohttp


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, COMPONENT_DIR / filename)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


_const = _load("custom_components.lkos_kita.const", "const.py")
sys.modules["custom_components.lkos_kita.const"] = _const
sys.modules["lkos_kita_const"] = _const

pkg = types.ModuleType("custom_components")
pkg.__path__ = [str(ROOT / "custom_components")]
sys.modules.setdefault("custom_components", pkg)

sub_pkg = types.ModuleType("custom_components.lkos_kita")
sub_pkg.__path__ = [str(COMPONENT_DIR)]
sys.modules["custom_components.lkos_kita"] = sub_pkg

_api = _load("custom_components.lkos_kita.api", "api.py")
_coordinator = _load("custom_components.lkos_kita.coordinator", "coordinator.py")
_config_flow = _load("custom_components.lkos_kita.config_flow", "config_flow.py")
_init = _load("custom_components.lkos_kita.__init__", "__init__.py")

# --- Minimal mocks for sensor.py's additional HA imports ---

ha_sensor = types.ModuleType("homeassistant.components.sensor")


class SensorEntityDescription:
    def __init__(self, key, name=None, icon=None, native_unit_of_measurement=None):
        self.key = key
        self.name = name
        self.icon = icon
        self.native_unit_of_measurement = native_unit_of_measurement


class SensorEntity:
    pass


ha_sensor.SensorEntity = SensorEntity
ha_sensor.SensorEntityDescription = SensorEntityDescription
sys.modules["homeassistant.components.sensor"] = ha_sensor

ha_device_registry = ha_device_registry_for_init


class DeviceInfo(dict):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)


ha_device_registry.DeviceInfo = DeviceInfo
sys.modules["homeassistant.helpers.device_registry"] = ha_device_registry

ha_entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")


class AddConfigEntryEntitiesCallback:
    pass


ha_entity_platform.AddConfigEntryEntitiesCallback = AddConfigEntryEntitiesCallback
sys.modules["homeassistant.helpers.entity_platform"] = ha_entity_platform


class CoordinatorEntity(Generic[T]):
    def __init__(self, coordinator):
        self.coordinator = coordinator

    @property
    def available(self):
        return True


ha_update_coordinator.CoordinatorEntity = CoordinatorEntity

_sensor = _load("custom_components.lkos_kita.sensor", "sensor.py")

# --- Minimal mocks for calendar.py's additional HA imports ---

ha_calendar = types.ModuleType("homeassistant.components.calendar")


class CalendarEvent:
    """Minimal stand-in for homeassistant.components.calendar.CalendarEvent.

    Mirrors the real dataclass's "end must be after start" validation
    (see contributors.home-assistant.io calendar-best-practices) so tests
    exercise the same contract calendar.py relies on.
    """

    def __init__(self, start, end, summary, description=None, uid=None, location=None):
        if end <= start:
            raise ValueError("CalendarEvent end must be after start")
        self.start = start
        self.end = end
        self.summary = summary
        self.description = description
        self.uid = uid
        self.location = location


class CalendarEntity:
    pass


ha_calendar.CalendarEvent = CalendarEvent
ha_calendar.CalendarEntity = CalendarEntity
sys.modules["homeassistant.components.calendar"] = ha_calendar

_calendar = _load("custom_components.lkos_kita.calendar", "calendar.py")