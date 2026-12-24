"""Gruppen-Geraete als echte Child Devices (0.45.1), nur gegen Mocks.

Erfundene Fixtures (Kinder Max/Mia). Identifier bleiben wie in 0.45.0.
"""
import dataclasses
import logging
import sys

import pytest

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
core_mod = sys.modules["homeassistant.core"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]
init_mod = sys.modules["custom_components.lkos_kita.__init__"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
const_mod = sys.modules["custom_components.lkos_kita.const"]

DOMAIN = "lkos_kita"
FORBIDDEN = {"via_device", "via_device_id", "connections", "manufacturer", "model", "sw_version", "hw_version"}


class FakeCoordinator:
    def __init__(self, children, hass):
        self._children = children
        self.hass = hass
        self.data = {}
        self.client = None

    @property
    def children(self):
        return list(self._children)


class FakeEntry:
    def __init__(self, coordinator, entry_id="entryA"):
        self.entry_id = entry_id
        self.runtime_data = coordinator
        self.data = {"username": "user@example.com"}


TWO = [
    {"id": 99, "institution_id": None, "name": "Max Muster"},
    {"id": 100, "institution_id": None, "name": "Mia Muster"},
]


def _setup(children=TWO, registry=None):
    hass = core_mod.HomeAssistant()
    if registry is not None:
        hass.device_registry = registry
    entry = FakeEntry(FakeCoordinator(children, hass))
    entity_mod.async_ensure_devices(hass, entry)
    return hass, entry, dr_mod.async_get(hass)


def _by_ident(registry, ident):
    return next(d for d in registry.devices.values() if (DOMAIN, ident) in d.identifiers)


def test_child_device_info_has_parent_and_no_forbidden_fields():
    _hass, _entry, _reg = _setup([{"id": 7, "institution_id": None, "name": "Zoe"}])
    info = entity_mod.group_device_info("entryA", "u", "kita", legacy_child_name="Zoe", legacy_child_id=7, hass=_hass)
    assert isinstance(info, dr_mod.ChildDeviceInfo)
    assert info.parent_device_id == _by_ident(_reg, "entryA").id
    assert info.identifiers == {(DOMAIN, "7_kita")}
    assert info.name == "Kita"  # 0.46.4: HA stellt den Kindnamen selbst voran
    assert not FORBIDDEN & {f.name for f in dataclasses.fields(info)}


def test_ensure_registers_group_devices_as_children_of_their_own_child():
    _h, _e, reg = _setup()
    for cid, parent in ((99, "entryA"), (100, "entryA_100")):
        parent_id = _by_ident(reg, parent).id
        assert reg.devices[parent_id].parent_device_id is None
        for group in const_mod.DEVICE_GROUP_NAMES:
            dev = _by_ident(reg, f"{cid}_{group}")
            assert dev.parent_device_id == parent_id
            assert dev.via_device_id is None
            assert dev.name == const_mod.DEVICE_GROUP_NAMES[group]
    assert len(reg.devices) == 14


def test_identifiers_unchanged_from_0450():
    _h, _e, reg = _setup()
    idents = {i for d in reg.devices.values() for _, i in d.identifiers}
    expected = {"entryA", "entryA_100"} | {
        f"{c}_{g}" for c in (99, 100) for g in const_mod.DEVICE_GROUP_NAMES
    }
    assert idents == expected


def test_existing_0450_devices_are_converted_in_place_and_via_removed():
    reg = dr_mod.FakeDeviceRegistry(clear_via_on_convert=True)
    # Zustand aus 0.45.0: via_device, kein parent
    parent = reg.async_get_or_create(config_entry_id="entryA", identifiers={(DOMAIN, "entryA")}, name="Max Muster")
    old = reg.async_get_or_create(
        config_entry_id="entryA",
        identifiers={(DOMAIN, "99_kita")},
        name="Max Muster Kita",
        via_device=(DOMAIN, "entryA"),
    )
    old_id = old.id
    assert old.via_device_id == parent.id
    _setup([TWO[0]], registry=reg)
    assert _by_ident(reg, "99_kita").id == old_id
    assert reg.devices[old_id].parent_device_id == parent.id
    assert reg.devices[old_id].via_device_id is None
    assert reg.update_calls == []  # HA raeumt selbst auf, keine Migration noetig


def test_migration_clears_via_when_registry_keeps_it_and_is_idempotent():
    reg = dr_mod.FakeDeviceRegistry(clear_via_on_convert=False)
    reg.async_get_or_create(config_entry_id="entryA", identifiers={(DOMAIN, "entryA")}, name="Max Muster")
    old = reg.async_get_or_create(
        config_entry_id="entryA",
        identifiers={(DOMAIN, "99_kita")},
        name="Max Muster Kita",
        via_device=(DOMAIN, "entryA"),
    )
    hass, entry, _ = _setup([TWO[0]], registry=reg)
    assert reg.devices[old.id].via_device_id is None
    assert reg.devices[old.id].parent_device_id is not None
    calls = len(reg.update_calls)
    assert calls == 1
    entity_mod.async_ensure_devices(hass, entry)  # zweiter Lauf
    assert len(reg.update_calls) == calls


def test_migration_failure_does_not_break_setup(caplog):
    class Boom(dr_mod.FakeDeviceRegistry):
        def async_update_device(self, device_id, **kwargs):
            raise RuntimeError("rejected for child device")

    reg = Boom(clear_via_on_convert=False)
    reg.async_get_or_create(config_entry_id="entryA", identifiers={(DOMAIN, "entryA")}, name="Max Muster")
    reg.async_get_or_create(
        config_entry_id="entryA",
        identifiers={(DOMAIN, "99_kita")},
        name="x",
        via_device=(DOMAIN, "entryA"),
    )
    with caplog.at_level(logging.WARNING):
        _setup([TWO[0]], registry=reg)
    assert "via_device_id" in caplog.text


def test_multichild_separate_parents():
    hass, _e, reg = _setup()
    a = entity_mod.group_device_info("entryA", "u", "abwesenheit", legacy_child_name="Max Muster", legacy_child_id=99, hass=hass)
    b = entity_mod.group_device_info("entryA", "u", "abwesenheit", child=TWO[1], hass=hass)
    assert a.parent_device_id == _by_ident(reg, "entryA").id
    assert b.parent_device_id == _by_ident(reg, "entryA_100").id
    assert a.parent_device_id != b.parent_device_id
    assert a.identifiers != b.identifiers


def test_fallback_on_import_error_uses_via_variant(monkeypatch, caplog):
    monkeypatch.setattr(entity_mod, "ChildDeviceInfo", None)
    with caplog.at_level(logging.WARNING):
        _h, _e, reg = _setup()
    assert "ChildDeviceInfo" in caplog.text
    dev = _by_ident(reg, "99_kita")
    assert dev.parent_device_id is None
    assert dev.via_device_id == _by_ident(reg, "entryA").id
    info = entity_mod.group_device_info("entryA", "u", "kita", legacy_child_name="Max Muster", legacy_child_id=99)
    assert info["via_device"] == (DOMAIN, "entryA")
    assert info["identifiers"] == {(DOMAIN, "99_kita")}
    assert info["manufacturer"] == entity_mod.MANUFACTURER


def test_fallback_when_registry_lacks_child_api(monkeypatch):
    class Old(dr_mod.FakeDeviceRegistry):
        async_get_or_create_child = None

    _h, _e, reg = _setup(registry=Old())
    assert _by_ident(reg, "99_kita").parent_device_id is None
    assert _by_ident(reg, "99_kita").via_device_id is not None


def test_import_without_childdeviceinfo_falls_back_to_none(monkeypatch):
    """Importzweig: fehlt ChildDeviceInfo im HA-Modul, bleibt der Name None."""
    import importlib.util
    from pathlib import Path

    monkeypatch.delattr(dr_mod, "ChildDeviceInfo")
    src = Path(entity_mod.__file__)
    spec = importlib.util.spec_from_file_location("custom_components.lkos_kita._entity_probe", src, submodule_search_locations=None)
    mod = importlib.util.module_from_spec(spec)
    mod.__package__ = "custom_components.lkos_kita"
    spec.loader.exec_module(mod)
    assert mod.ChildDeviceInfo is None


@pytest.mark.asyncio
async def test_removal_knows_group_identifiers():
    entry = FakeEntry(FakeCoordinator(TWO, None))
    for ident, removable in (("99_tagesbericht", False), ("100_nachrichten", False), ("1_kita", True)):
        device = dr_mod.DeviceEntry(identifiers={(DOMAIN, ident)})
        assert await init_mod.async_remove_config_entry_device(None, entry, device) is removable


@pytest.mark.asyncio
async def test_dry_run_target_resolves_child_device_id():
    hass, entry, reg = _setup()
    hass.config_entries._entries["entryA"] = entry
    dev = _by_ident(reg, "100_abwesenheit")
    assert dev.parent_device_id is not None
    _e, _c, child_id, name = await services_mod._resolve_target(hass, dev.id)
    assert (child_id, name) == (100, "Mia Muster")
    dev0 = _by_ident(reg, "99_abholung")
    _e, _c, child_id, name = await services_mod._resolve_target(hass, dev0.id)
    assert (child_id, name) == (99, "Max Muster")
