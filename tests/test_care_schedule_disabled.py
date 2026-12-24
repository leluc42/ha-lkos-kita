"""0.49.4: Betreuungsplan standardmaessig deaktiviert, Abruf nur bei aktivierter Entity.

Handgebaute Registry-Mocks, erfundene Fixtures (Max/Mia Muster).
"""
import sys

import pytest

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
core_mod = sys.modules["homeassistant.core"]
er_mod = sys.modules["homeassistant.helpers.entity_registry"]
const_mod = sys.modules["custom_components.lkos_kita.const"]

DOMAIN = "lkos_kita"
MARKER = "care_schedule_default_disabled_v1"
MAX = {"id": 99, "institution_id": None, "name": "Max Muster"}
MIA = {"id": 100, "institution_id": None, "name": "Mia Muster"}
INTEGRATION = er_mod.RegistryEntryDisabler.INTEGRATION
USER = er_mod.RegistryEntryDisabler.USER


class _Coord:
    def __init__(self, children):
        self.children = children


class _Entry:
    def __init__(self, children, data=None):
        self.entry_id = "entryA"
        self.data = data if data is not None else {"username": "u@example.com"}
        self.options = {}
        self.runtime_data = _Coord(children)


def _hass(entries):
    hass = core_mod.HomeAssistant()
    reg = er_mod.FakeEntityRegistry()
    for uid, (entity_id, disabled_by) in entries.items():
        reg.add("sensor", DOMAIN, uid, entity_id, config_entry_id="entryA", disabled_by=disabled_by)
    hass.entity_registry = reg
    return hass, reg


def _disabled(reg, uid):
    return reg._entry(("sensor", DOMAIN, uid)).disabled_by


def test_description_disabled_by_default():
    assert const_mod.CONF_CARE_SCHEDULE_DISABLED_MARKER == MARKER
    assert sensor_mod.CARE_SCHEDULE_DESCRIPTION.entity_registry_enabled_default is False


def test_existing_enabled_entities_are_disabled_once_multichild():
    hass, reg = _hass(
        {
            "entryA_care_schedule": ("sensor.max_muster_kita_betreuungsplan", None),
            "entryA_100_care_schedule": ("sensor.mia_muster_kita_betreuungsplan", None),
            "entryA_opening_hours": ("sensor.max_muster_kita_offnungszeiten", None),
        }
    )
    entry = _Entry([MAX, MIA])
    changed = entity_mod.async_disable_care_schedule_default(hass, entry)
    assert sorted(changed) == ["sensor.max_muster_kita_betreuungsplan", "sensor.mia_muster_kita_betreuungsplan"]
    assert _disabled(reg, "entryA_care_schedule") == INTEGRATION
    assert _disabled(reg, "entryA_100_care_schedule") == INTEGRATION
    assert _disabled(reg, "entryA_opening_hours") is None
    assert entry.data[MARKER] is True
    assert entry.data["username"] == "u@example.com"


def test_user_reenabled_entity_is_never_disabled_again():
    hass, reg = _hass({"entryA_care_schedule": ("sensor.max_muster_kita_betreuungsplan", None)})
    entry = _Entry([MAX], data={"username": "u@example.com", MARKER: True})
    assert entity_mod.async_disable_care_schedule_default(hass, entry) == []
    assert reg.disabled_updates == []


def test_already_disabled_by_user_stays_user():
    hass, reg = _hass({"entryA_care_schedule": ("sensor.max_muster_kita_betreuungsplan", USER)})
    entry = _Entry([MAX])
    assert entity_mod.async_disable_care_schedule_default(hass, entry) == []
    assert _disabled(reg, "entryA_care_schedule") == USER
    assert entry.data[MARKER] is True


def test_second_run_does_nothing():
    hass, reg = _hass({"entryA_care_schedule": ("sensor.max_muster_kita_betreuungsplan", None)})
    entry = _Entry([MAX])
    entity_mod.async_disable_care_schedule_default(hass, entry)
    reg._disabled_by[("sensor", DOMAIN, "entryA_care_schedule")] = None  # Nutzer aktiviert wieder
    assert entity_mod.async_disable_care_schedule_default(hass, entry) == []
    assert len(reg.disabled_updates) == 1


def test_without_children_marker_is_not_set():
    hass, reg = _hass({"entryA_care_schedule": ("sensor.max_muster_kita_betreuungsplan", None)})
    entry = _Entry([])
    assert entity_mod.async_disable_care_schedule_default(hass, entry) == []
    assert MARKER not in entry.data


def test_setup_entry_runs_migration():
    init_mod = sys.modules["custom_components.lkos_kita.__init__"]
    assert "async_disable_care_schedule_default" in init_mod.async_setup_entry.__code__.co_names


def test_migration_runs_before_update_listener():
    """async_update_entry ruft in HA die Update-Listener: sonst Reload beim Setup."""
    import inspect

    init_mod = sys.modules["custom_components.lkos_kita.__init__"]
    src = inspect.getsource(init_mod.async_setup_entry)
    assert src.index("async_disable_care_schedule_default(hass, entry)") < src.index("entry.add_update_listener(")


# --- Abruf nur bei aktivierter Entity -----------------------------------------


class _Client:
    def __init__(self):
        self.calls = []

    async def get_care_schedule(self, child_id):
        self.calls.append(child_id)
        return {"RecurringAttendance": None}


def _coordinator(hass, entry, children):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.hass = hass
    c.config_entry = entry
    c.client = _Client()
    c._slow_cache = {}
    c._children = children
    return c


@pytest.mark.asyncio
async def test_no_request_when_all_disabled():
    hass, _reg = _hass(
        {
            "entryA_care_schedule": ("sensor.a", INTEGRATION),
            "entryA_100_care_schedule": ("sensor.b", USER),
        }
    )
    entry = _Entry([MAX, MIA], data={MARKER: True})
    c = _coordinator(hass, entry, [MAX, MIA])
    assert await c._maybe_fetch_care_schedule(0, 99) is None
    assert await c._maybe_fetch_care_schedule(1, 100) is None
    assert c.client.calls == []


@pytest.mark.asyncio
async def test_request_only_for_enabled_child():
    hass, _reg = _hass(
        {
            "entryA_care_schedule": ("sensor.a", INTEGRATION),
            "entryA_100_care_schedule": ("sensor.b", None),
        }
    )
    entry = _Entry([MAX, MIA], data={MARKER: True})
    c = _coordinator(hass, entry, [MAX, MIA])
    await c._maybe_fetch_care_schedule(0, 99)
    assert await c._maybe_fetch_care_schedule(1, 100) == {"RecurringAttendance": None}
    assert c.client.calls == [100]


@pytest.mark.asyncio
async def test_no_request_before_migration_or_without_registry_entry():
    hass, _reg = _hass({"entryA_care_schedule": ("sensor.a", None)})
    c = _coordinator(hass, _Entry([MAX]), [MAX])  # Merker fehlt noch
    assert await c._maybe_fetch_care_schedule(0, 99) is None
    hass2, _ = _hass({})
    c2 = _coordinator(hass2, _Entry([MAX], data={MARKER: True}), [MAX])  # Neuinstallation
    assert await c2._maybe_fetch_care_schedule(0, 99) is None
    assert c.client.calls == [] and c2.client.calls == []
