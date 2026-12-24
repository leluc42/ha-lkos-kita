"""0.47.0: Untergeraet "Tagesmitteilung", Sensor "Verlauf", last_message entfaellt.

Alle Namen, Ids und Texte sind erfunden ("Max Muster", "Mia Muster"),
getestet wird nur gegen die handgebauten Mocks aus conftest.
"""
import inspect
import json
import logging
import pathlib
import sys

from tests.conftest import set_parent_id
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
cm_mod = sys.modules["custom_components.lkos_kita.checkin_message"]
init_mod = sys.modules["custom_components.lkos_kita.__init__"]
core_mod = sys.modules["homeassistant.core"]
er_mod = sys.modules["homeassistant.helpers.entity_registry"]
dt_util = sys.modules["homeassistant.util.dt"]

DOMAIN = "lkos_kita"
BASE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "lkos_kita"
BERLIN = ZoneInfo("Europe/Berlin")
MAX = {"id": 99, "institution_id": None, "name": "Max Muster"}
MIA = {"id": 100, "institution_id": None, "name": "Mia Muster"}


@pytest.fixture(autouse=True)
def _berlin(monkeypatch):
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", BERLIN)
    fixed = datetime(2026, 12, 22, 8, 0, tzinfo=BERLIN)
    monkeypatch.setattr(dt_util, "now", lambda: fixed)


def _msg(day, text, user_id=4711, institution_id=815):
    return {"Date": f"2026-12-{day:02d}T00:00:00", "Message": text, "UserId": user_id, "InstitutionId": institution_id}


class _Coord:
    def __init__(self, data, children=None):
        self.data = data
        self._children = children or []

    @property
    def children(self):
        return list(self._children)


def _desc():
    return next(d for d in sensor_mod.SENSOR_DESCRIPTIONS if d.key == "daily_messages")


def _verlauf(raw, child=None):
    data = {"daily_messages": raw}
    if child:
        data = {"children": {str(child["id"]): {"daily_messages": raw}}}
    return sensor_mod.LkosKitaSensor(_Coord(data), _desc(), "user", "entryA", child=child)


# ------------------------------------------------------------ pure helpers


class TestHistoryHelper:
    def test_newest_first_and_limited_to_five(self):
        raw = [_msg(d, f"Nachricht {d}") for d in (10, 14, 11, 13, 12, 15, 9)]
        items = cm_mod.daily_message_history(raw)
        assert [i["date"] for i in items] == [
            "2026-12-15", "2026-12-14", "2026-12-13", "2026-12-12", "2026-12-11",
        ]
        assert items[0] == {"date": "2026-12-15", "text": "Nachricht 15"}

    def test_keys_case_insensitive_and_entries_without_text_skipped(self):
        raw = [{"date": "2026-12-03T00:00:00", "message": "klein"}, {"Date": "2026-12-04T00:00:00"}, "x"]
        assert cm_mod.daily_message_history(raw) == [{"date": "2026-12-03", "text": "klein"}]

    def test_undated_entries_after_dated(self):
        raw = [{"Message": "ohne Datum"}, _msg(5, "mit Datum")]
        items = cm_mod.daily_message_history(raw)
        assert items == [{"date": "2026-12-05", "text": "mit Datum"}, {"date": None, "text": "ohne Datum"}]

    def test_not_a_list_is_empty(self):
        assert cm_mod.daily_message_history(None) == []
        assert cm_mod.daily_message_history({"Message": "x"}) == []

    def test_format_ddmm_with_separator(self):
        items = [{"date": "2026-12-15", "text": "Heute kommt Oma"}, {"date": "2026-12-03", "text": "Bitte Mütze"}]
        assert cm_mod.format_message_history(items) == "15.12. Heute kommt Oma · 03.12. Bitte Mütze"

    def test_format_line_breaks_become_spaces(self):
        items = [{"date": "2026-12-15", "text": "Zeile eins\nZeile zwei\r\nZeile drei"}]
        assert cm_mod.format_message_history(items) == "15.12. Zeile eins Zeile zwei Zeile drei"

    def test_format_undated_without_prefix(self):
        assert cm_mod.format_message_history([{"date": None, "text": "nur Text"}]) == "nur Text"

    def test_format_truncates_to_255_with_ellipsis(self):
        items = [{"date": "2026-12-15", "text": "a" * 400}]
        out = cm_mod.format_message_history(items)
        assert len(out) == 255
        assert out.endswith("…")
        assert out[:-1] == ("15.12. " + "a" * 400)[:254]

    def test_format_exactly_255_not_truncated(self):
        text = "b" * (255 - len("15.12. "))
        out = cm_mod.format_message_history([{"date": "2026-12-15", "text": text}])
        assert len(out) == 255 and not out.endswith("…")

    def test_format_empty_is_keine(self):
        assert cm_mod.format_message_history([]) == "keine"


# ------------------------------------------------------------ Verlauf sensor


class TestVerlaufSensor:
    def test_state_is_readable_history(self):
        raw = [_msg(d, f"Text {d}") for d in range(1, 8)]
        assert _verlauf(raw).native_value == "07.12. Text 7 · 06.12. Text 6 · 05.12. Text 5 · 04.12. Text 4 · 03.12. Text 3"

    def test_attributes_items_and_count_without_sender_source(self):
        raw = [_msg(d, f"Text {d}") for d in range(1, 8)]
        attrs = _verlauf(raw).extra_state_attributes
        assert set(attrs) == {"items", "count"}
        assert attrs["count"] == 7
        assert len(attrs["items"]) == 5
        assert attrs["items"][0] == {"date": "2026-12-07", "text": "Text 7"}
        flat = json.dumps(attrs)
        assert "4711" not in flat and "815" not in flat
        assert "sender" not in flat and "source" not in flat

    def test_item_text_is_full_not_truncated(self):
        long = "Zeile\n" + "c" * 400
        attrs = _verlauf([_msg(20, long)]).extra_state_attributes
        assert attrs["items"][0]["text"] == long
        assert len(_verlauf([_msg(20, long)]).native_value) == 255

    @pytest.mark.parametrize("raw", [[], None, "kaputt"])
    def test_without_messages_keine(self, raw):
        s = _verlauf(raw)
        assert s.native_value == "keine"
        assert s.extra_state_attributes == {"items": [], "count": 0}

    def test_no_coordinator_data(self):
        s = sensor_mod.LkosKitaSensor(_Coord(None), _desc(), "user", "entryA")
        assert s.native_value == "keine"

    def test_multichild_reads_own_payload(self):
        data = {
            "daily_messages": [_msg(1, "von Max")],
            "children": {"100": {"daily_messages": [_msg(2, "von Mia"), _msg(3, "nochmal Mia")]}},
        }
        legacy = sensor_mod.LkosKitaSensor(_Coord(data), _desc(), "user", "entryA")
        other = sensor_mod.LkosKitaSensor(_Coord(data), _desc(), "user", "entryA", child=MIA)
        assert legacy.native_value == "01.12. von Max"
        assert other.native_value == "03.12. nochmal Mia · 02.12. von Mia"
        assert other.extra_state_attributes["count"] == 2
        assert legacy._attr_unique_id == "entryA_daily_messages"
        assert other._attr_unique_id == "entryA_100_daily_messages"

    def test_description_name_icon_translation(self):
        d = _desc()
        assert d.name == "Verlauf"
        assert d.translation_key == "daily_messages"
        assert d.icon == "mdi:message-text-clock"

    def test_aggregate_total_stays_counter(self):
        desc = next(d for d in sensor_mod.AGGREGATE_SENSOR_DESCRIPTIONS if d.key == "total_daily_messages")
        assert desc.name == "Gesamt Tagesmitteilungen (alle Kinder)"
        assert const_mod.ENTITY_GROUPS.get("total_daily_messages") is None


# ------------------------------------------------------------ group / device


class TestGroup:
    def test_group_identifier_unchanged_name_tagesmitteilung(self):
        assert const_mod.GROUP_CHECKIN_NACHRICHT == "checkin_nachricht"
        assert const_mod.DEVICE_GROUP_NAMES["checkin_nachricht"] == "Tagesmitteilung"

    def test_group_members(self):
        members = {k for k, g in const_mod.ENTITY_GROUPS.items() if g == "checkin_nachricht"}
        assert members == {
            "checkin_message_today", "daily_messages", "checkin_message_text",
            "checkin_message_datum", "checkin_message_dry_run_senden",
        }
        assert "last_message" not in const_mod.ENTITY_GROUPS

    def test_child_device_info_name(self):
        hass = set_parent_id("entryA", "entryA_7", "parent7")
        info = entity_mod.group_device_info("entryA", "user", "checkin_nachricht", child={"id": 7, "name": "Zoe Test"}, hass=hass)
        assert info.identifiers == {(DOMAIN, "7_checkin_nachricht")}
        assert info.name == "Tagesmitteilung"

    def test_fallback_name(self, monkeypatch):
        monkeypatch.setattr(entity_mod, "ChildDeviceInfo", None)
        info = entity_mod.group_device_info("entryA", "user", "checkin_nachricht", child={"id": 8, "name": "Zoe Test"})
        assert info["name"] == "Zoe Test Tagesmitteilung"
        assert info["identifiers"] == {(DOMAIN, "8_checkin_nachricht")}

    def test_verlauf_on_tagesmitteilung_device(self):
        coord = _Coord({})
        coord.hass = set_parent_id("entryA", "entryA", "parentL")
        s = sensor_mod.LkosKitaSensor(
            coord, _desc(), "user", "entryA", legacy_child_name="Max Muster", legacy_child_id=99
        )
        assert s._attr_device_info.identifiers == {(DOMAIN, "99_checkin_nachricht")}
        assert s._attr_device_info.name == "Tagesmitteilung"

    def test_entity_names_in_group(self):
        for fname in ("strings.json", "translations/de.json"):
            ent = json.loads((BASE / fname).read_text(encoding="utf-8"))["entity"]
            assert ent["sensor"]["checkin_message_today"]["name"] == "Heute"
            assert ent["sensor"]["daily_messages"]["name"] == "Verlauf"
            assert ent["text"]["checkin_message_text"]["name"] == "Text"
            assert ent["date"]["checkin_message_datum"]["name"] == "Datum"
            assert ent["button"]["checkin_message_dry_run_senden"]["name"] == "Melden"
        en = json.loads((BASE / "translations/en.json").read_text(encoding="utf-8"))["entity"]
        assert en["sensor"]["daily_messages"]["name"] == "History"
        assert en["sensor"]["checkin_message_today"]["name"] == "Today"

    def test_translation_keys_consistent(self):
        def keys(d, prefix=""):
            out = set()
            for k, v in d.items():
                out |= keys(v, f"{prefix}{k}.") if isinstance(v, dict) else {prefix + k}
            return out

        files = [json.loads((BASE / f).read_text(encoding="utf-8")) for f in ("strings.json", "translations/de.json", "translations/en.json")]
        assert keys(files[0]) == keys(files[1]) == keys(files[2])
        assert "last_message" not in json.dumps(files[0]["entity"]["sensor"]).replace("messenger_last_message", "")


# ------------------------------------------------------------ last_message removed


class TestLastMessageGone:
    def test_no_description_or_class(self):
        assert not hasattr(sensor_mod, "LAST_MESSAGE_DESCRIPTION")
        assert not hasattr(sensor_mod, "LkosKitaLastMessageSensor")
        keys = {d.key for _c, d in sensor_mod._EXTRA_PER_CHILD_ENTITIES}
        assert "last_message" not in keys
        assert "messenger_last_message" in keys

    @pytest.mark.asyncio
    async def test_setup_creates_no_last_message(self):
        hass = core_mod.HomeAssistant()

        class Entry:
            entry_id = "entryA"
            data = {"username": "user"}
            runtime_data = _Coord({}, [MAX, MIA])

        out = []
        await sensor_mod.async_setup_entry(hass, Entry(), out.extend)
        uids = {e._attr_unique_id for e in out}
        assert not any(u.endswith("_last_message") and "messenger" not in u for u in uids)
        assert {"entryA_daily_messages", "entryA_100_daily_messages"} <= uids


class _Entry:
    def __init__(self, children):
        self.entry_id = "entryA"
        self.data = {"username": "user"}
        self.runtime_data = _Coord({}, children)


def _registry(hass, entries):
    reg = er_mod.FakeEntityRegistry()
    for (domain, platform, uid), entity_id in entries.items():
        reg.add(domain, platform, uid, entity_id, config_entry_id="entryA")
    hass.entity_registry = reg
    return reg


KEEP = {
    ("sensor", DOMAIN, "entryA_daily_messages"): "sensor.max_muster_tagesmitteilungen",
    ("sensor", DOMAIN, "entryA_messenger_last_message"): "sensor.max_muster_nachrichten_messenger_letzte_nachricht",
    ("sensor", DOMAIN, "entryA_checkin_message_today"): "sensor.max_muster_check_in_nachricht_heute",
    ("sensor", DOMAIN, "entryA_100_daily_messages"): "sensor.mia_muster_tagesmitteilungen",
    ("sensor", DOMAIN, "entryA_aggregate_total_daily_messages"): "sensor.konto_gesamt_tagesmitteilungen",
    ("text", DOMAIN, "entryA_last_message"): "text.fremde_plattform",
    ("sensor", "andere_integration", "entryA_last_message"): "sensor.fremd",
}


class TestRegistryCleanup:
    def test_removes_only_last_message_per_child(self, caplog):
        hass = core_mod.HomeAssistant()
        reg = _registry(
            hass,
            {
                **KEEP,
                ("sensor", DOMAIN, "entryA_last_message"): "sensor.max_muster_nachrichten_tagesmitteilung_zuletzt",
                ("sensor", DOMAIN, "entryA_100_last_message"): "sensor.mia_muster_letzte_nachricht",
            },
        )
        with caplog.at_level(logging.INFO):
            removed = entity_mod.async_remove_last_message_sensors(hass, _Entry([MAX, MIA]))
        assert sorted(removed) == [
            "sensor.max_muster_nachrichten_tagesmitteilung_zuletzt",
            "sensor.mia_muster_letzte_nachricht",
        ]
        assert set(reg.entity_ids()) == set(KEEP.values())
        assert "sensor.mia_muster_letzte_nachricht" in caplog.text

    def test_idempotent(self):
        hass = core_mod.HomeAssistant()
        reg = _registry(hass, {("sensor", DOMAIN, "entryA_last_message"): "sensor.max_letzte"})
        assert entity_mod.async_remove_last_message_sensors(hass, _Entry([MAX])) == ["sensor.max_letzte"]
        assert entity_mod.async_remove_last_message_sensors(hass, _Entry([MAX])) == []
        assert reg.removed == ["sensor.max_letzte"]

    def test_no_children_does_nothing(self):
        hass = core_mod.HomeAssistant()
        reg = _registry(hass, {("sensor", DOMAIN, "entryA_last_message"): "sensor.max_letzte"})
        assert entity_mod.async_remove_last_message_sensors(hass, _Entry([])) == []
        assert reg.removed == []

    def test_other_entity_ids_unchanged_after_setup_steps(self):
        """Umbenennung des Untergeraets + Bereinigung aendern keine entity_id."""
        hass = core_mod.HomeAssistant()
        reg = _registry(hass, {**KEEP, ("sensor", DOMAIN, "entryA_last_message"): "sensor.max_alt"})
        before = {k: v for k, v in reg._entries.items() if v != "sensor.max_alt"}
        entry = _Entry([MAX, MIA])
        entity_mod.async_remove_last_message_sensors(hass, entry)
        entity_mod.async_fix_doubled_entity_ids(hass, entry)
        assert reg._entries == before
        assert reg.renamed == []

    def test_called_from_setup_entry(self):
        src = inspect.getsource(init_mod.async_setup_entry)
        assert "async_remove_last_message_sensors(hass, entry)" in src
