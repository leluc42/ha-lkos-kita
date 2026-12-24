"""Load custom_components.lkos_kita modules for testing with minimal HA mocks.
"""
import dataclasses
import enum
import importlib.util
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPONENT_DIR = ROOT / "custom_components" / "lkos_kita"

# --- Define lightweight Home Assistant mocks before importing component files ---

ha_pkg = types.ModuleType("homeassistant")
sys.modules.setdefault("homeassistant", ha_pkg)

ha_exceptions = types.ModuleType("homeassistant.exceptions")


class ConfigEntryAuthFailed(Exception):
    pass


class HomeAssistantError(Exception):
    def __init__(self, *args, translation_domain=None, translation_key=None, translation_placeholders=None):
        super().__init__(*args)
        self.translation_domain = translation_domain
        self.translation_key = translation_key
        self.translation_placeholders = translation_placeholders


class ServiceValidationError(HomeAssistantError):
    pass


ha_exceptions.ConfigEntryAuthFailed = ConfigEntryAuthFailed
ha_exceptions.HomeAssistantError = HomeAssistantError
ha_exceptions.ServiceValidationError = ServiceValidationError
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
        return ConfigFlowResult(
            {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }
        )

    def async_create_entry(self, title, data):
        return ConfigFlowResult({"type": "create_entry", "title": title, "data": data})


class ConfigEntry:
    def __init__(self, data, entry_id="test_entry", options=None):
        self.data = data
        self.entry_id = entry_id
        self.runtime_data = None
        self.options = options or {}
        self._on_unload: list = []
        self._update_listeners: list = []

    def async_on_unload(self, func):
        self._on_unload.append(func)
        return func

    def add_update_listener(self, listener):
        self._update_listeners.append(listener)

        def _unsub():
            if listener in self._update_listeners:
                self._update_listeners.remove(listener)

        return _unsub


class OptionsFlow:
    """Minimal stand-in for homeassistant.config_entries.OptionsFlow.

    Real HA injects ``config_entry`` onto the instance before calling any
    step (see config_entries.py's OptionsFlowManager); tests do the same
    (``handler.config_entry = entry``) before calling async_step_init.
    """

    config_entry: "ConfigEntry"

    def async_show_form(self, step_id, data_schema, errors=None):
        return ConfigFlowResult(
            {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }
        )

    def async_create_entry(self, title="", data=None):
        return ConfigFlowResult({"type": "create_entry", "title": title, "data": data})


ha_config_entries.ConfigFlow = ConfigFlow
ha_config_entries.ConfigFlowResult = ConfigFlowResult
ha_config_entries.ConfigEntry = ConfigEntry
ha_config_entries.OptionsFlow = OptionsFlow
sys.modules["homeassistant.config_entries"] = ha_config_entries


# --- Minimal mocks for services.py's HA imports (services.yaml-backed) ---

ha_components_pn = types.ModuleType("homeassistant.components.persistent_notification")


def _pn_async_create(hass, message, title=None, notification_id=None):
    """Record the notification on hass instead of showing real UI.

    Tests assert against ``hass.notifications`` to verify the dry-run
    output landed here (and nowhere else - e.g. never via a real HTTP
    call).
    """
    notifications = getattr(hass, "notifications", None)
    if notifications is None:
        notifications = []
        hass.notifications = notifications
    notifications.append(
        {"message": message, "title": title, "notification_id": notification_id}
    )


ha_components_pn.async_create = _pn_async_create
sys.modules["homeassistant.components.persistent_notification"] = ha_components_pn


class FakeServiceRegistry:
    """Minimal stand-in for ``homeassistant.core.ServiceRegistry``."""

    def __init__(self, hass):
        self._hass = hass
        self._services: dict[tuple[str, str], tuple] = {}

    def has_service(self, domain, service):
        return (domain, service) in self._services

    def async_register(self, domain, service, handler, schema=None):
        self._services[(domain, service)] = (handler, schema)

    async def async_call(self, domain, service, service_data=None, blocking=True):
        handler, schema = self._services[(domain, service)]
        data = dict(service_data or {})
        if schema is not None:
            data = schema(data)
        call = ServiceCall(self._hass, domain, service, data)
        return await handler(call)


class ServiceCall:
    """Minimal stand-in for ``homeassistant.core.ServiceCall``."""

    def __init__(self, hass, domain, service, data=None):
        self.hass = hass
        self.domain = domain
        self.service = service
        self.data = data or {}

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
    def __init__(self):
        self._entries: dict[str, Any] = {}

    def async_update_entry(self, entry, data):
        entry.data = data

    async def async_forward_entry_setups(self, entry, platforms):
        pass

    def async_get_entry(self, entry_id):
        """Minimal stand-in for ``hass.config_entries.async_get_entry``.

        Tests populate ``hass.config_entries._entries[entry_id] = entry``
        directly (same style as the existing ``FakeEntry``/``FakeCoordinator``
        test doubles elsewhere in this suite).
        """
        return self._entries.get(entry_id)

    async def async_reload(self, entry_id):
        """Minimal stand-in for ``hass.config_entries.async_reload``.

        Real HA unloads then re-runs ``async_setup_entry`` for the entry.
        Tests assert against this call happening (e.g. via a stub/mock
        assigned over this method) rather than a full reload cycle, since
        the fake harness here has no platform-forwarding to tear down.
        """
        return None


class HomeAssistant:
    def __init__(self):
        self.config_entries = FakeConfigEntriesManager()
        self.services = FakeServiceRegistry(self)
        self.data: dict[str, Any] = {}


ha_core.HomeAssistant = HomeAssistant
ha_core.ServiceCall = ServiceCall


def callback(func):
    """No-op stand-in for homeassistant.core.callback."""
    return func


ha_core.callback = callback
sys.modules["homeassistant.core"] = ha_core

ha_device_registry_for_init = types.ModuleType("homeassistant.helpers.device_registry")


class DeviceInfo(dict):
    """Stand-in for the DeviceInfo TypedDict (kwargs -> dict)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)


@dataclasses.dataclass
class ChildDeviceInfo:
    """Stand-in for homeassistant.helpers.device_registry.ChildDeviceInfo (dataclass)."""

    identifiers: set
    parent_device_id: str
    name: str | None = None
    suggested_area: str | None = None


class DeviceEntry:
    """Minimal stand-in for homeassistant.helpers.device_registry.DeviceEntry."""

    def __init__(self, identifiers, config_entries=None):
        self.identifiers = identifiers
        self.config_entries = config_entries or set()
        self.id = None
        self.name = None
        self.via_device_id = None
        self.parent_device_id = None


class ChildDeviceEntry:
    """Stand-in for homeassistant.helpers.device_registry.ChildDeviceEntry (HA 2026.9+).

    Nur als Typ fuer die Child-Erkennung (0.49.2); echte Child Devices haben
    kein via_device_id (Zugriff warnt in HA, ab 2027.9 Fehler).
    """


class FakeDeviceRegistry:
    """Minimal stand-in for homeassistant.helpers.device_registry.DeviceRegistry.

    Tests populate ``registry.devices[device_id] = DeviceEntry(...)``
    directly, then set it on the fake hass as ``hass.device_registry =
    FakeDeviceRegistry()`` before calling ``dr.async_get(hass)``.
    ``clear_via_on_convert`` steuert, ob die Umwandlung in ein Child Device
    ``via_device_id`` selbst entfernt (in der HA-Doku nicht belegt).
    """

    def __init__(self, clear_via_on_convert=True):
        self.devices: dict[str, DeviceEntry] = {}
        self.clear_via_on_convert = clear_via_on_convert
        self.update_calls: list = []

    def async_get(self, device_id):
        return self.devices.get(device_id)

    def async_get_device(self, identifiers=None, connections=None):
        for dev in self.devices.values():
            if identifiers and identifiers & dev.identifiers:
                return dev
        return None

    def _add(self, identifiers, config_entry_id, name):
        entry = DeviceEntry(identifiers=set(identifiers), config_entries={config_entry_id})
        entry.id = f"dev{len(self.devices)}"
        entry.name = name
        self.devices[entry.id] = entry
        return entry

    def async_get_or_create(self, config_entry_id=None, identifiers=None, **kwargs):
        """Record created devices; via_device must exist."""
        via = kwargs.get("via_device")
        via_dev = None
        if via is not None:
            via_dev = next((d for d in self.devices.values() if via in d.identifiers), None)
            if via_dev is None:
                raise AssertionError(f"via_device {via} not created before child device")
        for dev in self.devices.values():
            if identifiers & dev.identifiers:
                if dev.parent_device_id is not None:
                    raise AssertionError("child device registered as main device")
                return dev
        entry = self._add(identifiers, config_entry_id, kwargs.get("name"))
        entry.via_device = via
        entry.via_device_id = via_dev.id if via_dev else None
        return entry

    def async_get_or_create_child(
        self, *, config_entry_id, identifiers, parent_device_id, name=None, **kwargs
    ):
        forbidden = {"via_device", "via_device_id", "connections", "manufacturer", "model"}
        if forbidden & set(kwargs):
            raise AssertionError(f"forbidden child fields {forbidden & set(kwargs)}")
        parent = self.devices.get(parent_device_id)
        if parent is None:
            raise AssertionError("parent device not registered")
        if parent.parent_device_id is not None:
            raise AssertionError("child of child")
        for dev in self.devices.values():
            if identifiers & dev.identifiers:
                dev.parent_device_id = parent_device_id
                if self.clear_via_on_convert:
                    dev.via_device_id = None
                dev.name = name
                return dev
        entry = self._add(identifiers, config_entry_id, name)
        entry.parent_device_id = parent_device_id
        return entry

    def async_update_device(self, device_id, **kwargs):
        self.update_calls.append((device_id, kwargs))
        dev = self.devices[device_id]
        for key, value in kwargs.items():
            setattr(dev, key, value)
        return dev


def _dr_async_get(hass):
    registry = getattr(hass, "device_registry", None)
    if registry is None:
        registry = FakeDeviceRegistry()
        hass.device_registry = registry
    return registry


ha_device_registry_for_init.DeviceEntry = DeviceEntry
ha_device_registry_for_init.DeviceInfo = DeviceInfo
ha_device_registry_for_init.ChildDeviceEntry = ChildDeviceEntry
ha_device_registry_for_init.ChildDeviceInfo = ChildDeviceInfo
ha_device_registry_for_init.FakeDeviceRegistry = FakeDeviceRegistry
ha_device_registry_for_init.async_get = _dr_async_get
sys.modules["homeassistant.helpers.device_registry"] = ha_device_registry_for_init

# Stand-in for homeassistant.helpers.entity_registry (0.46.1: Bereinigung der
# alten text-Entities Bringzeit/Abholzeit). Eintraege sind
# (domain, platform, unique_id) -> entity_id, wie im echten Registry-Index.
ha_entity_registry = types.ModuleType("homeassistant.helpers.entity_registry")


class FakeRegistryEntry:
    """Minimal stand-in for entity_registry.RegistryEntry."""

    def __init__(self, entity_id, platform, unique_id, config_entry_id, disabled_by=None):
        self.entity_id = entity_id
        self.domain = entity_id.split(".", 1)[0]
        self.platform = platform
        self.unique_id = unique_id
        self.config_entry_id = config_entry_id
        self.disabled_by = disabled_by


class RegistryEntryDisabler(str, enum.Enum):
    """Stand-in for entity_registry.RegistryEntryDisabler (0.49.4)."""

    CONFIG_ENTRY = "config_entry"
    DEVICE = "device"
    HASS = "hass"
    INTEGRATION = "integration"
    USER = "user"


class FakeEntityRegistry:
    def __init__(self):
        self._entries: dict[tuple[str, str, str], str] = {}
        self._config_entry: dict[tuple[str, str, str], str | None] = {}
        self._disabled_by: dict[tuple[str, str, str], Any] = {}
        self.removed: list[str] = []
        self.renamed: list[tuple[str, str]] = []
        self.disabled_updates: list[tuple[str, Any]] = []

    def add(self, domain, platform, unique_id, entity_id, config_entry_id=None, disabled_by=None):
        self._entries[(domain, platform, unique_id)] = entity_id
        self._config_entry[(domain, platform, unique_id)] = config_entry_id
        self._disabled_by[(domain, platform, unique_id)] = disabled_by

    def _entry(self, key):
        return FakeRegistryEntry(
            self._entries[key], key[1], key[2], self._config_entry.get(key), self._disabled_by.get(key)
        )

    def async_get(self, entity_id):
        for key, value in self._entries.items():
            if value == entity_id:
                return self._entry(key)
        return None

    def async_update_entity(self, entity_id, *, new_entity_id=None, **kwargs):
        """Wie HA: ValueError, wenn die neue entity_id schon vergeben ist."""
        if "disabled_by" in kwargs:
            value = kwargs.pop("disabled_by")
            key = next(k for k, v in self._entries.items() if v == entity_id)
            self._disabled_by[key] = value
            self.disabled_updates.append((entity_id, value))
        if kwargs:
            raise AssertionError(f"unexpected update fields {sorted(kwargs)}")
        if new_entity_id is not None and new_entity_id != entity_id:
            if new_entity_id in self._entries.values():
                raise ValueError("Entity with this ID is already registered")
            for key, value in self._entries.items():
                if value == entity_id:
                    self._entries[key] = new_entity_id
                    self.renamed.append((entity_id, new_entity_id))
                    return self._entry(key)
            raise KeyError(entity_id)
        return self.async_get(entity_id)

    def entity_ids(self):
        return sorted(self._entries.values())

    def async_get_entity_id(self, domain, platform, unique_id):
        return self._entries.get((domain, platform, unique_id))

    def async_remove(self, entity_id):
        for key, value in list(self._entries.items()):
            if value == entity_id:
                del self._entries[key]
                self.removed.append(entity_id)
                return
        raise KeyError(entity_id)


def _er_async_get(hass):
    registry = getattr(hass, "entity_registry", None)
    if registry is None:
        registry = FakeEntityRegistry()
        hass.entity_registry = registry
    return registry


def _er_entries_for_config_entry(registry, config_entry_id):
    return [
        registry._entry(key)
        for key in list(registry._entries)
        if registry._config_entry.get(key) == config_entry_id
    ]


ha_entity_registry.FakeEntityRegistry = FakeEntityRegistry
ha_entity_registry.FakeRegistryEntry = FakeRegistryEntry
ha_entity_registry.RegistryEntryDisabler = RegistryEntryDisabler
ha_entity_registry.async_entries_for_config_entry = _er_entries_for_config_entry
ha_entity_registry.async_get = _er_async_get
sys.modules["homeassistant.helpers.entity_registry"] = ha_entity_registry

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

# homeassistant.util.dt mock: defined early because bulletin.py (needed by
# sensor.py) and calendar.py both import it.
ha_util_dt = types.ModuleType("homeassistant.util.dt")
ha_util_dt.DEFAULT_TIME_ZONE = timezone.utc
# Stand-in for dt_util.now(): system-local aware time (tests compare with date.today()).
ha_util_dt.now = lambda: datetime.now(timezone.utc).astimezone()
ha_util = types.ModuleType("homeassistant.util")


def _slugify(text, *, separator="_"):
    """Stand-in for homeassistant.util.slugify (Umlaute -> ASCII, Rest -> _)."""
    import re
    import unicodedata

    ascii_text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", separator, ascii_text.lower()).strip(separator)


ha_util.slugify = _slugify
sys.modules["homeassistant.util"] = ha_util
sys.modules["homeassistant.util.dt"] = ha_util_dt

_api = _load("custom_components.lkos_kita.api", "api.py")

_checkin = _load("custom_components.lkos_kita.checkin", "checkin.py")
_common = _load("custom_components.lkos_kita.common", "common.py")
_checkin_message = _load("custom_components.lkos_kita.checkin_message", "checkin_message.py")
_bulletin = _load("custom_components.lkos_kita.bulletin", "bulletin.py")
_holidays = _load("custom_components.lkos_kita.holidays", "holidays.py")
_openinghours = _load("custom_components.lkos_kita.openinghours", "openinghours.py")
_careschedule = _load("custom_components.lkos_kita.careschedule", "careschedule.py")
_pickups = _load("custom_components.lkos_kita.pickups", "pickups.py")
_mails = _load("custom_components.lkos_kita.mails", "mails.py")
_messenger = _load("custom_components.lkos_kita.messenger", "messenger.py")
_absences = _load("custom_components.lkos_kita.absences", "absences.py")
_coordinator = _load("custom_components.lkos_kita.coordinator", "coordinator.py")
_config_flow = _load("custom_components.lkos_kita.config_flow", "config_flow.py")
_init = _load("custom_components.lkos_kita.__init__", "__init__.py")

# --- Minimal mocks for sensor.py's additional HA imports ---

ha_sensor = types.ModuleType("homeassistant.components.sensor")


class SensorEntityDescription:
    def __init__(
        self,
        key,
        name=None,
        icon=None,
        native_unit_of_measurement=None,
        translation_key=None,
        entity_registry_enabled_default=True,
    ):
        self.entity_registry_enabled_default = entity_registry_enabled_default
        self.translation_key = translation_key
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

    hass = None

    @property
    def available(self):
        return True

    async def async_added_to_hass(self):
        """Real CoordinatorEntity registers its listener here (no-op in tests)."""

    def async_on_remove(self, func):
        self._on_remove_callbacks = getattr(self, "_on_remove_callbacks", [])
        self._on_remove_callbacks.append(func)

    def async_write_ha_state(self):
        """Counts writes so tests can assert updates (0.46.2 Vorschau)."""
        self._write_count = getattr(self, "_write_count", 0) + 1

    _write_count = 0


ha_update_coordinator.CoordinatorEntity = CoordinatorEntity

_sensor = _load("custom_components.lkos_kita.sensor", "sensor.py")

# --- Minimal mocks for calendar.py's additional HA imports ---

ha_calendar = types.ModuleType("homeassistant.components.calendar")


class CalendarEvent:
    """Minimal stand-in for homeassistant.components.calendar.CalendarEvent.

    Mirrors the real dataclass's "end must be after start" validation
    (see contributors.home-assistant.io calendar-best-practices) AND its
    "all datetimes must be timezone-aware" validation (real
    ``CalendarEvent.__post_init__`` raises ``HomeAssistantError:
    Failed to validate CalendarEvent: Expected all values to have a
    timezone`` for naive datetimes) - the latter check was MISSING here
    until 0.23.0, which let a real live bug (calendar.py's ``_parse_dt``
    building naive datetimes from the API's naive ISO strings) pass the
    entire test suite while silently producing 0 events against live
    Home Assistant. Both checks now match the real dataclass's contract.
    """

    def __init__(self, start, end, summary, description=None, uid=None, location=None):
        if end <= start:
            raise ValueError("CalendarEvent end must be after start")
        if hasattr(start, "tzinfo") and start.tzinfo is None:
            raise ValueError("Expected all values to have a timezone")
        if hasattr(end, "tzinfo") and end.tzinfo is None:
            raise ValueError("Expected all values to have a timezone")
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

# --- Minimal mocks for the Krankmeldung helper platforms (select/date/text/button) ---


class _GenericEntityDescription:
    """Shared stand-in for Select/Date/Text/ButtonEntityDescription."""

    def __init__(self, key, name=None, icon=None):
        self.key = key
        self.name = name
        self.icon = icon


class Entity:
    """Minimal stand-in for homeassistant.helpers.entity.Entity."""

    hass = None
    entity_id = None

    async def async_added_to_hass(self):
        """Real Entity has this no-op hook (mixins call super() on it)."""

    def async_write_ha_state(self):
        """No-op in tests; real HA pushes the new state to the state machine."""

    def async_on_remove(self, func):
        """Collect remove-callbacks like the real Entity."""
        self._on_remove_callbacks = getattr(self, "_on_remove_callbacks", [])
        self._on_remove_callbacks.append(func)


# Stand-in for homeassistant.helpers.event: records registrations so tests
# can fire the midnight callback manually.
ha_event = types.ModuleType("homeassistant.helpers.event")
TIME_CHANGE_REGISTRATIONS: list = []


def _async_track_time_change(hass, action, **kwargs):
    TIME_CHANGE_REGISTRATIONS.append((hass, action, kwargs))
    return lambda: None


ha_event.async_track_time_change = _async_track_time_change
ha_event.TIME_CHANGE_REGISTRATIONS = TIME_CHANGE_REGISTRATIONS
sys.modules["homeassistant.helpers.event"] = ha_event


ha_restore_state = types.ModuleType("homeassistant.helpers.restore_state")


class State:
    """Minimal stand-in for homeassistant.core.State - just the ``state`` string."""

    def __init__(self, state):
        self.state = state


class RestoreEntity:
    """Minimal stand-in for homeassistant.helpers.restore_state.RestoreEntity.

    Tests set ``entity._mock_last_state = State("...")`` before calling
    ``await entity.async_added_to_hass()`` to simulate a HA restart that
    found a previous state in the recorder/state-cache; leaving it unset
    (default ``None``) simulates a fresh install with nothing to restore.
    """

    _mock_last_state: "State | None" = None

    async def async_added_to_hass(self):
        pass

    async def async_get_last_state(self):
        return self._mock_last_state


ha_restore_state.RestoreEntity = RestoreEntity
ha_restore_state.State = State
sys.modules["homeassistant.helpers.restore_state"] = ha_restore_state

ha_select = types.ModuleType("homeassistant.components.select")


class SelectEntityDescription(_GenericEntityDescription):
    pass


class SelectEntity(Entity):
    @property
    def current_option(self):
        return getattr(self, "_attr_current_option", None)

    @property
    def options(self):
        return getattr(self, "_attr_options", [])


ha_select.SelectEntity = SelectEntity
ha_select.SelectEntityDescription = SelectEntityDescription
sys.modules["homeassistant.components.select"] = ha_select

ha_date = types.ModuleType("homeassistant.components.date")


class DateEntityDescription(_GenericEntityDescription):
    pass


class DateEntity(Entity):
    @property
    def native_value(self):
        return getattr(self, "_attr_native_value", None)


ha_date.DateEntity = DateEntity
ha_date.DateEntityDescription = DateEntityDescription
sys.modules["homeassistant.components.date"] = ha_date

ha_text = types.ModuleType("homeassistant.components.text")


class TextEntityDescription(_GenericEntityDescription):
    pass


class TextEntity(Entity):
    @property
    def native_value(self):
        return getattr(self, "_attr_native_value", None)


ha_text.TextEntity = TextEntity
ha_text.TextEntityDescription = TextEntityDescription
sys.modules["homeassistant.components.text"] = ha_text

ha_button = types.ModuleType("homeassistant.components.button")


class ButtonEntityDescription(_GenericEntityDescription):
    pass


class ButtonEntity(Entity):
    pass


ha_button.ButtonEntity = ButtonEntity
ha_button.ButtonEntityDescription = ButtonEntityDescription
sys.modules["homeassistant.components.button"] = ha_button

# --- time platform (0.46.1: Abholung Bringzeit/Abholzeit) ---
ha_time = types.ModuleType("homeassistant.components.time")


class TimeEntityDescription(_GenericEntityDescription):
    pass


class TimeEntity(Entity):
    @property
    def native_value(self):
        return getattr(self, "_attr_native_value", None)


ha_time.TimeEntity = TimeEntity
ha_time.TimeEntityDescription = TimeEntityDescription
sys.modules["homeassistant.components.time"] = ha_time

_select = _load("custom_components.lkos_kita.select", "select.py")
_date_platform = _load("custom_components.lkos_kita.date", "date.py")
_text = _load("custom_components.lkos_kita.text", "text.py")
_button = _load("custom_components.lkos_kita.button", "button.py")
_time_platform = sys.modules.get("custom_components.lkos_kita.time") or _load("custom_components.lkos_kita.time", "time.py")

ha_binary_sensor = types.ModuleType("homeassistant.components.binary_sensor")


class BinarySensorEntityDescription(_GenericEntityDescription):
    def __init__(self, key, name=None, icon=None, translation_key=None):
        super().__init__(key, name=name, icon=icon)
        self.translation_key = translation_key


class BinarySensorEntity(Entity):
    @property
    def is_on(self):
        return getattr(self, "_attr_is_on", None)


ha_binary_sensor.BinarySensorEntity = BinarySensorEntity
ha_binary_sensor.BinarySensorEntityDescription = BinarySensorEntityDescription
sys.modules["homeassistant.components.binary_sensor"] = ha_binary_sensor

_binary_sensor = _load("custom_components.lkos_kita.binary_sensor", "binary_sensor.py")


import pytest  # noqa: E402


def set_parent_id(entry_id, identifier, parent_id):
    """Test-Helfer (0.49.1): Eltern-Id in einem eigenen hass-Mock ablegen; gibt hass zurueck."""
    hass = HomeAssistant()
    hass.data.setdefault("lkos_kita", {}).setdefault(entry_id, {}).setdefault(
        "parent_device_ids", {}
    )[identifier] = parent_id
    return hass
