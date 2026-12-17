"""Tests for calendar.py: item_to_calendar_event() and LkosKitaCalendar.

Response shapes are reconstructed from the decompiled APK model classes
(dk.assemble.bnet.calendar.models.typeitems.*CalendarItem, see
docs/recon/lkos-kita-api-recon-decompiled.md and calendar.py's module
docstring) - NOT verified against a live non-empty response. Tests
therefore cover plausible shapes for each recognized ItemType, mixed
lists containing MealPlan/Diary/unknown types that must be filtered out,
an empty range, and malformed/partial items - all expected to degrade
gracefully instead of raising.
"""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

calendar_mod = sys.modules["custom_components.lkos_kita.calendar"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]

_FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures"


class FakeClient:
    """Stand-in for LkosKitaApiClient, only the bits calendar.py touches."""

    def __init__(self, items=None, session_token="tok"):
        self._items = items if items is not None else []
        self.session_token = session_token
        self.calls = []

    async def get_calendar_items(self, start_date, end_date):
        self.calls.append((start_date, end_date))
        return self._items

    async def try_logon(self):
        self.session_token = "new-tok"
        return self.session_token


class FakeHass:
    class _Entries:
        def async_update_entry(self, entry, data):
            entry.data = data

    def __init__(self):
        self.config_entries = self._Entries()


class FakeEntry:
    def __init__(self):
        self.data = {}


def make_coordinator(items=None, session_token="tok"):
    coordinator = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    coordinator.hass = FakeHass()
    coordinator.config_entry = FakeEntry()
    coordinator.client = FakeClient(items=items, session_token=session_token)
    return coordinator


class TestItemToCalendarEventRecognizedTypes:
    """One plausible payload per EVENT_ITEM_TYPES entry."""

    def test_activity(self):
        item = {
            "Id": "a1",
            "ItemType": "Activity",
            "Title": "Waldtag",
            "StartDate": "2026-12-10T09:00:00",
            "EndDate": "2026-12-10T12:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Waldtag"
        assert event.uid == "a1"
        assert event.start == datetime.fromisoformat("2026-12-10T09:00:00").replace(tzinfo=timezone.utc)
        assert event.end == datetime.fromisoformat("2026-12-10T12:00:00").replace(tzinfo=timezone.utc)

    def test_invitation(self):
        item = {
            "Id": "i1",
            "ItemType": "Invitation",
            "Title": "Elternabend",
            "ContentHtml": "<p>Bitte kommen</p>",
            "StartDate": "2026-12-11T18:00:00",
            "EndDate": "2026-12-11T20:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Elternabend"
        assert event.description == "<p>Bitte kommen</p>"

    def test_playdate_with_title(self):
        item = {
            "Id": "p1",
            "ItemType": "Playdate",
            "Title": "Spieltermin Mia",
            "StartDate": "2026-12-12T14:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Spieltermin Mia"
        # No EndDate -> defaults to start + 1h
        assert event.end == datetime.fromisoformat("2026-12-12T15:00:00").replace(tzinfo=timezone.utc)

    def test_playdate_without_title_falls_back_to_host_and_invitees(self):
        item = {
            "Id": "p2",
            "ItemType": "Playdate",
            "HostChildName": "Mia",
            "InviteeChildrenNames": ["Lena", "Tom"],
            "StartDate": "2026-12-12T14:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Spieltermin: Mia + Lena, Tom"

    def test_playdate_with_only_host_no_invitees(self):
        item = {
            "Id": "p3",
            "ItemType": "Playdate",
            "HostChildName": "Mia",
            "StartDate": "2026-12-12T14:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Spieltermin: Mia"

    def test_playdate_with_nothing_falls_back_to_generic_label(self):
        item = {"Id": "p4", "ItemType": "Playdate", "StartDate": "2026-12-12T14:00:00"}
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Spieltermin"

    def test_parent_dialog(self):
        item = {
            "Id": "d1",
            "ItemType": "ParentDialog",
            "Title": "Elterngespräch",
            "StartDate": "2026-12-15T10:00:00",
            "EndDate": "2026-12-15T10:30:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Elterngespräch"

    def test_institution_holiday_without_title(self):
        item = {
            "Id": "h1",
            "ItemType": "InstitutionHoliday",
            "AdditionalInformation": "Betriebsferien",
            "StartDate": "2026-12-24T00:00:00",
            "EndDate": "2027-01-02T00:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event.summary == "Kita geschlossen"
        assert event.description == "Betriebsferien"

    def test_absence_known_type_dayoff(self):
        """Known AbsenceType ('DayOff') is translated to a German label."""
        item = {
            "Id": 1700001,
            "ItemType": "Absence",
            "ItemSubType": "Other",
            "AbsenceTypeId": 1,
            "AbsenceType": "DayOff",
            "StartDate": "2026-12-14T00:00:00",
            "EndDate": "2026-12-14T23:59:59",
            "Recipients": [{"Id": 982956, "Name": "Moritz Winter"}],
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Abwesend: Frei"
        assert event.description == "AbsenceType: DayOff"
        assert event.uid == 1700001
        assert event.start == datetime.fromisoformat("2026-12-14T00:00:00").replace(tzinfo=timezone.utc)
        assert event.end == datetime.fromisoformat("2026-12-14T23:59:59").replace(tzinfo=timezone.utc)

    def test_absence_illness_shown_fully_german_with_cause_and_comment(self):
        """Regression: 'Illness' used to fall through to the raw English
        value ('Abwesend: Illness'). Now translated to 'Krankheit', with
        the cause (Grund) appended to the title when present, and any
        Comment carried into the description alongside the raw type."""
        item = {
            "Id": 1700003,
            "ItemType": "Absence",
            "ItemSubType": "Other",
            "AbsenceTypeId": 2,
            "AbsenceType": "Illness",
            "Cause": "Durchfall",
            "Comment": "Starkes Fieber, bitte Rückruf",
            "StartDate": "2026-12-16T00:00:00",
            "EndDate": "2026-12-17T00:00:00",
            "Recipients": [{"Id": 982956, "Name": "Moritz Winter"}],
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Abwesend: Krankheit (Durchfall)"
        assert event.description == "AbsenceType: Illness\nKommentar: Starkes Fieber, bitte Rückruf"

    def test_absence_illness_without_cause_shows_plain_label(self):
        """No Cause field present -> title stays plain, no '(None)'."""
        item = {
            "Id": 1700004,
            "ItemType": "Absence",
            "AbsenceType": "Illness",
            "StartDate": "2026-12-16T00:00:00",
            "EndDate": "2026-12-17T00:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Abwesend: Krankheit"

    def test_naive_start_date_gets_localized_not_rejected(self):
        """Regression (0.23.0): the real API returns naive ISO datetime
        strings (no offset/'Z') for InstitutionHoliday/Absence items.
        Real Home Assistant's CalendarEvent rejects naive datetimes
        outright - this item must still produce a usable (timezone-aware)
        event instead of silently returning None, which is exactly what
        happened live (0 events despite non-empty raw API data) until
        _parse_dt started localizing naive results."""
        item = {
            "Id": 845218,
            "ItemType": "InstitutionHoliday",
            "ItemSubType": "Other",
            "AdditionalInformation": "Winterferien",
            "StartDate": "2027-01-03T00:00:00",
            "EndDate": None,
            "Recipients": [{"Id": 982956, "Name": "Moritz Winter"}],
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.start.tzinfo is not None
        assert event.end.tzinfo is not None

    def test_absence_unknown_type_falls_back_to_raw_value(self):
        """An AbsenceType not in the mapping table is shown verbatim,
        never hidden or replaced with a generic placeholder."""
        item = {
            "Id": 1700002,
            "ItemType": "Absence",
            "AbsenceType": "SomeFutureAbsenceTypeNotYetMapped",
            "StartDate": "2026-12-20T00:00:00",
            "EndDate": "2026-12-20T23:59:59",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Abwesend: SomeFutureAbsenceTypeNotYetMapped"
        # Unknown type: no mapping was applied, so no redundant description.
        assert event.description is None

    def test_absence_without_absence_type_falls_back_to_generic_label(self):
        item = {
            "Id": 1700003,
            "ItemType": "Absence",
            "StartDate": "2026-12-21T00:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.summary == "Abwesend"


class TestItemToCalendarEventFilteredOut:
    """ItemTypes that must NOT become calendar events."""

    @pytest.mark.parametrize(
        "item_type",
        [
            "MealPlan",
            "Diary",
            "SleepRegistration",
            "CheckinStatus",
            "HealthStatus",
            "DailyMessage",
            "SectionHeader",
            "WorkHours",
            "Generic",
            "Unknown",
            "SomeFutureTypeNotYetSeen",
        ],
    )
    def test_non_appointment_types_ignored(self, item_type):
        item = {
            "Id": "x1",
            "ItemType": item_type,
            "Title": "Should not matter",
            "StartDate": "2026-12-10T09:00:00",
        }
        assert calendar_mod.item_to_calendar_event(item) is None

    def test_not_a_dict(self):
        assert calendar_mod.item_to_calendar_event("not-a-dict") is None
        assert calendar_mod.item_to_calendar_event(None) is None
        assert calendar_mod.item_to_calendar_event(42) is None

    def test_missing_item_type(self):
        item = {"Id": "x2", "Title": "No type", "StartDate": "2026-12-10T09:00:00"}
        assert calendar_mod.item_to_calendar_event(item) is None

    def test_missing_start_date(self):
        item = {"Id": "x3", "ItemType": "Activity", "Title": "No start"}
        assert calendar_mod.item_to_calendar_event(item) is None

    def test_unparseable_start_date(self):
        item = {"Id": "x4", "ItemType": "Activity", "Title": "Bad date", "StartDate": "not-a-date"}
        assert calendar_mod.item_to_calendar_event(item) is None

    def test_end_before_start_falls_back_to_one_hour(self):
        item = {
            "Id": "x5",
            "ItemType": "Activity",
            "Title": "Backwards",
            "StartDate": "2026-12-10T09:00:00",
            "EndDate": "2026-12-10T08:00:00",
        }
        event = calendar_mod.item_to_calendar_event(item)
        assert event is not None
        assert event.end == event.start + timedelta(hours=1)


class TestLkosKitaCalendarAsyncGetEvents:
    """async_get_events(): filtering + empty range + mixed lists."""

    @pytest.mark.asyncio
    async def test_empty_range_returns_empty_list(self):
        coordinator = make_coordinator(items=[])
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 1), datetime(2026, 12, 2)
        )
        assert events == []

    @pytest.mark.asyncio
    async def test_mixed_list_filters_and_sorts(self):
        items = [
            {
                "Id": "a",
                "ItemType": "Activity",
                "Title": "Später",
                "StartDate": "2026-12-15T09:00:00",
                "EndDate": "2026-12-15T10:00:00",
            },
            {"Id": "m", "ItemType": "MealPlan", "Title": "Essensplan"},
            {
                "Id": "b",
                "ItemType": "ParentDialog",
                "Title": "Früher",
                "StartDate": "2026-12-10T09:00:00",
                "EndDate": "2026-12-10T10:00:00",
            },
            {"Id": "d", "ItemType": "Diary", "Title": "Tagesbericht"},
            {"Id": "u", "ItemType": "Unknown"},
            None,
            "garbage",
        ]
        coordinator = make_coordinator(items=items)
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 1), datetime(2026, 12, 31)
        )
        assert [e.summary for e in events] == ["Früher", "Später"]
        assert coordinator.client.calls == [("2026-12-01", "2026-12-31")]

    @pytest.mark.asyncio
    async def test_non_list_response_returns_empty(self):
        coordinator = make_coordinator(items=None)
        coordinator.client._items = {"not": "a list"}
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 1), datetime(2026, 12, 2)
        )
        assert events == []

    @pytest.mark.asyncio
    async def test_real_day_wrapper_fixture_yields_only_the_absence_event(self):
        """Regression test for the Day-wrapper bug: the live fixture for
        2026-12-09 has 6 non-appointment CalendarItems (Diary/
        CheckinStatus/HealthStatus, none in EVENT_ITEM_TYPES) plus one
        real Absence entry (AbsenceType 'DayOff', added once 'Absence'
        became a recognized event type) - so exactly 1 event is the
        CORRECT result for this fixture. This proves the day-wrapper is
        actually being unwrapped and iterated (before the Day-wrapper
        fix, ItemType was always None on every item regardless of type,
        so even the Absence entry would have produced 0 events)."""
        with open(_FIXTURE_DIR / "real_calendar_sample_2026-12-09.json", encoding="utf-8") as fh:
            raw = json.load(fh)
        coordinator = make_coordinator(items=raw)
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 9), datetime(2026, 12, 10)
        )
        assert len(events) == 1
        assert events[0].summary == "Abwesend: Frei"
        assert events[0].uid == 1700099

    @pytest.mark.asyncio
    async def test_day_wrapper_with_institution_holiday_produces_real_event(self):
        """InstitutionHoliday ('Winterferien', 23./24.12.) IS an
        EVENT_ITEM_TYPES member - once the Day-wrapper is unwrapped it
        must surface as a real CalendarEvent, which it never did before
        this fix (ItemType was always missing on the wrapper dict)."""
        raw = [
            {
                "Day": "2026-12-23T00:00:00",
                "CalendarItems": [
                    {
                        "Id": 9001,
                        "ItemType": "InstitutionHoliday",
                        "AdditionalInformation": "Winterferien",
                        "StartDate": "2026-12-23T00:00:00",
                        "EndDate": "2026-12-24T23:59:59",
                    }
                ],
                "DayIcon": "holiday",
            },
            {
                "Day": "2026-12-24T00:00:00",
                "CalendarItems": [],
                "DayIcon": "holiday",
            },
        ]
        coordinator = make_coordinator(items=raw)
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 20), datetime(2026, 12, 26)
        )
        assert len(events) == 1
        assert events[0].summary == "Kita geschlossen"
        assert events[0].description == "Winterferien"

    @pytest.mark.asyncio
    async def test_multiweek_range_week_nested_response_shape_produces_events(self):
        """ROOT CAUSE REPRODUCTION (live bug, fixed in 0.16.2).

        Live-confirmed via debug log: for a multi-week range query
        (2026-12-14..2027-01-13) the raw API response paginates by WEEK
        - a list of week-wrapper dicts, each nesting its own per-day
        wrappers under ``Days`` - one level deeper than the flat list of
        day-wrappers ``flatten_calendar_items`` originally handled. The
        raw response demonstrably contained an Absence (``DayOff``) item
        for 2026-12-14 and several InstitutionHoliday (``Winterferien``)
        items for 2026-12-23..2027-01-03 (the latter WITHOUT a
        ``Recipients`` list at all, since an institution-wide closure
        applies to every child), yet ``calendar.get_events`` returned
        zero events for exactly this range before the fix.

        Before the fix this asserted ``len(events) == 0`` (the live bug);
        after the fix it must find both the Absence and the
        InstitutionHoliday event.
        """
        raw = [
            {
                "WeekStart": "2026-12-14T00:00:00",
                "Days": [
                    {
                        "Day": "2026-12-14T00:00:00",
                        "CalendarItems": [
                            {
                                "Id": 1700099,
                                "ItemType": "Absence",
                                "AbsenceType": "DayOff",
                                "StartDate": "2026-12-14T00:00:00",
                                "EndDate": "2026-12-14T23:59:59",
                                "Recipients": [
                                    {"Id": 982956, "Name": "Moritz Winter"}
                                ],
                            }
                        ],
                    },
                ],
            },
            {
                "WeekStart": "2026-12-21T00:00:00",
                "Days": [
                    {
                        "Day": "2026-12-23T00:00:00",
                        "CalendarItems": [
                            {
                                "Id": "holiday-winterferien",
                                "ItemType": "InstitutionHoliday",
                                "AdditionalInformation": "Winterferien",
                                "StartDate": "2026-12-23T00:00:00",
                                "EndDate": "2027-01-03T23:59:59",
                                # Deliberately no "Recipients" - applies
                                # to every child of the institution.
                            }
                        ],
                    },
                ],
            },
        ]
        coordinator = make_coordinator(items=raw)
        # Legacy entity with a resolved child name - exercises the
        # Recipients filter path (not just the child_name=None bypass).
        entity = calendar_mod.LkosKitaCalendar(
            coordinator, "user@example.com", "entry1", legacy_child_name="Moritz Winter"
        )
        events = await entity.async_get_events(
            coordinator.hass, datetime(2026, 12, 14), datetime(2027, 1, 13)
        )
        assert len(events) == 2
        summaries = {e.summary for e in events}
        assert "Abwesend: Frei" in summaries
        assert "Kita geschlossen" in summaries

    @pytest.mark.asyncio
    async def test_absence_multichild_filtered_by_recipient(self):
        """An Absence item for one child must not show up on a sibling's
        calendar entity (per-child filtering via Recipients, same
        mechanism as the existing _event_matches_child() tests)."""
        items = [
            {
                "Id": 1700010,
                "ItemType": "Absence",
                "AbsenceType": "DayOff",
                "StartDate": "2026-12-14T00:00:00",
                "EndDate": "2026-12-14T23:59:59",
                "Recipients": [{"Id": 1, "Name": "Max"}],
            },
            {
                "Id": 1700011,
                "ItemType": "Absence",
                "AbsenceType": "DayOff",
                "StartDate": "2026-12-15T00:00:00",
                "EndDate": "2026-12-15T23:59:59",
                "Recipients": [{"Id": 2, "Name": "Mia"}],
            },
        ]
        coordinator = make_coordinator(items=items)

        entity_max = calendar_mod.LkosKitaCalendar(
            coordinator, "parent@example.com", "entry1", child={"id": 1, "name": "Max"}
        )
        entity_mia = calendar_mod.LkosKitaCalendar(
            coordinator, "parent@example.com", "entry1", child={"id": 2, "name": "Mia"}
        )

        events_max = await entity_max.async_get_events(
            coordinator.hass, datetime(2026, 12, 1), datetime(2026, 12, 31)
        )
        events_mia = await entity_mia.async_get_events(
            coordinator.hass, datetime(2026, 12, 1), datetime(2026, 12, 31)
        )

        assert [e.uid for e in events_max] == [1700010]
        assert [e.uid for e in events_mia] == [1700011]
        assert events_max[0].summary == "Abwesend: Frei"
        assert events_mia[0].summary == "Abwesend: Frei"

    @pytest.mark.asyncio
    async def test_event_property_defaults_to_none_before_update(self):
        coordinator = make_coordinator(items=[])
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        assert entity.event is None

    @pytest.mark.asyncio
    async def test_async_update_sets_next_upcoming_event(self):
        future = datetime.now() + timedelta(days=2)
        past = datetime.now() - timedelta(days=2)
        items = [
            {
                "Id": "past",
                "ItemType": "Activity",
                "Title": "Vorbei",
                "StartDate": past.isoformat(),
                "EndDate": (past + timedelta(hours=1)).isoformat(),
            },
            {
                "Id": "future",
                "ItemType": "Activity",
                "Title": "Kommt noch",
                "StartDate": future.isoformat(),
                "EndDate": (future + timedelta(hours=1)).isoformat(),
            },
        ]
        coordinator = make_coordinator(items=items)
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        await entity.async_update()
        assert entity.event is not None
        assert entity.event.summary == "Kommt noch"

    @pytest.mark.asyncio
    async def test_async_update_uses_ha_now_not_system_clock(self, monkeypatch):
        from zoneinfo import ZoneInfo

        dt_util = sys.modules["homeassistant.util.dt"]
        fixed = datetime(2020, 6, 1, 0, 30, tzinfo=ZoneInfo("Europe/Berlin"))
        monkeypatch.setattr(dt_util, "now", lambda: fixed)
        ev = fixed + timedelta(hours=3)
        items = [
            {
                "Id": "x",
                "ItemType": "Activity",
                "Title": "Nach HA-Jetzt",
                "StartDate": ev.replace(tzinfo=None).isoformat(),
                "EndDate": (ev + timedelta(hours=1)).replace(tzinfo=None).isoformat(),
            }
        ]
        coordinator = make_coordinator(items=items)
        entity = calendar_mod.LkosKitaCalendar(coordinator, "user@example.com", "entry1")
        await entity.async_update()
        assert entity.event is not None
        assert entity.event.summary == "Nach HA-Jetzt"


class TestAsyncFetchCalendarRange:
    """LkosKitaCoordinator.async_fetch_calendar_range() reuses auth logic."""

    @pytest.mark.asyncio
    async def test_returns_items_when_already_logged_in(self):
        coordinator = make_coordinator(items=[{"Id": "1"}], session_token="tok")
        result = await coordinator.async_fetch_calendar_range("2026-12-01", "2026-12-02")
        assert result == [{"Id": "1"}]
        assert coordinator.client.calls == [("2026-12-01", "2026-12-02")]

    @pytest.mark.asyncio
    async def test_logs_in_first_if_no_session_token(self):
        coordinator = make_coordinator(items=[{"Id": "1"}], session_token=None)
        result = await coordinator.async_fetch_calendar_range("2026-12-01", "2026-12-02")
        assert result == [{"Id": "1"}]
        assert coordinator.client.session_token == "new-tok"


# ---------------------------------------------------------------------
# calendar.py async_setup_entry(): legacy device name uses child name
# ---------------------------------------------------------------------


class FakeCoordinatorForEntities:
    """Just enough for calendar.py's async_setup_entry()."""

    def __init__(self, children, hass=None):
        self._children_list = children
        self.hass = hass

    @property
    def children(self):
        return list(self._children_list)


class FakeSetupEntry:
    def __init__(self, username="user@example.com", entry_id="entryA"):
        self.runtime_data = None
        self.entry_id = entry_id
        self.data = {"username": username}


def _child(id_, name):
    return {"id": id_, "institution_id": None, "name": name}


class TestCalendarSetupEntryDeviceName:
    @pytest.mark.asyncio
    async def test_legacy_device_name_is_child_name_when_known(self):
        """Fix regression: the legacy/first-child calendar device must
        show the CHILD's name (not the username) once it is known.
        """
        coordinator = FakeCoordinatorForEntities([_child(99, "Max")])
        entry = FakeSetupEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        assert len(collected) == 1
        assert collected[0]._attr_device_info["name"] == "Max"
        assert collected[0]._attr_device_info["identifiers"] == {("lkos_kita", "entryA")}

    @pytest.mark.asyncio
    async def test_legacy_device_name_falls_back_to_username_if_no_child_name(self):
        coordinator = FakeCoordinatorForEntities([_child(99, None)])
        entry = FakeSetupEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        assert collected[0]._attr_device_info["name"] == "parent@example.com"

    @pytest.mark.asyncio
    async def test_additional_child_device_name_is_child_name_only(self):
        coordinator = FakeCoordinatorForEntities([_child(99, "Max"), _child(100, "Mia")])
        entry = FakeSetupEntry(username="parent@example.com")
        entry.runtime_data = coordinator
        collected = []
        await calendar_mod.async_setup_entry(None, entry, collected.extend)
        names = {e._attr_device_info["name"] for e in collected}
        assert names == {"Max", "Mia"}
