"""0.49.3: Verlauf-Sensor (daily_messages) einmalig auf sensor.KINDSLUG_tagesmitteilung_verlauf.

Handgebaute Registry-Mocks, erfundene Fixtures (Max/Mia Muster, Konto "konto").
"""
import logging
import sys

entity_mod = sys.modules["custom_components.lkos_kita.entity"]
core_mod = sys.modules["homeassistant.core"]
er_mod = sys.modules["homeassistant.helpers.entity_registry"]

DOMAIN = "lkos_kita"
MAX = {"id": 99, "institution_id": None, "name": "Max Muster"}
MIA = {"id": 100, "institution_id": None, "name": "Mia Muster"}


class _Coord:
    def __init__(self, children):
        self.children = children


class _Entry:
    def __init__(self, children):
        self.entry_id = "entryA"
        self.data = {"username": "konto@example.com"}
        self.runtime_data = _Coord(children)


def _registry(entries):
    hass = core_mod.HomeAssistant()
    reg = er_mod.FakeEntityRegistry()
    for (domain, platform, uid), entity_id in entries.items():
        reg.add(domain, platform, uid, entity_id, config_entry_id="entryA")
    hass.entity_registry = reg
    return hass, reg


OTHERS = {
    ("sensor", DOMAIN, "entryA_aggregate_total_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen_gesamt",
    ("calendar", DOMAIN, "entryA_calendar"): "calendar.lkos_kita_konto",
    ("sensor", DOMAIN, "entryA_checkin_message_today"): "sensor.lkos_kita_konto_heute",
    ("sensor", "andere_integration", "entryA_daily_messages"): "sensor.fremd_tagesmitteilungen",
}


def test_old_id_is_renamed():
    hass, reg = _registry({("sensor", DOMAIN, "entryA_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen"})
    renamed = entity_mod.async_migrate_daily_messages_entity_ids(hass, _Entry([MAX]))
    assert renamed == [("sensor.lkos_kita_konto_tagesmitteilungen", "sensor.max_muster_tagesmitteilung_verlauf")]
    assert reg.async_get_entity_id("sensor", DOMAIN, "entryA_daily_messages") == "sensor.max_muster_tagesmitteilung_verlauf"


def test_already_child_prefixed_id_is_unchanged():
    hass, reg = _registry({("sensor", DOMAIN, "entryA_daily_messages"): "sensor.max_muster_tagesmitteilungen"})
    assert entity_mod.async_migrate_daily_messages_entity_ids(hass, _Entry([MAX])) == []
    assert reg.renamed == []


def test_target_taken_keeps_id_and_warns(caplog):
    hass, reg = _registry(
        {
            ("sensor", DOMAIN, "entryA_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen",
            ("sensor", "andere_integration", "x"): "sensor.max_muster_tagesmitteilung_verlauf",
        }
    )
    with caplog.at_level(logging.WARNING):
        assert entity_mod.async_migrate_daily_messages_entity_ids(hass, _Entry([MAX])) == []
    assert reg.renamed == []
    assert "sensor.max_muster_tagesmitteilung_verlauf" in caplog.text


def test_second_run_does_nothing():
    hass, reg = _registry({("sensor", DOMAIN, "entryA_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen"})
    entry = _Entry([MAX])
    assert len(entity_mod.async_migrate_daily_messages_entity_ids(hass, entry)) == 1
    assert entity_mod.async_migrate_daily_messages_entity_ids(hass, entry) == []
    assert len(reg.renamed) == 1


def test_multichild_and_other_entities_untouched():
    hass, reg = _registry(
        {
            **OTHERS,
            ("sensor", DOMAIN, "entryA_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen",
            ("sensor", DOMAIN, "entryA_100_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen_2",
        }
    )
    renamed = entity_mod.async_migrate_daily_messages_entity_ids(hass, _Entry([MAX, MIA]))
    assert sorted(renamed) == [
        ("sensor.lkos_kita_konto_tagesmitteilungen", "sensor.max_muster_tagesmitteilung_verlauf"),
        ("sensor.lkos_kita_konto_tagesmitteilungen_2", "sensor.mia_muster_tagesmitteilung_verlauf"),
    ]
    for key, entity_id in OTHERS.items():
        assert reg.async_get_entity_id(*key) == entity_id


def test_no_children_or_missing_entity_does_nothing():
    hass, reg = _registry({("sensor", DOMAIN, "entryA_daily_messages"): "sensor.lkos_kita_konto_tagesmitteilungen"})
    assert entity_mod.async_migrate_daily_messages_entity_ids(hass, _Entry([])) == []
    hass2, reg2 = _registry({})
    assert entity_mod.async_migrate_daily_messages_entity_ids(hass2, _Entry([MAX])) == []
    assert reg.renamed == [] and reg2.renamed == []


def test_new_install_name_parts_yield_target_id():
    """Neuinstallation: HA bildet die ID aus Kind + Untergeraet + Entity-Name."""
    sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
    const_mod = sys.modules["custom_components.lkos_kita.const"]
    desc = next(d for d in sensor_mod.SENSOR_DESCRIPTIONS if d.key == "daily_messages")
    group = const_mod.DEVICE_GROUP_NAMES[const_mod.ENTITY_GROUPS["daily_messages"]]
    slug = entity_mod.slugify(f"{MAX['name']} {group} {desc.name}")
    assert f"sensor.{slug}" == "sensor.max_muster_tagesmitteilung_verlauf"


def test_setup_entry_runs_migration():
    init_mod = sys.modules["custom_components.lkos_kita.__init__"]
    assert "async_migrate_daily_messages_entity_ids" in init_mod.async_setup_entry.__code__.co_names
