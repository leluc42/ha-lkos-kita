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

# Live-observed real-world duplicate: the SAME child ("Max Muster")
# appears twice in Children[] - once active (CheckedIn, real Institution),
# once stale with IsArchived == False but Institution.InstitutionName ==
# "Archive" (the archive status lives ONLY in the institution name here,
# not in IsArchived). Regression guard for the "InstitutionName" field
# name (not "Name"/"name") and the resulting duplicate-entity-set bug.
# The stale duplicate is listed FIRST, matching the live report where it
# ended up as children[0] ("the" legacy child) before this was fixed.
DUPLICATE_CHILD_SAME_NAME_ME = {
    "id": 982957,
    "Children": [
        {
            "Id": 982957,
            "Name": "Max Muster",
            "State": "CheckedOut",
            "IsArchived": False,
            "Institution": {"InstitutionName": "Archive"},
        },
        {
            "Id": 982956,
            "Name": "Max Muster",
            "State": "CheckedIn",
            "InstitutionId": 5,
            "Institution": {"InstitutionName": "Kath. Kita St. Dionysius"},
        },
    ],
}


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

    def test_archived_via_institution_name_field(self):
        """Regression (A): real API key is InstitutionName, not Name."""
        child = {
            "Id": 1,
            "IsArchived": False,
            "Institution": {"InstitutionName": "Archive"},
        }
        assert LkosKitaApiClient.is_child_archived(child) is True

    def test_archived_via_institution_name_field_case_insensitive(self):
        child = {"Id": 1, "Institution": {"InstitutionName": "ARCHIVE"}}
        assert LkosKitaApiClient.is_child_archived(child) is True

    def test_duplicate_same_name_excludes_only_the_archive_entry(self):
        """Regression (A): live scenario - 2 Children[] entries for the
        SAME child name, one real/active, one stale with
        Institution.InstitutionName == "Archive" and IsArchived == False.
        Only the active entry (Id 982956) must remain.
        """
        active = LkosKitaApiClient.extract_active_children(DUPLICATE_CHILD_SAME_NAME_ME)
        assert len(active) == 1
        assert active[0]["Id"] == 982956
        assert active[0]["Name"] == "Max Muster"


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

    @pytest.mark.asyncio
    async def test_duplicate_same_name_resolves_the_active_child_as_legacy(self):
        """Regression (A): with the live duplicate scenario, children[0]
        ("the" legacy child) must be the ACTIVE entry (982956), not the
        stale Institution="Archive" duplicate (982957, which happens to
        equal the parent account's own user id in the live report).
        """
        coordinator = make_bare_coordinator(DUPLICATE_CHILD_SAME_NAME_ME)
        await coordinator._ensure_children()
        assert [c["id"] for c in coordinator.children] == [982956]
        assert coordinator._child_id == 982956


# ---------------------------------------------------------------------
# coordinator.py: _fetch_all_children_data() dailymessages child-id usage
# ---------------------------------------------------------------------


class FakeApiClientForDailyMessages(FakeApiClient):
    """Extends FakeApiClient to record every get_daily_messages() call."""

    def __init__(self, me_data):
        super().__init__(me_data)
        self.daily_messages_calls: list[int] = []

    extract_child_state = staticmethod(LkosKitaApiClient.extract_child_state)
    find_attendance_day = staticmethod(LkosKitaApiClient.find_attendance_day)
    extract_journal_events = staticmethod(LkosKitaApiClient.extract_journal_events)

    async def get_daily_messages(self, child_id):
        self.daily_messages_calls.append(child_id)
        return []

    async def get_attendance_weeks(self, child_id, institution_id):
        return None


class TestDailyMessagesUseChildId:
    """Regression (C): ALL children, including the first/legacy one, must
    use their OWN child id for /users/{id}/dailymessages - never the
    account/parent's own user id (live-observed 403 when that regressed).
    """

    @pytest.mark.asyncio
    async def test_legacy_child_uses_its_own_child_id_not_account_user_id(self):
        coordinator = make_bare_coordinator(ONE_CHILD_ME)
        coordinator.client = FakeApiClientForDailyMessages(ONE_CHILD_ME)
        await coordinator._ensure_children()
        await coordinator._fetch_all_children_data("2026-12-09")
        # Account/parent user id is 42 (ONE_CHILD_ME["id"]); the child id
        # is 99 - dailymessages must be called with 99, never 42.
        assert coordinator.client.daily_messages_calls == [99]

    @pytest.mark.asyncio
    async def test_both_children_use_their_own_child_id(self):
        coordinator = make_bare_coordinator(TWO_ACTIVE_CHILDREN_ME)
        coordinator.client = FakeApiClientForDailyMessages(TWO_ACTIVE_CHILDREN_ME)
        await coordinator._ensure_children()
        await coordinator._fetch_all_children_data("2026-12-09")
        # 42 is the account id - must never appear here for either child.
        assert sorted(coordinator.client.daily_messages_calls) == [99, 100]

    @pytest.mark.asyncio
    async def test_live_duplicate_scenario_legacy_child_uses_982956_not_982957(self):
        """End-to-end regression check tying (A) and (C) together: once
        the Archive duplicate (Id 982957, == the account's own user id in
        the live report) is correctly excluded, the remaining legacy
        child's dailymessages call uses 982956 - never 982957.
        """
        coordinator = make_bare_coordinator(DUPLICATE_CHILD_SAME_NAME_ME)
        coordinator.client = FakeApiClientForDailyMessages(DUPLICATE_CHILD_SAME_NAME_ME)
        await coordinator._ensure_children()
        await coordinator._fetch_all_children_data("2026-12-09")
        assert coordinator.client.daily_messages_calls == [982956]
        assert 982957 not in coordinator.client.daily_messages_calls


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
        per_child = [e for e in collected if isinstance(e, sensor_mod.LkosKitaSensor)]
        unique_ids = {e._attr_unique_id for e in per_child}
        assert unique_ids == {
            "entryA_mealplan_today",
            "entryA_diary_today",
            "entryA_daily_journal",
            "entryA_daily_messages",
            "entryA_unread_mail",
            "entryA_attendance_status",
        }
        for e in per_child:
            if e.entity_description.key == "daily_journal":  # Gruppe Tagesbericht (0.45.0)
                assert e._attr_device_info["identifiers"] == {("lkos_kita", "99_tagesbericht")}
            elif e.entity_description.key == "daily_messages":  # Gruppe Tagesmitteilung (0.47.0)
                assert e._attr_device_info["identifiers"] == {("lkos_kita", "99_checkin_nachricht")}
            else:
                assert e._attr_device_info["identifiers"] == {("lkos_kita", "entryA")}

    @pytest.mark.asyncio
    async def test_legacy_device_name_is_child_name_when_known(self):
        """Fix regression: the legacy/first-child device must show the
        CHILD's name (not the username) once it is known - the previous
        'legacy device = username, extra child = child name' split was
        the wrong logic.
        """
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        entry = FakeEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        for e in collected:
            if isinstance(e, sensor_mod.LkosKitaSensor):
                assert e._attr_device_info["name"] in ("Max", "Max Tagesbericht", "Max Tagesmitteilung")

    @pytest.mark.asyncio
    async def test_legacy_device_name_falls_back_to_username_if_no_child_name(self):
        """If the child's name could not be resolved for some reason, the
        legacy device still falls back to the username rather than a
        blank/None name.
        """
        coordinator = FakeCoordinatorForEntities([_child(99, None)])
        entry = FakeEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        for e in collected:
            if isinstance(e, sensor_mod.LkosKitaSensor):
                assert e._attr_device_info["name"] in (
                    "parent@example.com",
                    "parent@example.com Tagesbericht",
                    "parent@example.com Tagesmitteilung",
                )

    @pytest.mark.asyncio
    async def test_two_active_children_adds_entities_without_unread_mail(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        per_child = [e for e in collected if isinstance(e, sensor_mod.LkosKitaSensor)]
        # 6 legacy + 5 per-child (no unread_mail) = 11 (plus 3 aggregate
        # entities, checked separately in TestAggregateSensors).
        assert len(per_child) == 11
        legacy_ids = {e._attr_unique_id for e in per_child if e._child is None}
        child_ids = {e._attr_unique_id for e in per_child if e._child is not None}
        assert legacy_ids == {
            "entryA_mealplan_today",
            "entryA_diary_today",
            "entryA_daily_journal",
            "entryA_daily_messages",
            "entryA_unread_mail",
            "entryA_attendance_status",
        }
        assert child_ids == {
            "entryA_100_mealplan_today",
            "entryA_100_diary_today",
            "entryA_100_daily_journal",
            "entryA_100_daily_messages",
            "entryA_100_attendance_status",
        }
        for e in per_child:
            if e._child is not None:
                expected = {
                    "daily_journal": {("lkos_kita", "100_tagesbericht")},
                    "daily_messages": {("lkos_kita", "100_checkin_nachricht")},
                }.get(e.entity_description.key, {("lkos_kita", "entryA_100")})
                assert e._attr_device_info["identifiers"] == expected

    @pytest.mark.asyncio
    async def test_additional_child_device_name_is_child_name_only(self):
        """Regression (B): additional-child device name must be just the
        child's own name, no username/LKOS-Kita wrapper. The legacy
        device likewise shows its own child's name (Max), not the
        username - see test_legacy_device_name_is_child_name_when_known.
        """
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        entry = FakeEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        for e in collected:
            if not isinstance(e, sensor_mod.LkosKitaSensor):
                continue
            if e._child is not None:
                assert e._attr_device_info["name"] in ("Mia", "Mia Tagesbericht", "Mia Tagesmitteilung")
            else:
                assert e._attr_device_info["name"] in ("Max", "Max Tagesbericht", "Max Tagesmitteilung")

    @pytest.mark.asyncio
    async def test_one_active_one_archived_only_legacy_entities(self):
        # Archived child already filtered out upstream by the
        # coordinator - async_setup_entry only ever sees active children.
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        per_child = [e for e in collected if isinstance(e, sensor_mod.LkosKitaSensor)]
        assert len(per_child) == 6
        assert all(e._child is None for e in per_child)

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
        assert entity.extra_state_attributes["count"] == 2  # 0.47.0: Anzahl im Attribut

        attendance_desc = sensor_mod.SensorEntityDescription(key="attendance_status", name="x")
        attendance_entity = sensor_mod.LkosKitaSensor(
            coordinator, attendance_desc, "user@example.com", "entryA", child=_child(100, "Mia")
        )
        assert attendance_entity.native_value == "CheckedOut"

        # Legacy entity (child=None) must keep reading the flat keys.
        legacy_entity = sensor_mod.LkosKitaSensor(
            coordinator, description, "user@example.com", "entryA"
        )
        assert legacy_entity.extra_state_attributes["count"] == 1

    def test_mealplan_diary_identical_across_children(self):
        """mealplan/diary are account-wide - same value for every child."""
        from datetime import date

        today_field = f"{sensor_mod._WEEKDAY_FIELD_NAMES[date.today().weekday()]}Lunch"
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        coordinator.data = {"mealplan": {today_field: "Pizza"}, "diary": None, "children": {}}
        description = sensor_mod.SensorEntityDescription(key="mealplan_today", name="x")
        legacy = sensor_mod.LkosKitaSensor(coordinator, description, "u", "entryA")
        child = sensor_mod.LkosKitaSensor(
            coordinator, description, "u", "entryA", child=_child(100, "Mia")
        )
        # mealplan_today's own state stays the generic placeholder (see
        # revert in 0.14.0) - identical across children either way.
        assert legacy.native_value == child.native_value == "verfügbar"

        # The actual content ("Pizza") now lives on the dedicated
        # essensplan_text sensor instead, also identical across children.
        text_legacy = sensor_mod.LkosKitaMealplanTextSensor(
            coordinator, sensor_mod.MEALPLAN_TEXT_DESCRIPTION, "u", "entryA"
        )
        text_child = sensor_mod.LkosKitaMealplanTextSensor(
            coordinator, sensor_mod.MEALPLAN_TEXT_DESCRIPTION, "u", "entryA", child=_child(100, "Mia")
        )
        assert text_legacy.native_value == text_child.native_value == "Pizza"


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


# ---------------------------------------------------------------------
# sensor.py: LkosKitaAggregateSensor / async_setup_entry() aggregate wiring
# ---------------------------------------------------------------------


class TestAggregateSensors:
    @pytest.mark.asyncio
    async def test_one_child_creates_aggregate_entities_with_correct_device(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        coordinator.data = {
            "children": {
                "99": {"daily_messages": [{"m": 1}, {"m": 2}], "attendance_state": "CheckedIn"},
            },
        }
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        aggregate = [
            e
            for e in collected
            if isinstance(e, sensor_mod.LkosKitaAggregateSensor)
            and not isinstance(e, sensor_mod.LkosKitaMailboxSensor)
        ]
        assert {e._attr_unique_id for e in aggregate} == {
            "entryA_aggregate_active_children_count",
            "entryA_aggregate_total_daily_messages",
            "entryA_aggregate_checked_in_children_count",
        }
        for e in aggregate:
            assert e._attr_device_info["identifiers"] == {("lkos_kita", "entryA_aggregate")}
        values = {e.entity_description.key: e.native_value for e in aggregate}
        assert values == {
            "active_children_count": 1,
            "total_daily_messages": 2,
            "checked_in_children_count": 1,
        }

    @pytest.mark.asyncio
    async def test_multiple_children_aggregate_across_all_of_them(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        coordinator.data = {
            "children": {
                "99": {"daily_messages": [{"m": 1}], "attendance_state": "CheckedIn"},
                "100": {"daily_messages": [{"m": 1}, {"m": 2}, {"m": 3}], "attendance_state": "CheckedOut"},
            },
        }
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        aggregate = [
            e
            for e in collected
            if isinstance(e, sensor_mod.LkosKitaAggregateSensor)
            and not isinstance(e, sensor_mod.LkosKitaMailboxSensor)
        ]
        # Exactly one set of aggregate entities, not one per child.
        assert len(aggregate) == 3
        values = {e.entity_description.key: e.native_value for e in aggregate}
        assert values == {
            "active_children_count": 2,
            "total_daily_messages": 4,
            "checked_in_children_count": 1,
        }

    @pytest.mark.asyncio
    async def test_zero_children_creates_no_aggregate_entities(self):
        coordinator = FakeCoordinatorForEntities([])
        entry = FakeEntry()
        entry.runtime_data = coordinator
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        assert collected == []

    def test_native_value_safe_before_first_refresh(self):
        """coordinator.data is None before the first successful refresh -
        must return safe defaults (0), never raise.
        """
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        coordinator.data = None
        description = sensor_mod.SensorEntityDescription(key="active_children_count", name="x")
        entity = sensor_mod.LkosKitaAggregateSensor(coordinator, description, "entryA")
        assert entity.native_value == 0
