"""Tests for multi-child support (Feature-MultiChild).

Covers:
- api.py: extract_active_children()/is_child_archived() archived-filtering
- coordinator.py: _ensure_children()/children for 1 child, 2 active
  children, 1 active+1 archived, and 0 children
- sensor.py/calendar.py async_setup_entry(): correct entity counts and
  unique_id/device back-compat for the same four scenarios

None of these shapes are verified against a live backend with real
multiple children - see api.py/coordinator.py module docstrings for the
project's general "unverified, must degrade gracefully" caveat, which
applies here too.
"""
import sys

import pytest

api_mod = sys.modules["custom_components.lkos_kita.api"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
calendar_mod = sys.modules["custom_components.lkos_kita.calendar"]

LkosKitaApiClient = api_mod.LkosKitaApiClient
LkosKitaCoordinator = coordinator_mod.LkosKitaCoordinator

ONE_CHILD_ME = {
    "id": 42,
    "Children": [{"Id": 99, "Name": "Max", "State": "CheckedIn"}],
}

TWO_ACTIVE_CHILDREN_ME = {
    "id": 42,
    "Children": [
        {"Id": 99, "Name": "Max", "State": "CheckedIn", "InstitutionId": 5},
        {"Id": 100, "Name": "Mia", "State": "CheckedOut", "InstitutionId": 5},
    ],
}

ONE_ACTIVE_ONE_ARCHIVED_ME = {
    "id": 42,
    "Children": [
        {"Id": 99, "Name": "Max", "State": "CheckedIn", "InstitutionId": 5},
        {
            "Id": 101,
            "Name": "Alt",
            "State": "CheckedOut",
            "IsArchived": True,
            "Institution": {"Name": "Archive"},
        },
    ],
}

ZERO_CHILDREN_ME = {"id": 42, "Children": []}


# ---------------------------------------------------------------------
# api.py: extract_active_children() / is_child_archived()
# ---------------------------------------------------------------------


class TestExtractActiveChildren:
    def test_one_child_status_quo(self):
        active = LkosKitaApiClient.extract_active_children(ONE_CHILD_ME)
        assert len(active) == 1
        assert active[0]["Id"] == 99

    def test_two_active_children(self):
        active = LkosKitaApiClient.extract_active_children(TWO_ACTIVE_CHILDREN_ME)
        assert [c["Id"] for c in active] == [99, 100]

    def test_one_active_one_archived_excludes_archived(self):
        active = LkosKitaApiClient.extract_active_children(ONE_ACTIVE_ONE_ARCHIVED_ME)
        assert len(active) == 1
        assert active[0]["Id"] == 99

    def test_zero_children(self):
        assert LkosKitaApiClient.extract_active_children(ZERO_CHILDREN_ME) == []

    def test_missing_or_invalid_me_data(self):
        assert LkosKitaApiClient.extract_active_children(None) == []
        assert LkosKitaApiClient.extract_active_children("garbage") == []
        assert LkosKitaApiClient.extract_active_children({"no_children_key": 1}) == []

    def test_archived_via_isarchived_only(self):
        child = {"Id": 1, "IsArchived": True}
        assert LkosKitaApiClient.is_child_archived(child) is True

    def test_archived_via_institution_name_only(self):
        child = {"Id": 1, "Institution": {"Name": "Archive"}}
        assert LkosKitaApiClient.is_child_archived(child) is True

    def test_not_archived_when_both_signals_absent(self):
        child = {"Id": 1, "State": "CheckedIn"}
        assert LkosKitaApiClient.is_child_archived(child) is False


# ---------------------------------------------------------------------
# coordinator.py: _ensure_children() / children
# ---------------------------------------------------------------------


class FakeApiClient:
    """Minimal stand-in exposing only what _ensure_children() touches."""

    def __init__(self, me_data):
        self._me_data = me_data

    async def get_me(self):
        return self._me_data

    extract_active_children = staticmethod(LkosKitaApiClient.extract_active_children)
    extract_child_institution_id = staticmethod(LkosKitaApiClient.extract_child_institution_id)
    extract_child_name = staticmethod(LkosKitaApiClient.extract_child_name)


def make_bare_coordinator(me_data):
    coordinator = LkosKitaCoordinator.__new__(LkosKitaCoordinator)
    coordinator.client = FakeApiClient(me_data)
    coordinator._children = []
    coordinator._child_id = None
    coordinator._institution_id = None
    return coordinator


class TestEnsureChildren:
    @pytest.mark.asyncio
    async def test_one_child_status_quo(self):
        coordinator = make_bare_coordinator(ONE_CHILD_ME)
        await coordinator._ensure_children()
        assert [c["id"] for c in coordinator.children] == [99]
        # Legacy mirror attrs still populated for back-compat.
        assert coordinator._child_id == 99

    @pytest.mark.asyncio
    async def test_two_active_children(self):
        coordinator = make_bare_coordinator(TWO_ACTIVE_CHILDREN_ME)
        await coordinator._ensure_children()
        assert [c["id"] for c in coordinator.children] == [99, 100]
        assert coordinator.children[0]["name"] == "Max"
        assert coordinator.children[1]["name"] == "Mia"
        # children is a copy - mutating it must not affect the coordinator.
        coordinator.children.append({"id": 999})
        assert [c["id"] for c in coordinator.children] == [99, 100]

    @pytest.mark.asyncio
    async def test_one_active_one_archived_ignores_archived(self):
        coordinator = make_bare_coordinator(ONE_ACTIVE_ONE_ARCHIVED_ME)
        await coordinator._ensure_children()
        assert [c["id"] for c in coordinator.children] == [99]

    @pytest.mark.asyncio
    async def test_zero_children_no_crash(self):
        coordinator = make_bare_coordinator(ZERO_CHILDREN_ME)
        await coordinator._ensure_children()
        assert coordinator.children == []
        assert coordinator._child_id is None

    @pytest.mark.asyncio
    async def test_runs_only_once(self):
        coordinator = make_bare_coordinator(TWO_ACTIVE_CHILDREN_ME)
        await coordinator._ensure_children()
        coordinator.client._me_data = ZERO_CHILDREN_ME
        await coordinator._ensure_children()
        # Still the originally-resolved children - no re-fetch happened.
        assert [c["id"] for c in coordinator.children] == [99, 100]


# ---------------------------------------------------------------------
# sensor.py / calendar.py async_setup_entry(): entity counts + back-compat
# ---------------------------------------------------------------------


class FakeCoordinatorForEntities:
    """Just enough for sensor.py/calendar.py async_setup_entry()."""

    def __init__(self, children, hass=None):
        self._children_list = children
        self.hass = hass

    @property
    def children(self):
        return list(self._children_list)


class FakeEntry:
    def __init__(self, username="user@example.com", entry_id="entryA"):
        self.runtime_data = None
        self.entry_id = entry_id
        self.data = {"username": username}


def _child(id_, name):
    return {"id": id_, "institution_id": None, "name": name}


class TestSensorSetupEntry:
    @pytest.mark.asyncio
    async def test_one_child_status_quo_unique_ids_unchanged(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        unique_ids = {e._attr_unique_id for e in collected}
        assert unique_ids == {
            "entryA_mealplan_today",
            "entryA_diary_today",
            "entryA_daily_messages",
            "entryA_unread_mail",
            "entryA_attendance_status",
        }
        for e in collected:
            assert e._attr_device_info["identifiers"] == {("lkos_kita", "entryA")}

    @pytest.mark.asyncio
    async def test_two_active_children_adds_entities_without_unread_mail(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        # 5 legacy + 4 per-child (no unread_mail) = 9
        assert len(collected) == 9
        legacy_ids = {e._attr_unique_id for e in collected if e._child is None}
        child_ids = {e._attr_unique_id for e in collected if e._child is not None}
        assert legacy_ids == {
            "entryA_mealplan_today",
            "entryA_diary_today",
            "entryA_daily_messages",
            "entryA_unread_mail",
            "entryA_attendance_status",
        }
        assert child_ids == {
            "entryA_100_mealplan_today",
            "entryA_100_diary_today",
            "entryA_100_daily_messages",
            "entryA_100_attendance_status",
        }
        for e in collected:
            if e._child is not None:
                assert e._attr_device_info["identifiers"] == {("lkos_kita", "entryA_100")}

    @pytest.mark.asyncio
    async def test_one_active_one_archived_only_legacy_entities(self):
        # Archived child already filtered out upstream by the
        # coordinator - async_setup_entry only ever sees active children.
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        assert len(collected) == 5
        assert all(e._child is None for e in collected)

    @pytest.mark.asyncio
    async def test_zero_children_creates_no_entities_no_crash(self):
        coordinator = FakeCoordinatorForEntities([])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        assert collected == []

    def test_native_value_reads_nested_children_data_for_second_child(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        coordinator.data = {
            "mealplan": {"Text": "Nudeln"},
            "diary": None,
            "daily_messages": [{"m": 1}],
            "unread_mail": {"count": 2},
            "attendance_state": "CheckedIn",
            "attendance_detail": None,
            "children": {
                "100": {
                    "name": "Mia",
                    "daily_messages": [{"m": "a"}, {"m": "b"}],
                    "attendance_state": "CheckedOut",
                    "attendance_detail": {"d": 1},
                },
            },
        }
        description = sensor_mod.SensorEntityDescription(key="daily_messages", name="x")
        entity = sensor_mod.LkosKitaSensor(
            coordinator, description, "user@example.com", "entryA", child=_child(100, "Mia")
        )
        assert entity.native_value == 2

        attendance_desc = sensor_mod.SensorEntityDescription(key="attendance_status", name="x")
        attendance_entity = sensor_mod.LkosKitaSensor(
            coordinator, attendance_desc, "user@example.com", "entryA", child=_child(100, "Mia")
        )
        assert attendance_entity.native_value == "CheckedOut"

        # Legacy entity (child=None) must keep reading the flat keys.
        legacy_entity = sensor_mod.LkosKitaSensor(
            coordinator, description, "user@example.com", "entryA"
        )
        assert legacy_entity.native_value == 1

    def test_mealplan_diary_identical_across_children(self):
        """mealplan/diary are account-wide - same value for every child."""
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        coordinator.data = {"mealplan": {"Text": "Pizza"}, "diary": None, "children": {}}
        description = sensor_mod.SensorEntityDescription(key="mealplan_today", name="x")
        legacy = sensor_mod.LkosKitaSensor(coordinator, description, "u", "entryA")
        child = sensor_mod.LkosKitaSensor(
            coordinator, description, "u", "entryA", child=_child(100, "Mia")
        )
        assert legacy.native_value == child.native_value == "Pizza"


class TestCalendarSetupEntry:
    @pytest.mark.asyncio
    async def test_one_child_status_quo_unique_id_unchanged(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")], hass="hass")
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        assert len(collected) == 1
        assert collected[0]._attr_unique_id == "entryA_calendar"
        assert collected[0]._attr_device_info["identifiers"] == {("lkos_kita", "entryA")}

    @pytest.mark.asyncio
    async def test_two_active_children_two_calendar_entities(self):
        coordinator = FakeCoordinatorForEntities(
            [_child(99, "Max"), _child(100, "Mia")], hass="hass"
        )
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        assert len(collected) == 2
        unique_ids = {e._attr_unique_id for e in collected}
        assert unique_ids == {"entryA_calendar", "entryA_100_calendar"}

    @pytest.mark.asyncio
    async def test_zero_children_creates_no_calendar_entities(self):
        coordinator = FakeCoordinatorForEntities([], hass="hass")
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        assert collected == []

    def test_event_matches_child_filters_by_recipients(self):
        item_for_max = {"Recipients": [{"Name": "Max"}]}
        item_for_mia = {"Recipients": [{"Name": "Mia"}]}
        item_no_recipients = {"Title": "x"}

        assert calendar_mod._event_matches_child(item_for_max, "Max") is True
        assert calendar_mod._event_matches_child(item_for_max, "Mia") is False
        assert calendar_mod._event_matches_child(item_no_recipients, "Mia") is True
        # Legacy entity (child_name=None) always matches.
        assert calendar_mod._event_matches_child(item_for_mia, None) is True
