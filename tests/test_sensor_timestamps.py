"""Timestamp parsing and HA-local day helpers of sensor.py.

Until 0.46.x this file also covered the per-child "Tagesmitteilung zuletzt"
sensor (key last_message), which was removed in 0.47.0 (see
test_tagesmitteilung_verlauf.py).
"""
import sys

sensor = sys.modules["custom_components.lkos_kita.sensor"]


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
