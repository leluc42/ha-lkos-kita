"""Display-name consistency (0.44.1): common prefix per function group.

Only display names changed; keys, unique_ids and translation_keys stay.
"""
import json
import sys
from pathlib import Path

import pytest

select_mod = sys.modules["custom_components.lkos_kita.select"]
date_mod = sys.modules["custom_components.lkos_kita.date"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]

BASE = Path(__file__).resolve().parent.parent / "custom_components" / "lkos_kita"


def _load(rel):
    return json.loads((BASE / rel).read_text(encoding="utf-8"))


def _flatten(node, prefix=""):
    keys = set()
    for k, v in node.items():
        path = f"{prefix}.{k}" if prefix else k
        keys.add(path)
        if isinstance(v, dict):
            keys |= _flatten(v, path)
    return keys


def _entity_names(data):
    out = {}
    for platform, items in data["entity"].items():
        for key, val in items.items():
            if "name" in val:
                out[(platform, key)] = val["name"]
    return out


GROUPS = {
    "Abwesenheit": [
        ("select", "krankmeldung_typ"),
        ("select", "krankmeldung_grund"),
        ("date", "krankmeldung_von"),
        ("date", "krankmeldung_bis"),
        ("text", "krankmeldung_kommentar"),
        ("button", "krankmeldung_dry_run_senden"),
    ],
    "Abholung": [
        ("select", "abholung_person"),
        ("date", "abholung_datum"),
        ("text", "abholung_freitext"),
        ("text", "abholung_kommentar"),
        ("text", "abholung_ankunft"),
        ("text", "abholung_abholzeit"),
        ("button", "abholung_dry_run_senden"),
    ],
    "Abholpersonen": [
        ("sensor", "pickup_persons"),
        ("sensor", "pickup_person_names"),
    ],
    "Check-in Nachricht": [
        ("date", "checkin_message_datum"),
        ("text", "checkin_message_text"),
        ("button", "checkin_message_dry_run_senden"),
        ("sensor", "checkin_message_today"),
    ],
    "Messenger": [
        ("sensor", "messenger_unread"),
        ("sensor", "messenger_last_message"),
    ],
    "Bulletin": [("sensor", "bulletin")],
}


@pytest.mark.parametrize("prefix", sorted(GROUPS))
def test_de_names_share_group_prefix(prefix):
    names = _entity_names(_load("translations/de.json"))
    for ident in GROUPS[prefix]:
        assert names[ident].startswith(prefix), (ident, names[ident])


@pytest.mark.parametrize("rel", ["translations/en.json", "strings.json"])
def test_same_keys_as_de(rel):
    assert _flatten(_load(rel)) == _flatten(_load("translations/de.json"))


EXPECTED_DE = {
    ("select", "krankmeldung_typ"): "Abwesenheit Typ",
    ("select", "krankmeldung_grund"): "Abwesenheit Grund",
    ("date", "krankmeldung_von"): "Abwesenheit Von",
    ("date", "krankmeldung_bis"): "Abwesenheit Bis",
    ("text", "krankmeldung_kommentar"): "Abwesenheit Kommentar",
    ("button", "krankmeldung_dry_run_senden"): "Abwesenheit melden",
    ("sensor", "bulletin"): "Bulletin ungelesen",
}


@pytest.mark.parametrize("ident", sorted(EXPECTED_DE))
def test_de_new_names(ident):
    names = _entity_names(_load("translations/de.json"))
    assert names[ident] == EXPECTED_DE[ident]


def test_python_fallback_names_match_de():
    assert select_mod.TYP_DESCRIPTION.name == "Abwesenheit Typ"
    assert select_mod.GRUND_DESCRIPTION.name == "Abwesenheit Grund"
    assert date_mod.VON_DESCRIPTION.name == "Abwesenheit Von"
    assert date_mod.BIS_DESCRIPTION.name == "Abwesenheit Bis"
    assert text_mod.KOMMENTAR_DESCRIPTION.name == "Abwesenheit Kommentar"
    assert sensor_mod.LAST_MESSAGE_DESCRIPTION.name == "Tagesmitteilung zuletzt"


def test_keys_and_translation_keys_unchanged():
    assert select_mod.TYP_DESCRIPTION.key == "krankmeldung_typ"
    assert select_mod.GRUND_DESCRIPTION.key == "krankmeldung_grund"
    assert date_mod.VON_DESCRIPTION.key == "krankmeldung_von"
    assert date_mod.BIS_DESCRIPTION.key == "krankmeldung_bis"
    assert text_mod.KOMMENTAR_DESCRIPTION.key == "krankmeldung_kommentar"
    assert sensor_mod.LAST_MESSAGE_DESCRIPTION.key == "last_message"
    assert sensor_mod.BULLETIN_DESCRIPTION.key == "bulletin"
    assert sensor_mod.BULLETIN_DESCRIPTION.translation_key == "bulletin"
    assert select_mod.LkosKitaKrankmeldungTypSelect._attr_translation_key == "krankmeldung_typ"
