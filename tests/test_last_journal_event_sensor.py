"""Tests for the per-child 'Letztes Tagesjournal-Ereignis' sensor.

Reuses the SAME coordinator payload as the existing ``daily_journal``
counter sensor (``journal``, produced by api.py's
``extract_journal_events()``) - no additional API call - and exposes the
chronologically newest single event:

- state = short readable German summary ("Frühstück - gut",
  "Wickeln (Stuhlgang)"), truncated to HA's 255-character state limit
- attributes = that event's normalized fields with exactly the key names
  the ``events`` attribute entries already use (item_type/status_type/
  quality/info/comment/time/start/...) + summary/truncated
- no events -> state None (HA: "unknown"), attributes {}

The HealthStatus field names/values used here are LIVE-VERIFIED against
tests/fixtures/real_calendar_sample_2026-12-09.json (StatusType
MealTime/DiaperChange, TimeOfStatus "09:06:44" time-only, Quality
"Good", TypeSpecificInformation Breakfast/Lunch/Stool, StartDate full
ISO). SleepRegistration shapes have never been observed live and stay
best-effort.
"""
import json
import sys
from pathlib import Path

import pytest

sensor = sys.modules["custom_components.lkos_kita.sensor"]
api_mod = sys.modules["custom_components.lkos_kita.api"]

FIXTURE = Path(__file__).parent / "fixtures" / "real_calendar_sample_2026-12-09.json"


class _FakeCoordinator:
    def __init__(self, data, children=None):
        self.data = data
        self._children = children or []

    @property
    def children(self):
        return list(self._children)


class _FakeEntry:
    entry_id = "entryA"
    data = {"username": "parent@example.com"}
    runtime_data = None


def _make_sensor(data, child=None):
    return sensor.LkosKitaLastJournalEventSensor(
        _FakeCoordinator(data),
        sensor.LAST_JOURNAL_EVENT_DESCRIPTION,
        "user@example.com",
        "entryA",
        child=child,
    )


def _event(time_, status_type, info=None, quality=None, comment=None, start=None):
    event = {
        "item_type": "HealthStatus",
        "id": f"id-{time_}",
        "start": start if start is not None else f"2026-12-09T{time_}",
        "end": None,
        "status_type": status_type,
        "time": time_,
    }
    if info:
        event["info"] = info
    if quality:
        event["quality"] = quality
    if comment:
        event["comment"] = comment
    return event


class TestParseTimeOfDay:
    def test_live_shape_hhmmss(self):
        assert sensor._parse_time_of_day("09:06:44") == (9, 6, 44)

    def test_hhmm_pads_seconds(self):
        assert sensor._parse_time_of_day("09:06") == (9, 6, 0)

    def test_invalid_values_yield_none(self):
        for value in ("", "   ", "abc", "25:00:00", "09:70:00", "09", "09:06:44:12", None, 906):
            assert sensor._parse_time_of_day(value) is None


class TestSummarizeJournalEvent:
    def test_mealtime_uses_specific_meal_label(self):
        event = _event("09:06:44", "MealTime", info="Breakfast", quality="Good")
        assert sensor._summarize_journal_event(event) == "Frühstück - gut"

    def test_lunch(self):
        event = _event("11:13:23", "MealTime", info="Lunch", quality="Good")
        assert sensor._summarize_journal_event(event) == "Mittagessen - gut"

    def test_diaper_change_with_type_specific_info(self):
        event = _event("09:50:57", "DiaperChange", info="Stool")
        assert sensor._summarize_journal_event(event) == "Wickeln (Stuhlgang)"

    def test_comment_is_appended(self):
        event = _event("12:00:00", "GeneralComment", comment="Hat viel gelacht")
        assert sensor._summarize_journal_event(event) == "Kommentar: Hat viel gelacht"

    def test_unknown_status_type_shown_verbatim(self):
        event = _event("12:00:00", "SomeNewType", quality="Weird")
        assert sensor._summarize_journal_event(event) == "SomeNewType - Weird"

    def test_sleep_registration_best_effort(self):
        event = {"item_type": "SleepRegistration", "sleep_status": "Sleeping"}
        assert sensor._summarize_journal_event(event) == "Schlafen (schläft)"

    def test_falls_back_to_item_type(self):
        assert sensor._summarize_journal_event({"item_type": "HealthStatus"}) == "HealthStatus"

    def test_no_usable_field_yields_none(self):
        assert sensor._summarize_journal_event({}) is None
        assert sensor._summarize_journal_event({"id": "x", "item_type": None}) is None


class TestPickNewestJournalEvent:
    def test_empty_list_yields_none(self):
        assert sensor._pick_newest_journal_event([]) is None

    def test_newest_start_timestamp_wins_regardless_of_order(self):
        events = [
            _event("09:06:44", "MealTime", info="Breakfast"),
            _event("12:02:45", "DiaperChange", info="Stool"),
            _event("11:13:23", "MealTime", info="Lunch"),
        ]
        assert sensor._pick_newest_journal_event(events)["time"] == "12:02:45"
        assert sensor._pick_newest_journal_event(list(reversed(events)))["time"] == "12:02:45"

    def test_falls_back_to_time_of_status_when_start_missing(self):
        events = [
            {"item_type": "HealthStatus", "status_type": "MealTime", "time": "08:00:00"},
            {"item_type": "HealthStatus", "status_type": "DiaperChange", "time": "15:30:00"},
        ]
        assert sensor._pick_newest_journal_event(events)["time"] == "15:30:00"

    def test_falls_back_to_last_entry_without_any_timing(self):
        events = [{"item_type": "HealthStatus", "id": "a"}, {"item_type": "HealthStatus", "id": "b"}]
        assert sensor._pick_newest_journal_event(events)["id"] == "b"

    def test_tie_keeps_last_tied_entry(self):
        events = [
            _event("09:00:00", "MealTime", info="Breakfast"),
            _event("09:00:00", "DiaperChange", info="Stool"),
        ]
        assert sensor._pick_newest_journal_event(events)["status_type"] == "DiaperChange"


class TestLastJournalEventSensorState:
    def test_multiple_events_newest_wins(self):
        events = [
            _event("09:06:44", "MealTime", info="Breakfast", quality="Good"),
            _event("12:02:45", "DiaperChange", info="Stool", quality="Good"),
            _event("11:13:23", "MealTime", info="Lunch", quality="Good"),
        ]
        s = _make_sensor({"journal": events})
        assert s.native_value == "Wickeln (Stuhlgang) - gut"
        attrs = s.extra_state_attributes
        assert attrs["status_type"] == "DiaperChange"
        assert attrs["time"] == "12:02:45"
        assert attrs["start"] == "2026-12-09T12:02:45"
        assert attrs["quality"] == "Good"
        assert attrs["info"] == "Stool"
        assert attrs["item_type"] == "HealthStatus"
        assert attrs["summary"] == "Wickeln (Stuhlgang) - gut"
        assert attrs["truncated"] is False
        # None-valued keys (e.g. "end") are dropped from the attributes.
        assert "end" not in attrs

    def test_zero_events_is_unknown(self):
        s = _make_sensor({"journal": []})
        assert s.native_value is None
        assert s.extra_state_attributes == {}

    def test_missing_or_malformed_payload_is_unknown_never_crashes(self):
        for data in ({}, {"journal": None}, {"journal": "unexpected"}, {"journal": ["nope", 3]}, None):
            s = _make_sensor(data)
            assert s.native_value is None
            assert s.extra_state_attributes == {}

    def test_long_comment_truncated_with_full_summary_attribute(self):
        event = _event("12:00:00", "GeneralComment", comment="Z" * 400)
        s = _make_sensor({"journal": [event]})
        assert len(s.native_value) == sensor.MAX_STATE_LENGTH
        attrs = s.extra_state_attributes
        assert len(attrs["summary"]) > sensor.MAX_STATE_LENGTH
        assert attrs["truncated"] is True

    def test_counter_sensor_remains_unchanged(self):
        """The pre-existing daily_journal sensor keeps state=count."""
        events = [_event("09:06:44", "MealTime", info="Breakfast"), _event("12:02:45", "DiaperChange")]
        coordinator = _FakeCoordinator({"journal": events})
        counter = sensor.LkosKitaSensor(
            coordinator,
            sensor.SensorEntityDescription(key="daily_journal", name="Tagesjournal"),
            "user@example.com",
            "entryA",
        )
        assert counter.native_value == 2
        assert counter.extra_state_attributes["events"] == events


class TestLastJournalEventWithRealFixture:
    """End-to-end against the live-captured calendar response."""

    def test_newest_real_event_is_the_1202_diaper_change(self):
        raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        events = api_mod.LkosKitaApiClient.extract_journal_events(raw)
        assert len(events) == 4  # 4 HealthStatus items in the sample
        s = _make_sensor({"journal": events})
        assert s.native_value == "Wickeln (Stuhlgang) - gut"
        attrs = s.extra_state_attributes
        assert attrs["time"] == "12:02:45"
        assert attrs["status_type"] == "DiaperChange"


class TestLastJournalEventMultiChild:
    def _children(self):
        return [
            {"id": 99, "institution_id": None, "name": "Max"},
            {"id": 100, "institution_id": None, "name": "Mia"},
        ]

    def _data(self):
        max_events = [_event("09:06:44", "MealTime", info="Breakfast", quality="Good")]
        mia_events = [
            _event("08:00:00", "MealTime", info="Breakfast", quality="Good"),
            _event("13:45:00", "NapTime", quality="Good"),
        ]
        return {
            "journal": max_events,
            "children": {
                "99": {"journal": max_events},
                "100": {"journal": mia_events},
            },
        }

    @pytest.mark.asyncio
    async def test_setup_creates_one_sensor_per_child_with_own_device(self):
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator(self._data(), self._children())
        collected = []
        await sensor.async_setup_entry(None, entry, collected.extend)

        journal_entities = [
            e for e in collected if isinstance(e, sensor.LkosKitaLastJournalEventSensor)
        ]
        assert len(journal_entities) == 2
        assert {e._attr_unique_id for e in journal_entities} == {
            "entryA_last_journal_event",
            "entryA_100_last_journal_event",
        }
        # Collision-free with every other entity's unique_id.
        other_ids = [
            e._attr_unique_id for e in collected if e not in journal_entities
        ]
        assert not set(other_ids) & {e._attr_unique_id for e in journal_entities}
        assert {
            frozenset(e._attr_device_info["identifiers"]) for e in journal_entities
        } == {
            frozenset({("lkos_kita", "99_tagesbericht")}),
            frozenset({("lkos_kita", "100_tagesbericht")}),
        }

    @pytest.mark.asyncio
    async def test_each_child_shows_its_own_newest_event(self):
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator(self._data(), self._children())
        collected = []
        await sensor.async_setup_entry(None, entry, collected.extend)
        journal_entities = [
            e for e in collected if isinstance(e, sensor.LkosKitaLastJournalEventSensor)
        ]
        by_child = {
            ("legacy" if e._child is None else e._child["id"]): e for e in journal_entities
        }
        assert by_child["legacy"].native_value == "Frühstück - gut"
        assert by_child[100].native_value == "Schlafen - gut"
        assert by_child[100].extra_state_attributes["time"] == "13:45:00"

    def test_additional_child_reads_nested_payload_only(self):
        child = {"id": 100, "institution_id": None, "name": "Mia"}
        assert _make_sensor(self._data(), child=child).native_value == "Schlafen - gut"
        # No nested entry for this child -> unknown, not the legacy flat payload.
        flat_only = {"journal": [_event("09:06:44", "MealTime", info="Breakfast")]}
        assert _make_sensor(flat_only, child=child).native_value is None

    @pytest.mark.asyncio
    async def test_zero_children_creates_no_entities(self):
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator({}, [])
        collected = []
        await sensor.async_setup_entry(None, entry, collected.extend)
        assert collected == []
