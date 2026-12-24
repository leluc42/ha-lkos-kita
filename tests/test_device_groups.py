"""Untergeraete je Funktionsgruppe (0.45.0): nur DeviceInfo aendert sich.

Erfundene Fixtures (Kinder Max/Mia). unique_ids bleiben exakt wie vor 0.45.0.
"""
import json
import re
import sys

from tests.conftest import set_parent_id
from pathlib import Path

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
core_mod = sys.modules["homeassistant.core"]
PLATFORM_MODS = {
    name: sys.modules[f"custom_components.lkos_kita.{name}"]
    for name in ("sensor", "binary_sensor", "calendar", "select", "date", "text", "time", "button")
}
BASE = Path(__file__).resolve().parent.parent / "custom_components" / "lkos_kita"
DOMAIN = "lkos_kita"


class FakeCoordinator:
    def __init__(self, children, hass):
        self._children = children
        self.hass = hass
        self.data = {}
        self.client = None

    @property
    def children(self):
        return list(self._children)

    def async_add_listener(self, *a, **k):
        return lambda: None


class FakeEntry:
    def __init__(self, coordinator, entry_id="entryA"):
        self.entry_id = entry_id
        self.runtime_data = coordinator
        self.data = {"username": "user@example.com"}


def _child(id_, name):
    return {"id": id_, "institution_id": None, "name": name}


TWO = [_child(99, "Max Muster"), _child(100, "Mia Muster")]
ONE = [_child(99, "Max Muster")]


_HASS = {}


async def _collect(children):
    hass = core_mod.HomeAssistant()
    entry = FakeEntry(FakeCoordinator(children, hass))
    _HASS["hass"] = hass
    entity_mod.async_ensure_devices(hass, entry)  # Kind-Geraete zuerst (0.45.1)
    out = []
    for mod in PLATFORM_MODS.values():
        await mod.async_setup_entry(hass, entry, out.extend)
    return out


# Alte unique_ids (vor 0.45.0), je Kind (legacy = ohne Kind-Id im Praefix).
OLD_PER_CHILD_KEYS = {
    "mealplan_today", "diary_today", "daily_journal", "daily_messages", "attendance_status",
    "last_journal_event", "essensplan_text", "tagesbericht_text", "bulletin",
    "holidays", "opening_hours", "care_schedule", "pickup_persons", "pickup_person_names", "messenger_unread",
    "messenger_last_message", "checkin_message_today", "open_now", "calendar",
    "krankmeldung_typ", "krankmeldung_grund", "krankmeldung_von", "krankmeldung_bis",
    "krankmeldung_kommentar", "krankmeldung_dry_run_senden", "abholung_person",
    "abholung_datum", "abholung_freitext", "abholung_kommentar",
    # 0.46.1: Bringzeit/Abholzeit sind time-Entities mit neuer unique_id
    "abholung_ankunft_time", "abholung_abholzeit_time",
    "pickup_preview",  # 0.46.2: neuer Vorschau-Sensor
    "abholung_dry_run_senden", "checkin_message_text",
    "checkin_message_datum", "checkin_message_dry_run_senden",
}
# 0.47.0: last_message entfaellt (Registry-Bereinigung beim Setup).
OLD_LEGACY_ONLY = {"unread_mail"}
OLD_AGGREGATE = {
    "entryA_aggregate_active_children_count",
    "entryA_aggregate_total_daily_messages",
    "entryA_aggregate_checked_in_children_count",
    "entryA_aggregate_mailbox",
}


def _old_unique_ids(children):
    ids = set(OLD_AGGREGATE)
    for idx, child in enumerate(children):
        prefix = "entryA_" if idx == 0 else f"entryA_{child['id']}_"
        keys = set(OLD_PER_CHILD_KEYS) | (OLD_LEGACY_ONLY if idx == 0 else set())
        ids |= {prefix + k for k in keys}
    return ids


GROUP_KEYS = {
    "abholung": {
        "abholung_person", "abholung_datum", "abholung_freitext", "abholung_kommentar",
        "abholung_ankunft", "abholung_abholzeit", "abholung_dry_run_senden",
        "pickup_persons", "pickup_person_names", "pickup_preview",
    },
    "abwesenheit": {
        "krankmeldung_typ", "krankmeldung_grund", "krankmeldung_von", "krankmeldung_bis",
        "krankmeldung_kommentar", "krankmeldung_dry_run_senden",
    },
    "checkin_nachricht": {
        "checkin_message_today", "daily_messages", "checkin_message_text", "checkin_message_datum",
        "checkin_message_dry_run_senden",
    },
    "nachrichten": {
        "messenger_last_message", "messenger_unread", "bulletin",
    },
    "tagesbericht": {
        "daily_journal", "last_journal_event", "tagesbericht_text", "essensplan_text",
    },
    "kita": {"open_now", "opening_hours", "holidays", "care_schedule"},
}
UNGROUPED = {"mealplan_today", "diary_today", "attendance_status", "calendar", "unread_mail"}
GROUP_NAMES = {
    "abholung": "Abholung",
    "abwesenheit": "Abwesenheit",
    "checkin_nachricht": "Tagesmitteilung",  # 0.47.0, Identifier unveraendert
    "nachrichten": "Nachrichten",
    "tagesbericht": "Tagesbericht",
    "kita": "Kita",
}


def _parents(entities):
    """Kind-Geraete aus dem Mock-Registry der Entities (Identifier -> DeviceEntry)."""
    hass = _HASS["hass"]
    return {
        i: d for d in hass.device_registry.devices.values() for _, i in d.identifiers
    }


def _expected_group(unique_id):
    unique_id = unique_id.removesuffix("_time")  # 0.46.1: time-Entities der Abholung
    for group, keys in GROUP_KEYS.items():
        if any(unique_id.endswith("_" + k) for k in keys):
            return group
    return None


def test_constants_defined():
    assert set(const_mod.DEVICE_GROUP_NAMES) == set(GROUP_NAMES)
    assert dict(const_mod.DEVICE_GROUP_NAMES) == GROUP_NAMES
    for group, keys in GROUP_KEYS.items():
        for key in keys:
            assert const_mod.ENTITY_GROUPS[key] == group
    assert set(const_mod.ENTITY_GROUPS) == set().union(*GROUP_KEYS.values()) | {"mailbox"}
    assert const_mod.ENTITY_GROUPS["mailbox"] == "nachrichten"
    assert not (set(const_mod.ENTITY_GROUPS) & UNGROUPED)


@pytest.mark.asyncio
@pytest.mark.parametrize("children", [ONE, TWO])
async def test_unique_ids_unchanged(children):
    entities = await _collect(children)
    assert {e._attr_unique_id for e in entities} == _old_unique_ids(children)


@pytest.mark.asyncio
async def test_each_entity_in_expected_group():
    entities = await _collect(TWO)
    registry_of = _parents(entities)
    for e in entities:
        uid = e._attr_unique_id
        info = e._attr_device_info
        group = _expected_group(uid)
        if uid.endswith("_aggregate_mailbox"):
            group = "nachrichten"
        elif "_aggregate_" in uid:
            assert info["identifiers"] == {(DOMAIN, "entryA_aggregate")}
            continue
        if group is None:
            assert uid.removeprefix("entryA_").removeprefix("100_") in UNGROUPED, uid
            expected_parent = "entryA_100" if uid.startswith("entryA_100_") else "entryA"
            assert info["identifiers"] == {(DOMAIN, expected_parent)}
            assert "via_device" not in info
            continue
        if uid.endswith("_aggregate_mailbox"):
            cid, cname, parent = 99, "Max Muster", "entryA"
        elif uid.startswith("entryA_100_"):
            cid, cname, parent = 100, "Mia Muster", "entryA_100"
        else:
            cid, cname, parent = 99, "Max Muster", "entryA"
        assert info.identifiers == {(DOMAIN, f"{cid}_{group}")}, uid
        assert info.name == GROUP_NAMES[group]  # 0.46.4: Kindname setzt HA davor
        parent_dev = registry_of[parent]
        assert info.parent_device_id == parent_dev.id


@pytest.mark.asyncio
async def test_identifiers_unique_per_child_and_group():
    entities = await _collect(TWO)
    idents = {}
    for e in entities:
        di = e._attr_device_info
        di_ids, di_name = (di["identifiers"], di["name"]) if isinstance(di, dict) else (di.identifiers, di.name)
        (ident,) = tuple(di_ids)
        idents.setdefault(ident, di_name)
        assert idents[ident] == di_name
    group_idents = [i for i in idents if i[1].split("_")[-1] in set(GROUP_NAMES) or i[1].endswith("checkin_nachricht")]
    assert len(group_idents) == 12  # 2 Kinder x 6 Gruppen
    assert len(set(group_idents)) == 12
    # 0.46.4: Child-Device-Namen nur Gruppe; eindeutig je Kind (Eltern-Id)
    names = [idents[i] for i in group_idents]
    assert len(set(names)) == 6
    assert len({(i[1].split("_")[0], idents[i]) for i in group_idents}) == 12


def test_group_device_info_function():
    hass = set_parent_id("entryA", "entryA_7", "parent7")
    hass.data["lkos_kita"]["entryA"]["parent_device_ids"]["entryA"] = "parentL"
    info = entity_mod.group_device_info("entryA", "user", "abwesenheit", child={"id": 7, "name": "Zoe"}, hass=hass)
    assert info.identifiers == {(DOMAIN, "7_abwesenheit")}
    assert info.name == "Abwesenheit"
    assert info.parent_device_id == "parent7"
    legacy = entity_mod.group_device_info(
        "entryA", "user", "kita", legacy_child_name="Zoe", legacy_child_id=7, hass=hass
    )
    assert legacy.identifiers == {(DOMAIN, "7_kita")}
    assert legacy.parent_device_id == "parentL"


def _names(rel):
    data = json.loads((BASE / rel).read_text(encoding="utf-8"))["entity"]
    return {(p, k): v["name"] for p, items in data.items() for k, v in items.items() if "name" in v}


EXPECTED_DE = {
    ("select", "krankmeldung_typ"): "Typ",
    ("select", "krankmeldung_grund"): "Grund",
    ("date", "krankmeldung_von"): "Zeitraum Beginn",
    ("date", "krankmeldung_bis"): "Zeitraum Ende",
    ("text", "krankmeldung_kommentar"): "Kommentar",
    ("button", "krankmeldung_dry_run_senden"): "Melden",
    ("select", "abholung_person"): "Person",
    ("date", "abholung_datum"): "Datum",
    ("text", "abholung_freitext"): "Freitext",
    ("text", "abholung_kommentar"): "Kommentar",
    ("time", "abholung_ankunft"): "Bringzeit",
    ("time", "abholung_abholzeit"): "Abholzeit",
    ("button", "abholung_dry_run_senden"): "Melden",
    ("sensor", "checkin_message_today"): "Heute",
    ("text", "checkin_message_text"): "Text",
    ("date", "checkin_message_datum"): "Datum",
    ("button", "checkin_message_dry_run_senden"): "Melden",
    ("binary_sensor", "open_now"): "Geöffnet",
    ("sensor", "bulletin"): "Bulletin ungelesen",
    ("sensor", "messenger_unread"): "Messenger ungelesen",
    ("sensor", "messenger_last_message"): "Messenger letzte Nachricht",
    ("sensor", "mailbox"): "Postfach",
}


@pytest.mark.parametrize("rel", ["translations/de.json", "strings.json"])
@pytest.mark.parametrize("ident", sorted(EXPECTED_DE))
def test_de_entity_names_shortened(rel, ident):
    assert _names(rel)[ident] == EXPECTED_DE[ident]


def test_python_fallback_names_match_de():
    names = _names("translations/de.json")
    for key, mod, attr in (
        ("krankmeldung_typ", "select", "TYP_DESCRIPTION"),
        ("krankmeldung_grund", "select", "GRUND_DESCRIPTION"),
        ("krankmeldung_von", "date", "VON_DESCRIPTION"),
        ("krankmeldung_bis", "date", "BIS_DESCRIPTION"),
        ("krankmeldung_kommentar", "text", "KOMMENTAR_DESCRIPTION"),
        ("abholung_person", "select", "ABHOLUNG_PERSON_DESCRIPTION"),
    ):
        platform = {"select": "select", "date": "date", "text": "text"}[mod]
        assert getattr(PLATFORM_MODS[mod], attr).name == names[(platform, key)]
    assert PLATFORM_MODS["sensor"].LAST_JOURNAL_EVENT_DESCRIPTION.name == "Letztes Tagesjournal-Ereignis"
    assert PLATFORM_MODS["sensor"].DIARY_TEXT_DESCRIPTION.name == "Text"
    assert PLATFORM_MODS["sensor"].MEALPLAN_TEXT_DESCRIPTION.name == "Essensplan Text"


@pytest.mark.parametrize("rel", ["translations/en.json", "strings.json"])
def test_same_keys_as_de(rel):
    def flat(node, prefix=""):
        out = set()
        for k, v in node.items():
            p = f"{prefix}.{k}" if prefix else k
            out.add(p)
            if isinstance(v, dict):
                out |= flat(v, p)
        return out

    de = json.loads((BASE / "translations/de.json").read_text(encoding="utf-8"))
    other = json.loads((BASE / rel).read_text(encoding="utf-8"))
    assert flat(other) == flat(de)


@pytest.mark.asyncio
async def test_friendly_names_have_no_repeated_words():
    entities = await _collect(TWO)
    for e in entities:
        info = e._attr_device_info
        if isinstance(info, dict):
            if (DOMAIN, "entryA_aggregate") in info["identifiers"]:
                continue
        desc = getattr(e, "entity_description", None)
        name = getattr(desc, "name", None)
        key = getattr(desc, "translation_key", None) or getattr(e, "_attr_translation_key", None)
        platform = type(e).__module__.rsplit(".", 1)[-1]
        names = _names("translations/de.json")
        if key and (platform, key) in names:
            name = names[(platform, key)]
        if not name or name is None:
            continue
        info_name = info["name"] if isinstance(info, dict) else info.name
        friendly = f"{info_name} {name}"
        words = [w.lower() for w in re.split(r"[\s\-]+", friendly)]
        dup = {w for w in words if words.count(w) > 1 and len(w) > 2}
        # Messenger/Nachrichten: "Nachrichten" im Geraet und "letzte Nachricht" ist verschieden
        assert not dup, (friendly, dup)


# ------------------------------------------------------------ Registry / Service

init_mod = sys.modules["custom_components.lkos_kita.__init__"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]


@pytest.mark.parametrize("children", [ONE, TWO])
def test_ensure_devices_creates_child_then_group_devices(children):
    hass = core_mod.HomeAssistant()
    entry = FakeEntry(FakeCoordinator(children, hass))
    entity_mod.async_ensure_devices(hass, entry)  # via_device-Reihenfolge wird im Mock geprueft
    registry = dr_mod.async_get(hass)
    idents = {i for d in registry.devices.values() for _, i in d.identifiers}
    assert {"entryA"} <= idents
    for idx, child in enumerate(children):
        if idx:
            assert f"entryA_{child['id']}" in idents
        for group in GROUP_NAMES:
            assert f"{child['id']}_{group}" in idents
    assert len(registry.devices) == len(children) * 7


def test_ensure_devices_without_children_is_noop():
    hass = core_mod.HomeAssistant()
    entity_mod.async_ensure_devices(hass, FakeEntry(FakeCoordinator([], hass)))
    assert dr_mod.async_get(hass).devices == {}


@pytest.mark.asyncio
async def test_group_devices_not_removable_while_child_active_but_orphans_are():
    entry = FakeEntry(FakeCoordinator(TWO, None))
    for ident, removable in (("99_abwesenheit", False), ("100_kita", False), ("555_kita", True)):
        device = dr_mod.DeviceEntry(identifiers={(DOMAIN, ident)})
        assert await init_mod.async_remove_config_entry_device(None, entry, device) is removable


@pytest.mark.asyncio
async def test_service_target_resolves_from_group_device():
    hass = core_mod.HomeAssistant()
    entry = FakeEntry(FakeCoordinator(TWO, hass))
    hass.config_entries._entries["entryA"] = entry
    registry = dr_mod.FakeDeviceRegistry()
    registry.devices["g1"] = dr_mod.DeviceEntry(
        identifiers={(DOMAIN, "100_abwesenheit")}, config_entries={"entryA"}
    )
    registry.devices["g0"] = dr_mod.DeviceEntry(
        identifiers={(DOMAIN, "99_abholung")}, config_entries={"entryA"}
    )
    hass.device_registry = registry
    _e, _c, child_id, name = await services_mod._resolve_target(hass, "g1")
    assert (child_id, name) == (100, "Mia Muster")
    _e, _c, child_id, name = await services_mod._resolve_target(hass, "g0")
    assert (child_id, name) == (99, "Max Muster")
