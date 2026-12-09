"""Tests for async_remove_config_entry_device (Fix-DeviceRemoval-Icon).

Covers the device-removal hook required by HA's device registry API
(``homeassistant.helpers.device_registry`` -
``async_remove_config_entry_device(hass, config_entry, device_entry)``):
without it, HA's own UI/API refuses every device-delete attempt with
"Config entry does not support device removal", even for devices the
integration itself no longer produces any entities for.
"""
import sys

import pytest

init_mod = sys.modules["custom_components.lkos_kita.__init__"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]

async_remove_config_entry_device = init_mod.async_remove_config_entry_device
DeviceEntry = dr_mod.DeviceEntry


class FakeCoordinator:
    """Just enough for async_remove_config_entry_device: a children list."""

    def __init__(self, children):
        self._children = children

    @property
    def children(self):
        return list(self._children)


class FakeEntry:
    def __init__(self, entry_id, coordinator):
        self.entry_id = entry_id
        self.runtime_data = coordinator


def _child(id_, name="Max"):
    return {"id": id_, "institution_id": None, "name": name}


class TestAsyncRemoveConfigEntryDevice:
    @pytest.mark.asyncio
    async def test_legacy_device_with_active_entities_cannot_be_removed(self):
        """The legacy/first-child device (bare entry_id) is still active."""
        entry = FakeEntry("entryA", FakeCoordinator([_child(99)]))
        device = DeviceEntry(identifiers={("lkos_kita", "entryA")})
        assert await async_remove_config_entry_device(None, entry, device) is False

    @pytest.mark.asyncio
    async def test_additional_child_device_with_active_entities_cannot_be_removed(self):
        entry = FakeEntry("entryA", FakeCoordinator([_child(99), _child(100, "Mia")]))
        device = DeviceEntry(identifiers={("lkos_kita", "entryA_100")})
        assert await async_remove_config_entry_device(None, entry, device) is False

    @pytest.mark.asyncio
    async def test_aggregate_device_with_active_children_cannot_be_removed(self):
        entry = FakeEntry("entryA", FakeCoordinator([_child(99)]))
        device = DeviceEntry(identifiers={("lkos_kita", "entryA_aggregate")})
        assert await async_remove_config_entry_device(None, entry, device) is False

    @pytest.mark.asyncio
    async def test_orphaned_device_without_active_entities_can_be_removed(self):
        """A device for a child the current coordinator snapshot no longer
        knows about (e.g. the archived-duplicate-child devices documented
        in the README's manual-cleanup section) is safe to remove."""
        entry = FakeEntry("entryA", FakeCoordinator([_child(99)]))
        device = DeviceEntry(identifiers={("lkos_kita", "entryA_999_stale")})
        assert await async_remove_config_entry_device(None, entry, device) is True

    @pytest.mark.asyncio
    async def test_other_domain_identifier_is_ignored(self):
        """Identifiers from a different integration domain never match."""
        entry = FakeEntry("entryA", FakeCoordinator([_child(99)]))
        device = DeviceEntry(identifiers={("some_other_domain", "entryA")})
        assert await async_remove_config_entry_device(None, entry, device) is True

    @pytest.mark.asyncio
    async def test_zero_active_children_refuses_removal_conservatively(self):
        """coordinator.children == [] can mean a transient /users/me
        failure (see coordinator.py _ensure_children docstring), not
        necessarily that every device is really gone - must refuse rather
        than guess."""
        entry = FakeEntry("entryA", FakeCoordinator([]))
        device = DeviceEntry(identifiers={("lkos_kita", "entryA")})
        assert await async_remove_config_entry_device(None, entry, device) is False

    @pytest.mark.asyncio
    async def test_no_runtime_data_refuses_removal_conservatively(self):
        """Config entry not (yet) set up -> no coordinator at all."""
        entry = FakeEntry("entryA", None)
        device = DeviceEntry(identifiers={("lkos_kita", "entryA")})
        assert await async_remove_config_entry_device(None, entry, device) is False
