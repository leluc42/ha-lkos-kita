"""Tests for checkin.latest_checkout_time (today's check-out time) - invented ids only."""
import sys
from datetime import date
from zoneinfo import ZoneInfo

checkin_mod = sys.modules["custom_components.lkos_kita.checkin"]
BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 9)


def _item(end, child=99, status="CheckedOut", item_type="CheckinStatus", **extra):
    item = {
        "ItemType": item_type,
        "Status": status,
        "StartDate": "2026-12-09T08:00:00",
        "EndDate": end,
        "Recipients": [{"Id": child, "Name": "Max"}],
    }
    item.update(extra)
    return item


def _day(*items):
    return [{"Day": "2026-12-09T00:00:00", "CalendarItems": list(items)}]


def _t(items, child=99, today=TODAY, tz=BERLIN):
    return checkin_mod.latest_checkout_time(items, child, today, tz)


class TestLatestCheckoutTime:
    def test_hit_day_wrapped(self):
        assert _t(_day(_item("2026-12-09T14:18:18"))) == "14:18"

    def test_hit_flat_list(self):
        assert _t([_item("2026-12-09T15:05:00")]) == "15:05"

    def test_checked_in_ignored(self):
        assert _t(_day(_item("2026-12-09T14:00:00", status="CheckedIn"))) is None

    def test_checked_in_does_not_hide_checked_out(self):
        items = [_item("2026-12-09T17:00:00", status="CheckedIn"), _item("2026-12-09T13:10:00")]
        assert _t(_day(*items)) == "13:10"

    def test_multiple_checkouts_latest_wins(self):
        items = [_item("2026-12-09T12:00:00"), _item("2026-12-09T16:20:30"), _item("2026-12-09T14:00:00")]
        assert _t(_day(*items)) == "16:20"

    def test_other_child_ignored(self):
        assert _t(_day(_item("2026-12-09T14:00:00", child=5))) is None

    def test_multi_recipient_item(self):
        item = _item("2026-12-09T14:30:00")
        item["Recipients"] = [{"Id": 5}, {"Id": 99}]
        assert _t([item]) == "14:30"

    def test_other_day_ignored(self):
        assert _t(_day(_item("2026-12-08T14:00:00"))) is None
        assert _t(_day(_item("2026-12-10T14:00:00"))) is None

    def test_other_item_type_ignored(self):
        assert _t(_day(_item("2026-12-09T14:00:00", item_type="Diary"))) is None

    def test_missing_or_invalid_fields(self):
        no_end = _item(None)
        del no_end["EndDate"]
        no_status = _item("2026-12-09T14:00:00")
        del no_status["Status"]
        no_recipients = _item("2026-12-09T14:00:00")
        del no_recipients["Recipients"]
        for bad in (no_end, no_status, no_recipients, _item(None), _item(""), _item("kaputt"), _item(1400)):
            assert _t(_day(bad)) is None

    def test_garbage_input_fail_open(self):
        for bad in (None, {"x": [1]}, "text", 5, [None, 1, "a"]):
            assert _t(bad) is None

    def test_naive_value_is_local_wall_time(self):
        assert _t(_day(_item("2026-12-09T14:18:18"))) == "14:18"

    def test_offset_value_converted_to_zone(self):
        # 13:18 UTC is 14:18 in Berlin (winter, +01:00)
        assert _t(_day(_item("2026-12-09T13:18:18Z"))) == "14:18"
        assert _t(_day(_item("2026-12-09T14:18:18+01:00"))) == "14:18"

    def test_offset_crossing_midnight_is_other_day(self):
        # 23:30 UTC on 12-08 is already 00:30 on 12-09 in Berlin
        assert _t(_day(_item("2026-12-08T23:30:00Z"))) == "00:30"
        # 23:30 UTC on 12-09 is 00:30 on 12-10 in Berlin: not today
        assert _t(_day(_item("2026-12-09T23:30:00Z"))) is None

    def test_real_sample_fixture(self):
        import json
        import pathlib

        path = pathlib.Path(__file__).parent / "fixtures" / "real_calendar_sample_2026-12-09.json"
        raw = json.loads(path.read_text())
        recipient = next(
            r["Id"]
            for day in raw
            for it in day["CalendarItems"]
            if it.get("ItemType") == "CheckinStatus"
            for r in it["Recipients"]
        )
        assert _t(raw, child=recipient) == "14:18"
