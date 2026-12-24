"""0.46.4: Child-Device-Namen ohne Kindnamen, Entity-ID-Korrektur, Zeitraum-Namen.

HA setzt bei Child Devices den Namen des Elterngeraets selbst vor den
Geraetenamen (entity_registry._async_get_full_entity_name, Teil
PARENT_DEVICE; Doku: "Drop any parent-name prefix from the child's name").
Erfundene Fixtures (Kinder "Max Muster", "Jöran Beispiel"), nur gegen Mocks.
"""
import json
import pathlib
import sys

from tests.conftest import set_parent_id

import pytest

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
const_mod = sys.modules["custom_components.lkos_kita.const"]
core_mod = sys.modules["homeassistant.core"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]
er_mod = sys.modules["homeassistant.helpers.entity_registry"]
date_mod = sys.modules["custom_components.lkos_kita.date"]

DOMAIN = "lkos_kita"
BASE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "lkos_kita"
GROUP_NAMES = {
    "abholung": "Abholung",
    "abwesenheit": "Abwesenheit",
    "checkin_nachricht": "Tagesmitteilung",  # 0.47.0, Identifier unveraendert
    "nachrichten": "Nachrichten",
    "tagesbericht": "Tagesbericht",
    "kita": "Kita",
}


class FakeCoordinator:
    def __init__(self, children):
        self._children = children

    @property
    def children(self):
        return list(self._children)


class FakeEntry:
    def __init__(self, children, entry_id="entryA"):
        self.entry_id = entry_id
        self.runtime_data = FakeCoordinator(children)
        self.data = {"username": "user@example.com"}


MAX = {"id": 99, "institution_id": None, "name": "Max Muster"}
JOERAN = {"id": 100, "institution_id": None, "name": "Jöran Beispiel"}


def _ha_names(registry, device, entity_name):
    """HA-Namensbildung nachgebaut: (friendly_name, voller Name).

    friendly_name (legacy) = Geraet + Entity; voller Name = Elterngeraet
    (nur bei Child Devices) + Geraet + Entity, wie in HA Core
    async_get_legacy_friendly_name / async_get_full_entity_name.
    """
    parts = [device.name, entity_name]
    full = list(parts)
    if device.parent_device_id:
        full.insert(0, registry.devices[device.parent_device_id].name)
    return " ".join(p for p in parts if p), " ".join(p for p in full if p)


def _setup(children, registry=None):
    hass = core_mod.HomeAssistant()
    if registry is not None:
        hass.device_registry = registry
    entry = FakeEntry(children)
    entity_mod.async_ensure_devices(hass, entry)
    return hass, entry, dr_mod.async_get(hass)


def _by_ident(registry, ident):
    return next(d for d in registry.devices.values() if (DOMAIN, ident) in d.identifiers)


# --- 1) Child-Device-Namen -------------------------------------------------


def test_group_names_constant_unchanged():
    assert const_mod.DEVICE_GROUP_NAMES == GROUP_NAMES


@pytest.mark.parametrize("group", sorted(GROUP_NAMES))
def test_child_branch_name_is_group_name_only(group):
    hass = set_parent_id("entryA", "entryA_100", "parentJ")
    info = entity_mod.group_device_info("entryA", "u", group, child=JOERAN, hass=hass)
    assert isinstance(info, dr_mod.ChildDeviceInfo)
    assert info.name == GROUP_NAMES[group]


def test_fallback_via_branch_keeps_child_prefix():
    # ohne bekannte Eltern-Id -> DeviceInfo mit via_device wie 0.45.0
    info = entity_mod.group_device_info("entryA", "u", "abholung", child=JOERAN)
    assert not isinstance(info, dr_mod.ChildDeviceInfo)
    assert info["name"] == "Jöran Beispiel Abholung"
    assert info["via_device"] == (DOMAIN, "entryA_100")


def test_fallback_when_child_device_info_missing(monkeypatch):
    monkeypatch.setattr(entity_mod, "ChildDeviceInfo", None)
    hass = set_parent_id("entryA", "entryA", "parentM")
    info = entity_mod.group_device_info(
        "entryA", "u", "kita", legacy_child_name="Max Muster", legacy_child_id=99, hass=hass
    )
    assert info["name"] == "Max Muster Kita"


def test_ensure_devices_registers_group_names_only():
    _h, _e, reg = _setup([MAX, JOERAN])
    for cid in (99, 100):
        for group, label in GROUP_NAMES.items():
            assert _by_ident(reg, f"{cid}_{group}").name == label


def test_existing_child_devices_get_new_name_and_keep_id():
    reg = dr_mod.FakeDeviceRegistry()
    parent = reg.async_get_or_create(
        config_entry_id="entryA", identifiers={(DOMAIN, "entryA")}, name="Max Muster"
    )
    old = reg.async_get_or_create_child(
        config_entry_id="entryA",
        identifiers={(DOMAIN, "99_abholung")},
        name="Max Muster Abholung",
        parent_device_id=parent.id,
    )
    old.name_by_user = "Mein Name"
    old_id = old.id
    _setup([MAX], registry=reg)
    dev = _by_ident(reg, "99_abholung")
    assert dev.id == old_id
    assert dev.name == "Abholung"
    assert dev.name_by_user == "Mein Name"  # nie anfassen


def test_ha_computed_names_have_child_name_once():
    _h, _e, reg = _setup([MAX])
    dev = _by_ident(reg, "99_abholung")
    friendly, full = _ha_names(reg, dev, "Bringzeit")
    assert full == "Max Muster Abholung Bringzeit"
    assert friendly == "Abholung Bringzeit"
    assert full.count("Max Muster") == 1
    assert friendly.count("Max Muster") == 0


def test_identifiers_unchanged():
    _h, _e, reg = _setup([MAX, JOERAN])
    idents = {i for d in reg.devices.values() for _, i in d.identifiers}
    assert idents == {"entryA", "entryA_100"} | {
        f"{c}_{g}" for c in (99, 100) for g in GROUP_NAMES
    }


# --- 2) Entity-ID-Korrektur ------------------------------------------------


def _er(entries):
    hass = core_mod.HomeAssistant()
    reg = er_mod.FakeEntityRegistry()
    for domain, unique_id, entity_id, cfg in entries:
        reg.add(domain, DOMAIN if cfg != "other_platform" else "other", unique_id, entity_id,
                config_entry_id="entryA" if cfg != "foreign" else "entryB")
    hass.entity_registry = reg
    return hass, reg


def test_doubled_entity_id_is_fixed():
    hass, reg = _er([
        ("time", "entryA_abholung_ankunft_time", "time.max_muster_max_muster_abholung_bringzeit", None),
        ("sensor", "entryA_pickup_preview", "sensor.max_muster_max_muster_abholung_vorschau", None),
        ("time", "entryA_100_abholung_abholzeit_time",
         "time.joran_beispiel_joran_beispiel_abholung_abholzeit", None),
    ])
    renamed = entity_mod.async_fix_doubled_entity_ids(hass, FakeEntry([MAX, JOERAN]))
    assert sorted(renamed) == sorted([
        ("time.max_muster_max_muster_abholung_bringzeit", "time.max_muster_abholung_bringzeit"),
        ("sensor.max_muster_max_muster_abholung_vorschau", "sensor.max_muster_abholung_vorschau"),
        ("time.joran_beispiel_joran_beispiel_abholung_abholzeit",
         "time.joran_beispiel_abholung_abholzeit"),
    ])
    assert "time.max_muster_abholung_bringzeit" in reg.entity_ids()
    # unique_id bleibt
    assert reg.async_get_entity_id("time", DOMAIN, "entryA_abholung_ankunft_time") == (
        "time.max_muster_abholung_bringzeit"
    )


def test_normal_and_foreign_entity_ids_unchanged():
    hass, reg = _er([
        ("sensor", "entryA_status", "sensor.max_muster_abholung_vorschau", None),
        ("sensor", "entryA_x", "sensor.max_muster_max", None),  # kein REST nach X_X
        ("sensor", "entryA_y", "sensor.max_muster_max_muster_2", "other_platform"),
        ("sensor", "entryB_z", "sensor.max_muster_max_muster_foo", "foreign"),
    ])
    before = reg.entity_ids()
    assert entity_mod.async_fix_doubled_entity_ids(hass, FakeEntry([MAX])) == []
    assert reg.entity_ids() == before
    assert reg.renamed == []


def test_target_taken_keeps_entity_id_and_warns(caplog):
    hass, reg = _er([
        ("time", "entryA_abholung_ankunft_time", "time.max_muster_max_muster_abholung_bringzeit", None),
        ("time", "entryA_other", "time.max_muster_abholung_bringzeit", None),
    ])
    with caplog.at_level("WARNING"):
        assert entity_mod.async_fix_doubled_entity_ids(hass, FakeEntry([MAX])) == []
    assert "time.max_muster_max_muster_abholung_bringzeit" in reg.entity_ids()
    assert reg.renamed == []
    assert "time.max_muster_abholung_bringzeit" in caplog.text


def test_target_rejected_by_registry_warns(caplog):
    hass, reg = _er([
        ("time", "entryA_abholung_ankunft_time", "time.max_muster_max_muster_abholung_bringzeit", None),
    ])

    def _reject(entity_id, **kwargs):
        raise ValueError("entity_id not available")

    reg.async_update_entity = _reject
    with caplog.at_level("WARNING"):
        assert entity_mod.async_fix_doubled_entity_ids(hass, FakeEntry([MAX])) == []
    assert "time.max_muster_max_muster_abholung_bringzeit" in reg.entity_ids()
    assert "konnte nicht" in caplog.text


def test_second_run_changes_nothing():
    hass, reg = _er([
        ("time", "entryA_abholung_ankunft_time", "time.max_muster_max_muster_abholung_bringzeit", None),
    ])
    entry = FakeEntry([MAX])
    assert len(entity_mod.async_fix_doubled_entity_ids(hass, entry)) == 1
    assert entity_mod.async_fix_doubled_entity_ids(hass, entry) == []
    assert len(reg.renamed) == 1


def test_no_children_does_nothing():
    hass, reg = _er([
        ("time", "u", "time.max_muster_max_muster_abholung_bringzeit", None),
    ])
    assert entity_mod.async_fix_doubled_entity_ids(hass, FakeEntry([])) == []
    assert reg.renamed == []


def test_setup_entry_runs_entity_id_fix_before_platforms():
    src = (BASE / "__init__.py").read_text(encoding="utf-8")
    assert src.index("async_fix_doubled_entity_ids(hass, entry)") < src.index(
        "async_forward_entry_setups(entry, PLATFORMS)"
    )
    assert src.index("async_ensure_devices(hass, entry)") < src.index(
        "async_fix_doubled_entity_ids(hass, entry)"
    )


# --- 3) Zeitraum Beginn / Ende --------------------------------------------


def _load(rel):
    return json.loads((BASE / rel).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("rel", "start", "end"),
    [
        ("strings.json", "Zeitraum Beginn", "Zeitraum Ende"),
        ("translations/de.json", "Zeitraum Beginn", "Zeitraum Ende"),
        ("translations/en.json", "Period start", "Period end"),
    ],
)
def test_period_entity_names(rel, start, end):
    data = _load(rel)
    assert data["entity"]["date"]["krankmeldung_von"]["name"] == start
    assert data["entity"]["date"]["krankmeldung_bis"]["name"] == end
    fields = data["services"]["krankmeldung_dry_run"]["fields"]
    assert fields["first_absent_day"]["name"] == start
    assert fields["last_absent_day"]["name"] == end
    # Beginn/Ende stehen alphabetisch direkt nebeneinander
    names = sorted(
        v["name"] for k, v in data["entity"]["date"].items() if k.startswith("krankmeldung_")
    )
    assert names == sorted([start, end])
    # keine alten Bezeichnungen mehr in den Beschreibungen des Formulars
    for field in ("first_absent_day", "last_absent_day"):
        desc = fields[field]["description"]
        assert " Von" not in desc and " From" not in desc, desc


def test_services_yaml_period_labels():
    text = (BASE / "services.yaml").read_text(encoding="utf-8")
    block = text.split("krankmeldung_dry_run:", 1)[1].split("\nabholung_dry_run:", 1)[0]
    assert "first_absent_day:\n      name: Zeitraum Beginn" in block
    assert "last_absent_day:\n      name: Zeitraum Ende" in block
    assert "name: Von" not in block and "name: Bis" not in block


def test_period_keys_and_unique_ids_unchanged():
    assert date_mod.VON_DESCRIPTION.key == "krankmeldung_von"
    assert date_mod.BIS_DESCRIPTION.key == "krankmeldung_bis"
    assert date_mod.VON_DESCRIPTION.name == "Zeitraum Beginn"
    assert date_mod.BIS_DESCRIPTION.name == "Zeitraum Ende"
