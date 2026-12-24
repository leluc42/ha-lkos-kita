"""0.49.1: Eltern-Geräte-Ids pro Config-Entry statt im Modul-Cache.

hass.data[DOMAIN][entry_id]["parent_device_ids"], beim Entladen aufgeräumt.
Erfundene Fixtures, nur gegen die handgebauten Mocks.
"""
import asyncio
import sys

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
init_mod = sys.modules["custom_components.lkos_kita.__init__"]
select_mod = sys.modules["custom_components.lkos_kita.select"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
core_mod = sys.modules["homeassistant.core"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]

DOMAIN = "lkos_kita"


class FakeCoordinator:
    def __init__(self, children, hass=None):
        self._children = children
        self.hass = hass
        self.data = {}
        self.client = None

    @property
    def children(self):
        return list(self._children)

    def async_add_listener(self, *a, **k):
        return lambda: None


class FakeEntry:
    def __init__(self, entry_id, children, hass=None):
        self.entry_id = entry_id
        self.runtime_data = FakeCoordinator(children, hass)
        self.data = {"username": "user@example.com"}


A = [{"id": 99, "institution_id": None, "name": "Max Muster"}]
B = [{"id": 200, "institution_id": None, "name": "Lena Beispiel"}]


def _two():
    hass = core_mod.HomeAssistant()
    a, b = FakeEntry("entryA", A, hass), FakeEntry("entryB", B, hass)
    entity_mod.async_ensure_devices(hass, a)
    entity_mod.async_ensure_devices(hass, b)
    return hass, a, b


async def _unload_ok(entry, platforms):
    return True


def test_no_module_level_cache():
    assert not hasattr(entity_mod, "_PARENT_IDS")


def test_stored_per_entry_in_hass_data():
    hass, _a, _b = _two()
    ids_a = entity_mod.parent_device_ids(hass, "entryA")
    ids_b = entity_mod.parent_device_ids(hass, "entryB")
    assert set(ids_a) == {"entryA"} and set(ids_b) == {"entryB"}
    assert hass.data[DOMAIN]["entryA"]["parent_device_ids"] is ids_a
    assert ids_a["entryA"] != ids_b["entryB"]


def test_entries_do_not_influence_each_other():
    hass, a, _b = _two()
    before_b = dict(entity_mod.parent_device_ids(hass, "entryB"))
    entity_mod.async_ensure_devices(hass, a)  # erneuter Lauf fuer A
    assert entity_mod.parent_device_ids(hass, "entryB") == before_b
    info_b = entity_mod.group_device_info("entryB", "u", "kita", legacy_child_name="Lena Beispiel", legacy_child_id=200, hass=hass)
    assert isinstance(info_b, dr_mod.ChildDeviceInfo)
    assert info_b.parent_device_id == before_b["entryB"]


def test_without_hass_falls_back_to_via_device():
    _two()
    info = entity_mod.group_device_info("entryA", "u", "kita", legacy_child_name="Max Muster", legacy_child_id=99)
    assert not isinstance(info, dr_mod.ChildDeviceInfo)


def test_unload_cleans_up_only_own_entry_and_reload_restores(monkeypatch):
    hass, a, _b = _two()
    old = entity_mod.parent_device_ids(hass, "entryA")["entryA"]
    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", _unload_ok, raising=False)
    assert asyncio.run(init_mod.async_unload_entry(hass, a)) is True
    assert "entryA" not in hass.data[DOMAIN]
    assert entity_mod.parent_device_ids(hass, "entryA") == {}
    assert set(entity_mod.parent_device_ids(hass, "entryB")) == {"entryB"}
    entity_mod.async_ensure_devices(hass, a)  # Reload: Setup laeuft erneut
    assert entity_mod.parent_device_ids(hass, "entryA")["entryA"] == old


def test_failed_unload_keeps_ids(monkeypatch):
    hass, a, _b = _two()

    async def _fail(entry, platforms):
        return False

    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", _fail, raising=False)
    assert asyncio.run(init_mod.async_unload_entry(hass, a)) is False
    assert set(entity_mod.parent_device_ids(hass, "entryA")) == {"entryA"}


def test_entities_use_their_entry_ids():
    hass, _a, b = _two()
    sel = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryB", "u", legacy_child_name="Lena Beispiel", legacy_child_id=200)
    assert sel._attr_device_info.parent_device_id == entity_mod.parent_device_ids(hass, "entryB")["entryB"]
    btn = button_mod.LkosKitaAbholungDryRunButton("entryB", "u", legacy_child_name="Lena Beispiel", legacy_child_id=200, hass=hass)
    assert isinstance(btn._attr_device_info, dr_mod.ChildDeviceInfo)
    sen = sensor_mod.LkosKitaOpeningHoursSensor(
        b.runtime_data, sensor_mod.OPENING_HOURS_DESCRIPTION, "u", "entryB", legacy_child_name="Lena Beispiel", legacy_child_id=200
    )
    assert sen._attr_device_info.parent_device_id == entity_mod.parent_device_ids(hass, "entryB")["entryB"]
