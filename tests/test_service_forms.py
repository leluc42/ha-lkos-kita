"""0.46.0: Aktions-Formulare in Eingabe-Reihenfolge (services.yaml + Übersetzungen).

Alle Daten sind erfunden. Kein echter HTTP-Request (Dry-Run).
"""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
exc_mod = sys.modules["homeassistant.exceptions"]
ServiceValidationError = exc_mod.ServiceValidationError

COMPONENT = Path(const_mod.__file__).parent
SERVICES = ("abholung_dry_run", "krankmeldung_dry_run", "send_checkin_message")

EXPECTED_ORDER = {
    "abholung_dry_run": ["device_id", "date", "person", "alternate", "arrive", "leave", "comment"],
    "krankmeldung_dry_run": [
        "device_id", "type", "first_absent_day", "last_absent_day", "cause", "comment",
    ],
    "send_checkin_message": ["device_id", "date", "message"],
}


def _parse_services_yaml():
    """Tiny parser for services.yaml (no PyYAML in the test venv).

    Returns {service: {"fields": [names in order], "raw": {field: [lines]}}}.
    """
    result = {}
    service = field = None
    in_fields = False
    for line in (COMPONENT / "services.yaml").read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            service = line.rstrip(":").strip()
            result[service] = {"fields": [], "raw": {}}
            in_fields = False
            field = None
        elif indent == 2:
            in_fields = line.strip() == "fields:"
            field = None
        elif indent == 4 and in_fields:
            field = line.strip().rstrip(":")
            result[service]["fields"].append(field)
            result[service]["raw"][field] = []
        elif field is not None and indent > 4:
            result[service]["raw"][field].append(line.strip())
    return result


def _translations():
    return {
        "strings": json.loads((COMPONENT / "strings.json").read_text(encoding="utf-8")),
        "de": json.loads((COMPONENT / "translations" / "de.json").read_text(encoding="utf-8")),
        "en": json.loads((COMPONENT / "translations" / "en.json").read_text(encoding="utf-8")),
    }


# ---------------------------------------------------------------- services.yaml


class TestFieldOrder:
    @pytest.mark.parametrize("service", SERVICES)
    def test_order_exact(self, service):
        assert _parse_services_yaml()[service]["fields"] == EXPECTED_ORDER[service]

    def test_schema_knows_every_yaml_field(self):
        schemas = {
            "abholung_dry_run": services_mod.ABHOLUNG_SERVICE_SCHEMA,
            "krankmeldung_dry_run": services_mod.SERVICE_SCHEMA,
            "send_checkin_message": services_mod.CHECKIN_MESSAGE_SERVICE_SCHEMA,
        }
        for service, schema in schemas.items():
            keys = {str(k) for k in schema.schema}
            assert set(EXPECTED_ORDER[service]) <= keys, service


class TestSelectors:
    def _raw(self, service, field):
        return _parse_services_yaml()[service]["raw"][field]

    @pytest.mark.parametrize("field", ["arrive", "leave"])
    def test_abholung_times_use_time_selector(self, field):
        assert "time:" in self._raw("abholung_dry_run", field)

    @pytest.mark.parametrize(
        "service,field",
        [
            ("abholung_dry_run", "date"),
            ("krankmeldung_dry_run", "first_absent_day"),
            ("krankmeldung_dry_run", "last_absent_day"),
            ("send_checkin_message", "date"),
        ],
    )
    def test_dates_use_date_selector(self, service, field):
        assert "date:" in self._raw(service, field)

    @pytest.mark.parametrize(
        "service", ["abholung_dry_run", "krankmeldung_dry_run"]
    )
    def test_comment_multiline(self, service):
        raw = self._raw(service, "comment")
        assert "multiline: true" in raw

    def test_message_multiline(self):
        assert "multiline: true" in self._raw("send_checkin_message", "message")

    def test_type_select_api_values_with_translation_key(self):
        raw = self._raw("krankmeldung_dry_run", "type")
        assert "select:" in raw
        assert "- Illness" in raw and "- DayOff" in raw
        assert "translation_key: absence_type" in raw
        tr = _translations()
        assert tr["de"]["selector"]["absence_type"]["options"] == {
            "Illness": "Krankheit",
            "DayOff": "Frei",
        }
        assert tr["strings"]["selector"]["absence_type"]["options"]["DayOff"] == "Frei"
        assert set(tr["en"]["selector"]["absence_type"]["options"]) == {"Illness", "DayOff"}

    def test_cause_select_has_the_16_german_reasons(self):
        raw = self._raw("krankmeldung_dry_run", "cause")
        assert "select:" in raw
        options = [line[2:].strip().strip('"') for line in raw if line.startswith("- ")]
        assert options == list(const_mod.KRANKMELDUNG_CAUSE_OPTIONS)
        assert len(options) == 16

    def test_device_selector_filters_integration(self):
        for service in SERVICES:
            raw = self._raw(service, "device_id")
            assert "device:" in raw
            assert any("integration: lkos_kita" in line for line in raw)

    def test_required_flags(self):
        parsed = _parse_services_yaml()
        required = {
            (s, f)
            for s, data in parsed.items()
            for f, raw in data["raw"].items()
            if "required: true" in raw
        }
        assert required == {
            ("abholung_dry_run", "device_id"),
            ("krankmeldung_dry_run", "device_id"),
            ("send_checkin_message", "device_id"),
            ("send_checkin_message", "message"),
        }


class TestTranslations:
    @pytest.mark.parametrize("lang", ["strings", "de", "en"])
    @pytest.mark.parametrize("service", SERVICES)
    def test_every_field_named_and_described(self, lang, service):
        svc = _translations()[lang]["services"][service]
        assert svc["name"] and svc["description"]
        assert list(svc["fields"]) == EXPECTED_ORDER[service]
        for field, text in svc["fields"].items():
            assert text["name"].strip(), (lang, service, field)
            assert text["description"].strip(), (lang, service, field)

    def test_german_labels(self):
        de = _translations()["de"]["services"]
        assert de["abholung_dry_run"]["fields"]["device_id"]["name"] == "Kind"
        assert de["abholung_dry_run"]["fields"]["person"]["name"] == "Abholperson"
        assert de["abholung_dry_run"]["fields"]["arrive"]["name"] == "Bringzeit"
        assert de["abholung_dry_run"]["fields"]["leave"]["name"] == "Abholzeit"
        assert de["krankmeldung_dry_run"]["fields"]["first_absent_day"]["name"] == "Zeitraum Beginn"
        assert de["krankmeldung_dry_run"]["fields"]["last_absent_day"]["name"] == "Zeitraum Ende"
        assert de["krankmeldung_dry_run"]["fields"]["cause"]["name"] == "Grund"
        assert de["send_checkin_message"]["fields"]["message"]["name"] == "Text"
        strings = _translations()["strings"]["services"]
        assert strings == de


# ---------------------------------------------------------------- handlers


class NoNetworkSession:
    def request(self, *args, **kwargs):
        raise AssertionError("DRY RUN violated: a real HTTP request was attempted")


class FakeCoordinator:
    def __init__(self, client):
        self.client = client
        self.children = [{"id": 99, "name": "Testkind"}]

    def cached_pickup_persons(self):
        return [{"Id": 7001, "Name": "Erika Beispiel"}]


class FakeConfigEntry:
    def __init__(self, entry_id, runtime_data):
        self.entry_id = entry_id
        self.runtime_data = runtime_data
        self.data = {"username": "user"}


@pytest.fixture
def env(monkeypatch):
    hass = core_mod.HomeAssistant()
    client = api_mod.LkosKitaApiClient(NoNetworkSession(), "user", "pass", session_token="tok")
    hass.config_entries._entries["entryA"] = FakeConfigEntry("entryA", FakeCoordinator(client))
    bodies = []
    original = client.build_request_preview

    def spy(method, path, json_body=None, params=None):
        bodies.append(json_body)
        return original(method, path, json_body=json_body, params=params)

    async def boom(*a, **k):
        raise AssertionError("real _request called")

    monkeypatch.setattr(client, "build_request_preview", spy)
    monkeypatch.setattr(client, "_request", boom)
    monkeypatch.setattr(
        services_mod,
        "_resolve_target",
        lambda h, device_id: services_mod._resolve_target_by_identifier(h, "entryA", "entryA"),
    )
    monkeypatch.setattr(services_mod, "_today", lambda: date(2026, 12, 21))
    services_mod.async_setup_services(hass)
    return hass, bodies


async def _call(hass, service, data):
    await hass.services.async_call("lkos_kita", service, data)


class TestAbholungHandler:
    async def test_date_optional_defaults_to_today(self, env):
        hass, bodies = env
        await _call(hass, "abholung_dry_run", {"device_id": "d", "alternate": "Oma", "arrive": "07:45"})
        assert bodies[0]["Arrive"] == "2026-12-21T07:45:00"

    async def test_time_selector_format_hh_mm_ss_accepted(self, env):
        hass, bodies = env
        await _call(
            hass,
            "abholung_dry_run",
            {"device_id": "d", "date": "2026-12-22", "alternate": "Oma",
             "arrive": "07:45:00", "leave": "15:30:00"},
        )
        assert bodies[0]["Arrive"] == "2026-12-22T07:45:00"
        assert bodies[0]["Leave"] == "2026-12-22T15:30:00"

    @pytest.mark.parametrize("bad", ["7:45", "25:00", "07:60:00", "abc"])
    async def test_bad_time_german_error(self, env, bad):
        hass, bodies = env
        with pytest.raises(ServiceValidationError, match="Format HH:MM"):
            await _call(hass, "abholung_dry_run", {"device_id": "d", "alternate": "Oma", "arrive": bad})
        assert bodies == []

    async def test_old_call_still_works(self, env):
        hass, bodies = env
        await _call(
            hass,
            "abholung_dry_run",
            {"device_id": "d", "date": "2026-12-22", "person": "Erika Beispiel",
             "arrive": "08:00", "leave": "16:00", "comment": "x"},
        )
        assert bodies[0]["ProxyId"] == 7001
        assert len(hass.notifications) == 1


class TestKrankmeldungHandler:
    async def test_dates_optional_default_today(self, env):
        hass, bodies = env
        await _call(hass, "krankmeldung_dry_run", {"device_id": "d", "type": "DayOff"})
        assert bodies[0]["FirstAbsentDay"] == "2026-12-21T00:00:00"
        assert bodies[0]["LastAbsentDay"] == "2026-12-21T00:00:00"

    async def test_bis_defaults_to_von(self, env):
        hass, bodies = env
        await _call(
            hass, "krankmeldung_dry_run",
            {"device_id": "d", "type": "DayOff", "first_absent_day": "2026-12-23"},
        )
        assert bodies[0]["LastAbsentDay"] == "2026-12-23T00:00:00"

    async def test_bis_before_von_german_error(self, env):
        hass, bodies = env
        with pytest.raises(ServiceValidationError, match="nicht vor"):
            await _call(
                hass, "krankmeldung_dry_run",
                {"device_id": "d", "type": "DayOff",
                 "first_absent_day": "2026-12-23", "last_absent_day": "2026-12-22"},
            )
        assert bodies == []

    async def test_unknown_cause_german_error(self, env):
        hass, bodies = env
        with pytest.raises(ServiceValidationError, match="Unbekannter Grund"):
            await _call(
                hass, "krankmeldung_dry_run",
                {"device_id": "d", "type": "Illness", "cause": "Schnupfen erfunden"},
            )
        assert bodies == []

    async def test_old_call_still_works(self, env):
        hass, bodies = env
        await _call(
            hass, "krankmeldung_dry_run",
            {"device_id": "d", "first_absent_day": "2026-12-21",
             "last_absent_day": "2026-12-22", "cause": "Erkältung", "comment": "c"},
        )
        assert bodies[0]["Type"] == "Illness"
        assert bodies[0]["Cause"] == const_mod.KRANKMELDUNG_CAUSE_API["Erkältung"]


class TestCheckinHandler:
    async def test_date_defaults_today_and_message_required(self, env):
        hass, bodies = env
        await _call(hass, "send_checkin_message", {"device_id": "d", "message": "Hallo"})
        assert len(bodies) == 1
        assert len(hass.notifications) == 1
