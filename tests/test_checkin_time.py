"""Tests for checkin.py (earliest check-in time of today) - invented ids only."""
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

checkin_mod = sys.modules["custom_components.lkos_kita.checkin"]
BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 9)


def _item(start, child=99, item_type="CheckinStatus", **extra):
    item = {
        "ItemType": item_type,
        "Status": "CheckedOut",
        "StartDate": start,
        "EndDate": "2026-12-09T14:00:00",
        "Recipients": [{"Id": child, "Name": "Max"}],
    }
    item.update(extra)
    return item


def _day(*items):
    return [{"Day": "2026-12-09T00:00:00", "CalendarItems": list(items)}]


def _t(items, child=99, today=TODAY, tz=BERLIN):
    return checkin_mod.earliest_checkin_time(items, child, today, tz)


class TestEarliestCheckinTime:
    def test_hit_day_wrapped(self):
        assert _t(_day(_item("2026-12-09T08:09:52"))) == "08:09"

    def test_hit_flat_list(self):
        assert _t([_item("2026-12-09T07:05:00")]) == "07:05"

    def test_multiple_checkins_earliest_wins(self):
        items = [_item("2026-12-09T13:30:00"), _item("2026-12-09T07:45:10"), _item("2026-12-09T09:00:00")]
        assert _t(_day(*items)) == "07:45"

    def test_other_child_ignored(self):
        assert _t(_day(_item("2026-12-09T08:00:00", child=5))) is None

    def test_other_child_does_not_hide_own(self):
        items = [_item("2026-12-09T06:00:00", child=5), _item("2026-12-09T08:30:00", child=99)]
        assert _t(_day(*items)) == "08:30"

    def test_multi_recipient_item(self):
        item = _item("2026-12-09T08:30:00")
        item["Recipients"] = [{"Id": 5}, {"Id": 99}]
        assert _t([item]) == "08:30"

    def test_other_day_ignored(self):
        assert _t(_day(_item("2026-12-08T08:00:00"))) is None
        assert _t(_day(_item("2026-12-10T08:00:00"))) is None

    def test_other_item_type_ignored(self):
        assert _t(_day(_item("2026-12-09T08:00:00", item_type="SleepRegistration"))) is None

    @pytest.mark.parametrize("raw", [None, [], {}, "x", 5, [None, 1, "a"], [{"CalendarItems": None}]])
    def test_no_item_or_garbage(self, raw):
        assert _t(raw) is None

    @pytest.mark.parametrize(
        "mutate",
        [
            lambda i: i.pop("StartDate"),
            lambda i: i.update(StartDate=None),
            lambda i: i.update(StartDate="kaputt"),
            lambda i: i.update(StartDate=12345),
            lambda i: i.pop("Recipients"),
            lambda i: i.update(Recipients=None),
            lambda i: i.update(Recipients=["x", None]),
            lambda i: i.update(Recipients=[{"Name": "ohne Id"}]),
        ],
    )
    def test_missing_or_bad_fields_fail_open(self, mutate):
        item = _item("2026-12-09T08:00:00")
        mutate(item)
        assert _t([item]) is None

    def test_bad_item_does_not_hide_good_one(self):
        bad = _item("kaputt")
        assert _t([bad, _item("2026-12-09T08:20:00")]) == "08:20"

    def test_child_id_string_matches(self):
        assert _t([_item("2026-12-09T08:00:00", child="99")]) == "08:00"

    def test_naive_value_is_local_wall_time_no_offset(self):
        # naive 00:30 must stay 00:30 and stay on the same day (no UTC shift)
        assert _t([_item("2026-12-09T00:30:00")], tz=BERLIN) == "00:30"
        assert _t([_item("2026-12-09T23:50:00")], tz=BERLIN) == "23:50"

    def test_aware_value_converted_to_local_zone(self):
        # 07:15 UTC = 08:15 Berlin in December
        assert _t([_item("2026-12-09T07:15:00+00:00")], tz=BERLIN) == "08:15"
        assert _t([_item("2026-12-09T07:15:00Z")], tz=BERLIN) == "08:15"

    def test_aware_value_day_checked_in_local_zone(self):
        # 23:30 UTC on the 8th is 00:30 on the 9th in Berlin -> counts for the 9th
        assert _t([_item("2026-12-08T23:30:00Z")], tz=BERLIN) == "00:30"

    def test_works_with_datetime_today_type_error_free(self):
        assert _t([_item("2026-12-09T08:00:00")], today=datetime(2026, 12, 9, 12, 0).date()) == "08:00"
