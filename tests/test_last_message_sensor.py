"""Tests for the per-child 'Letzte Nachricht' sensor (key last_message).

The sensor reuses the SAME coordinator payload as the existing
``daily_messages`` counter sensor (no additional API call) and exposes
the chronologically newest single message:

- state = that message's text, truncated to HA's 255-character state
  limit, with the untruncated text always in the ``full_text`` attribute
- attributes = timestamp/sender/source (same field names as the existing
  ``messages`` attribute entries) + full_text/truncated
- no messages -> state None (HA: "unknown"), attributes {}

Daily reset (0.15.0): only a message whose timestamp falls on TODAY
counts - an older message (even just from yesterday) must not keep
showing as "the last message" once a new day has started. Most tests
below therefore freeze "today" via monkeypatching ``sensor.date`` (same
convention as ``_pick_todays_meal()``'s tests) to match their fixture
timestamps; :class:`TestLastMessageSensorDailyReset` covers the reset
behavior itself.

The real dailymessages payload has never been inspected with actual
entries (only state=11 i.e. a count was observed live), so the shapes
here follow the decompiled DailyMessage model and every code path must
degrade gracefully - see sensor.py's field-candidate comments.
"""
import sys

import pytest

sensor = sys.modules["custom_components.lkos_kita.sensor"]
sensor_mod = sensor


class _FakeCoordinator:
    """Minimal coordinator stand-in, just enough for the entity."""

    def __init__(self, data, children=None):
        self.data = data
        self._children = children or []

    @property
    def children(self):
        return list(self._children)


def _make_sensor(data, child=None):
    return sensor.LkosKitaLastMessageSensor(
        _FakeCoordinator(data),
        sensor.LAST_MESSAGE_DESCRIPTION,
        "user@example.com",
        "entryA",
        child=child,
    )


def _freeze_today(monkeypatch, year, month, day):
    """Make HA's local "today" (dt_util.now()) a fixed date, for deterministic tests."""
    from datetime import datetime

    dt_util = sys.modules["homeassistant.util.dt"]
    fixed = datetime(year, month, day, 12, 0, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    monkeypatch.setattr(dt_util, "now", lambda: fixed)


class _FakeEntry:
    """Just enough for sensor.py's async_setup_entry()."""

    entry_id = "entryA"
    data = {"username": "parent@example.com"}
    runtime_data = None


def _msg(date, text, user_id=1, institution_id=7):
    return {"Date": date, "Message": text, "UserId": user_id, "InstitutionId": institution_id}


class TestParseTimestamp:
    def test_iso_variants(self):
        assert sensor._parse_timestamp("2026-12-09T08:30:00") is not None
        assert sensor._parse_timestamp("2026-12-09") is not None
        assert sensor._parse_timestamp("2026-12-09 08:30:00") is not None
        assert sensor._parse_timestamp("09.12.2026 08:30") is not None

    def test_zulu_suffix_normalized_to_naive_utc(self):
        parsed = sensor._parse_timestamp("2026-12-09T08:30:00Z")
        assert parsed is not None
        assert parsed.tzinfo is None
        assert parsed.hour == 8

    def test_offset_aware_and_naive_are_comparable(self):
        aware = sensor._parse_timestamp("2026-12-09T10:30:00+02:00")
        naive = sensor._parse_timestamp("2026-12-09T08:30:00")
        assert aware == naive  # both normalized to naive UTC

    def test_unparseable_values_yield_none(self):
        assert sensor._parse_timestamp("not-a-date") is None
        assert sensor._parse_timestamp("") is None
        assert sensor._parse_timestamp(None) is None
        assert sensor._parse_timestamp(12345) is None


class TestPickNewestMessage:
    def test_empty_list_yields_none(self):
        assert sensor._pick_newest_message([]) is None

    def test_newest_timestamp_wins_regardless_of_list_order(self):
        messages = [
            {"text": "mitte", "timestamp": "2026-12-08T10:00:00"},
            {"text": "neueste", "timestamp": "2026-12-09T07:00:00"},
            {"text": "aelteste", "timestamp": "2026-12-01T23:59:00"},
        ]
        assert sensor._pick_newest_message(messages)["text"] == "neueste"
        # Reversed input must select the same message.
        assert sensor._pick_newest_message(list(reversed(messages)))["text"] == "neueste"

    def test_entries_without_timestamp_are_not_picked_over_dated_ones(self):
        messages = [
            {"text": "ohne datum"},
            {"text": "mit datum", "timestamp": "2026-12-09T07:00:00"},
        ]
        assert sensor._pick_newest_message(messages)["text"] == "mit datum"

    def test_no_parseable_timestamp_falls_back_to_first_entry(self):
        messages = [{"text": "erste"}, {"text": "zweite", "timestamp": "kaputt"}]
        assert sensor._pick_newest_message(messages)["text"] == "erste"

    def test_tie_keeps_last_tied_entry(self):
        messages = [
            {"text": "frueher in der liste", "timestamp": "2026-12-09T07:00:00"},
            {"text": "spaeter in der liste", "timestamp": "2026-12-09T07:00:00"},
        ]
        assert sensor._pick_newest_message(messages)["text"] == "spaeter in der liste"


class TestFilterMessagesForToday:
    """_filter_messages_for_today() - the 0.15.0 daily-reset filter."""

    def test_keeps_only_messages_dated_today(self):
        messages = [
            {"text": "gestern", "timestamp": "2026-12-08T10:00:00"},
            {"text": "heute", "timestamp": "2026-12-09T07:00:00"},
        ]
        result = sensor._filter_messages_for_today(messages, today=sensor.date(2026, 12, 9))
        assert [m["text"] for m in result] == ["heute"]

    def test_undated_message_is_dropped_not_guessed_current(self):
        messages = [{"text": "ohne datum"}]
        result = sensor._filter_messages_for_today(messages, today=sensor.date(2026, 12, 9))
        assert result == []

    def test_date_only_timestamp_matches(self):
        messages = [{"text": "heute", "timestamp": "2026-12-09"}]
        result = sensor._filter_messages_for_today(messages, today=sensor.date(2026, 12, 9))
        assert [m["text"] for m in result] == ["heute"]

    def test_defaults_to_real_today_when_not_overridden(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        messages = [{"text": "heute", "timestamp": "2026-12-09T07:00:00"}]
        assert sensor._filter_messages_for_today(messages) == messages


class TestLastMessageSensorState:
    def test_multiple_messages_newest_wins(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        raw = [
            _msg("2026-12-09T09:00:00", "Fruehere Mitteilung heute", user_id=1),
            _msg("2026-12-09T11:45:00", "Bitte Gummistiefel mitbringen", user_id=2),
            _msg("2026-12-09T10:00:00", "Mittlere Mitteilung heute", user_id=3),
        ]
        s = _make_sensor({"daily_messages": raw})
        assert s.native_value == "Bitte Gummistiefel mitbringen"
        attrs = s.extra_state_attributes
        assert attrs["timestamp"] == "2026-12-09T11:45:00"
        assert attrs["sender"] == "2"
        assert attrs["source"] == "7"
        assert attrs["full_text"] == "Bitte Gummistiefel mitbringen"
        assert attrs["truncated"] is False

    def test_single_message(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", "Hallo")]})
        assert s.native_value == "Hallo"

    def test_zero_messages_is_unknown(self):
        s = _make_sensor({"daily_messages": []})
        assert s.native_value is None
        assert s.extra_state_attributes == {}

    def test_missing_or_malformed_payload_is_unknown_never_crashes(self):
        for data in ({}, {"daily_messages": None}, {"daily_messages": "unexpected"}, None):
            s = _make_sensor(data)
            assert s.native_value is None
            assert s.extra_state_attributes == {}

    def test_entries_without_usable_text_yield_unknown(self, monkeypatch):
        # Mirrors DailyMessageFragment.removeEmptyDailyMessages(): an
        # empty Message yields no "text" key at all -> unknown state,
        # but the other fields are still exposed as attributes.
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [{"Message": "", "UserId": 5, "Date": "2026-12-09"}]})
        assert s.native_value is None
        assert s.extra_state_attributes == {"timestamp": "2026-12-09", "sender": "5"}

    def test_read_flag_passed_through_when_present(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        raw = [_msg("2026-12-09T08:00:00", "Gelesen?")]
        raw[0]["IsRead"] = False
        s = _make_sensor({"daily_messages": raw})
        assert s.extra_state_attributes["read"] is False

    def test_counter_sensor_remains_unchanged(self):
        """The pre-existing daily_messages sensor must keep state=count.

        Unaffected by the 0.15.0 daily-reset filter, which only applies
        to LkosKitaLastMessageSensor - no monkeypatch needed here.
        """
        raw = [_msg("2026-12-07T09:00:00", "A"), _msg("2026-12-09T09:00:00", "B")]
        coordinator = _FakeCoordinator({"daily_messages": raw})
        counter = sensor.LkosKitaSensor(
            coordinator,
            sensor.SensorEntityDescription(key="daily_messages", name="Tagesmitteilungen"),
            "user@example.com",
            "entryA",
        )
        assert counter.native_value == 2
        assert len(counter.extra_state_attributes["messages"]) == 2


class TestLastMessageSensorTruncation:
    def test_long_text_truncated_to_255_with_full_text_attribute(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        long_text = "A" * 400
        s = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", long_text)]})
        state = s.native_value
        assert len(state) == 255
        assert state == "A" * 255
        attrs = s.extra_state_attributes
        assert attrs["full_text"] == long_text
        assert len(attrs["full_text"]) == 400
        assert attrs["truncated"] is True

    def test_exactly_255_chars_is_not_flagged_truncated(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        text = "B" * 255
        s = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", text)]})
        assert s.native_value == text
        assert s.extra_state_attributes["truncated"] is False

    def test_state_never_exceeds_ha_limit(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", "x" * 5000)]})
        assert len(s.native_value) <= sensor.MAX_STATE_LENGTH


class TestLastMessageSensorDailyReset:
    """0.15.0: only a message dated TODAY may ever become the state."""

    def test_message_from_today_is_shown(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", "Heutige Nachricht")]})
        assert s.native_value == "Heutige Nachricht"

    def test_message_only_from_yesterday_is_unknown(self, monkeypatch):
        """An older message must NOT keep showing once the day has changed."""
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [_msg("2026-12-08T20:00:00", "Gestrige Nachricht")]})
        assert s.native_value is None
        assert s.extra_state_attributes == {}

    def test_message_from_several_days_ago_is_unknown(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        s = _make_sensor({"daily_messages": [_msg("2026-12-01T08:00:00", "Alte Nachricht")]})
        assert s.native_value is None

    def test_multiple_messages_today_newest_wins(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        raw = [
            _msg("2026-12-09T07:00:00", "Fruehe Nachricht heute"),
            _msg("2026-12-09T18:00:00", "Spaete Nachricht heute"),
            _msg("2026-12-09T12:00:00", "Mittagsnachricht heute"),
        ]
        s = _make_sensor({"daily_messages": raw})
        assert s.native_value == "Spaete Nachricht heute"

    def test_todays_message_wins_over_older_ones_even_if_older_is_later_in_list(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        raw = [
            _msg("2026-12-05T23:59:00", "Alte Nachricht, spaet in der Liste"),
            _msg("2026-12-09T06:00:00", "Heutige Nachricht, frueh in der Liste"),
        ]
        s = _make_sensor({"daily_messages": raw})
        assert s.native_value == "Heutige Nachricht, frueh in der Liste"

    def test_re_evaluates_across_midnight_on_next_coordinator_poll(self, monkeypatch):
        """No dedicated timer needed: re-reading native_value after the
        mocked 'today' changes (simulating the next coordinator poll
        crossing midnight) re-filters and drops yesterday's message."""
        raw = [_msg("2026-12-09T08:00:00", "Nachricht von gestern aus Sicht von morgen")]
        s = _make_sensor({"daily_messages": raw})

        _freeze_today(monkeypatch, 2026, 12, 9)
        assert s.native_value == "Nachricht von gestern aus Sicht von morgen"

        _freeze_today(monkeypatch, 2026, 12, 10)
        assert s.native_value is None


class TestLastMessageSensorMultiChild:
    """Per-child wiring: own unique_id, own device, own content."""

    def _children(self):
        return [
            {"id": 99, "institution_id": None, "name": "Max"},
            {"id": 100, "institution_id": None, "name": "Mia"},
        ]

    def _data(self):
        return {
            # Legacy/flat keys for children[0] plus the nested per-child
            # map the additional children read from.
            "daily_messages": [_msg("2026-12-09T08:00:00", "Nachricht fuer Max")],
            "children": {
                "99": {"daily_messages": [_msg("2026-12-09T08:00:00", "Nachricht fuer Max")]},
                "100": {
                    "daily_messages": [
                        _msg("2026-12-05T08:00:00", "Alte Nachricht fuer Mia"),
                        _msg("2026-12-09T19:00:00", "Neue Nachricht fuer Mia"),
                    ]
                },
            },
        }

    @pytest.mark.asyncio
    async def test_setup_creates_one_last_message_sensor_per_child(self):
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator(self._data(), self._children())
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)

        last = [e for e in collected if isinstance(e, sensor.LkosKitaLastMessageSensor)]
        assert len(last) == 2
        assert {e._attr_unique_id for e in last} == {
            "entryA_last_message",
            "entryA_100_last_message",
        }
        # Collision-free with the counter sensor's unique_ids.
        counter_ids = {
            e._attr_unique_id for e in collected if isinstance(e, sensor.LkosKitaSensor)
        }
        assert not counter_ids & {e._attr_unique_id for e in last}
        # Same devices as the other sensors of each child.
        devices = {
            frozenset(e._attr_device_info["identifiers"]) for e in last
        }
        assert devices == {
            frozenset({("lkos_kita", "entryA")}),
            frozenset({("lkos_kita", "entryA_100")}),
        }

    @pytest.mark.asyncio
    async def test_each_child_sensor_shows_its_own_newest_todays_message(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator(self._data(), self._children())
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        last = [e for e in collected if isinstance(e, sensor.LkosKitaLastMessageSensor)]
        by_child = {("legacy" if e._child is None else e._child["id"]): e for e in last}
        assert by_child["legacy"].native_value == "Nachricht fuer Max"
        # Mia's older (2026-12-05) message must be filtered out by the
        # daily reset; only her today (2026-12-09) message counts.
        assert by_child[100].native_value == "Neue Nachricht fuer Mia"
        assert by_child[100].extra_state_attributes["timestamp"] == "2026-12-09T19:00:00"

    def test_additional_child_reads_nested_payload_only(self, monkeypatch):
        _freeze_today(monkeypatch, 2026, 12, 9)
        child = {"id": 100, "institution_id": None, "name": "Mia"}
        s = _make_sensor(self._data(), child=child)
        assert s.native_value == "Neue Nachricht fuer Mia"
        # Missing nested entry for this child -> unknown, not the legacy
        # flat payload.
        s_missing = _make_sensor({"daily_messages": [_msg("2026-12-09T08:00:00", "flat")]}, child=child)
        assert s_missing.native_value is None

    def test_one_child_only_has_an_older_message_other_has_todays(self, monkeypatch):
        """Mehrkind-Fall of the daily reset: each child's own state must
        reflect only ITS OWN today-ness, independent of siblings."""
        _freeze_today(monkeypatch, 2026, 12, 9)
        data = {
            "daily_messages": [_msg("2026-12-01T08:00:00", "Alte Nachricht fuer Max")],
            "children": {
                "99": {"daily_messages": [_msg("2026-12-01T08:00:00", "Alte Nachricht fuer Max")]},
                "100": {"daily_messages": [_msg("2026-12-09T08:00:00", "Neue Nachricht fuer Mia")]},
            },
        }
        legacy = _make_sensor(data)
        mia = _make_sensor(data, child={"id": 100, "institution_id": None, "name": "Mia"})
        assert legacy.native_value is None
        assert mia.native_value == "Neue Nachricht fuer Mia"

    @pytest.mark.asyncio
    async def test_zero_children_creates_no_last_message_sensor(self):
        entry = _FakeEntry()
        entry.runtime_data = _FakeCoordinator({}, [])
        collected = []
        await sensor_mod.async_setup_entry(None, entry, collected.extend)
        assert collected == []


class TestHaLocalDayNotSystemDay:
    """Berlin 00:30 on the 10th while the system (UTC) date is still the 9th."""

    @staticmethod
    def _berlin_0030(monkeypatch, day=10):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        dt_util = sys.modules["homeassistant.util.dt"]
        fixed = datetime(2026, 12, day, 0, 30, tzinfo=ZoneInfo("Europe/Berlin"))
        monkeypatch.setattr(dt_util, "now", lambda: fixed)

    def test_pick_todays_meal_uses_ha_weekday(self, monkeypatch):
        self._berlin_0030(monkeypatch, day=11)  # Friday (index 4)
        names = sensor._WEEKDAY_FIELD_NAMES
        payload = {f"{names[4]}Lunch": "Nudeln", f"{names[3]}Lunch": "Reis"}
        assert sensor._pick_todays_meal(payload) == "Nudeln"

    def test_filter_messages_uses_ha_day(self, monkeypatch):
        self._berlin_0030(monkeypatch)
        msgs = [{"timestamp": "2026-12-10T00:10:00", "Message": "neu"}, {"timestamp": "2026-12-09T23:00:00", "Message": "alt"}]
        kept = sensor._filter_messages_for_today(msgs)
        assert [m["Message"] for m in kept] == ["neu"]
