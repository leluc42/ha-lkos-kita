"""0.49.2: via_device_id wird bei Child Devices nie gelesen (HA-Warnung, ab 2027.9 Fehler).

Handgebaute Mocks, erfundene Fixtures (Max Muster).
"""
import sys

import pytest

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
core_mod = sys.modules["homeassistant.core"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]

DOMAIN = "lkos_kita"


class ViaAccessed(Exception):
    """Wird geworfen, sobald jemand via_device_id eines Child Devices liest."""


class StrictChild:
    """Child-Eintrag wie in HA ab 2026.9: via_device_id-Zugriff warnt/scheitert."""

    def __init__(self, device_id="devC", parent_device_id="devP"):
        self.id = device_id
        self.identifiers = {(DOMAIN, "99_kita")}
        self.parent_device_id = parent_device_id

    @property
    def via_device_id(self):
        raise ViaAccessed("via_device_id read on child device")


class RecordingRegistry:
    def __init__(self):
        self.update_calls = []

    def async_update_device(self, device_id, **kwargs):
        self.update_calls.append((device_id, kwargs))


def test_child_entry_via_device_id_is_never_read():
    reg = RecordingRegistry()
    entity_mod._drop_via_link(reg, StrictChild())  # darf nicht werfen
    assert reg.update_calls == []


def test_child_device_entry_type_is_detected_without_via_access():
    class TypedChild(dr_mod.ChildDeviceEntry):
        def __init__(self):
            self.id = "devT"
            self.identifiers = {(DOMAIN, "99_kita")}

        @property
        def via_device_id(self):
            raise ViaAccessed("via_device_id read on child device")

    reg = RecordingRegistry()
    entity_mod._drop_via_link(reg, TypedChild())
    assert reg.update_calls == []


def test_classic_device_with_via_link_is_still_cleaned():
    reg = RecordingRegistry()
    old = dr_mod.DeviceEntry(identifiers={(DOMAIN, "99_kita")})
    old.id = "devOld"
    old.via_device_id = "devP"
    entity_mod._drop_via_link(reg, old)
    assert reg.update_calls == [("devOld", {"via_device_id": None})]


def test_classic_device_without_via_link_is_untouched():
    reg = RecordingRegistry()
    dev = dr_mod.DeviceEntry(identifiers={(DOMAIN, "99_kita")})
    dev.id = "devN"
    entity_mod._drop_via_link(reg, dev)
    assert reg.update_calls == []


def test_ensure_devices_never_reads_via_on_returned_child_devices():
    class StrictRegistry(dr_mod.FakeDeviceRegistry):
        def async_get_or_create_child(self, **kwargs):
            dev = super().async_get_or_create_child(**kwargs)
            return StrictChild(dev.id, dev.parent_device_id)

    class Coord:
        def __init__(self, hass):
            self.hass = hass
            self.children = [{"id": 99, "institution_id": None, "name": "Max Muster"}]

    class Entry:
        entry_id = "entryA"
        data = {"username": "user@example.com"}

    hass = core_mod.HomeAssistant()
    hass.device_registry = StrictRegistry()
    entry = Entry()
    entry.runtime_data = Coord(hass)
    entity_mod.async_ensure_devices(hass, entry)  # darf nicht werfen
    assert hass.device_registry.update_calls == []
