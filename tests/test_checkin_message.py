"""Tests fuer die Check-in Nachricht (Tagesmitteilung an die Kita), 0.43.0.

Sensor (lesend, ohne neuen Abruf) + Helfer/Button/Service als reiner DRY RUN.
Alle Namen/Ids/Texte sind erfunden. Es darf nie ein HTTP-Request entstehen.
"""
import json
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
sensor_mod = sys.modules["custom_components.lkos_kita.sensor"]
date_mod = sys.modules["custom_components.lkos_kita.date"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
exc_mod = sys.modules["homeassistant.exceptions"]
dt_util = sys.modules["homeassistant.util.dt"]
cm_mod = sys.modules["custom_components.lkos_kita.checkin_message"]

HomeAssistant = core_mod.HomeAssistant
ServiceValidationError = exc_mod.ServiceValidationError
BERLIN = ZoneInfo("Europe/Berlin")
TODAY = date(2026, 12, 22)


@pytest.fixture(autouse=True)
def _berlin_today(monkeypatch):
    """HA-Zeitzone Europe/Berlin, heute = 22.12.2026 (08:00 lokal)."""
    monkeypatch.setattr(dt_util, "DEFAULT_TIME_ZONE", BERLIN)
    fixed = datetime(2026, 12, 22, 8, 0, tzinfo=BERLIN)
    monkeypatch.setattr(dt_util, "now", lambda: fixed)


# ------------------------------------------------------------------ Sensor


class _Coord:
    def __init__(self, data):
        self.data = data
        self._children = []

    @property
    def children(self):
        return list(self._children)


def _sensor(raw, child=None):
    data = {"daily_messages": raw}
    if child:
        data = {"children": {str(child["id"]): {"daily_messages": raw}}}
    return sensor_mod.LkosKitaCheckinMessageSensor(
        _Coord(data), sensor_mod.CHECKIN_MESSAGE_DESCRIPTION, "user", "entryA", child=child
    )


class TestSensor:
    def test_today_message(self):
        s = _sensor([{"Date": "2026-12-22T00:00:00", "Message": "Bringe Oma mit", "UserId": 9}])
        assert s.native_value == "Bringe Oma mit"
        assert s.extra_state_attributes == {"message_date": "2026-12-22", "full_text": "Bringe Oma mit"}

    def test_none_when_only_other_days(self):
        s = _sensor([{"Date": "2026-12-21T00:00:00", "Message": "gestern"},
                     {"Date": "2026-12-23T00:00:00", "Message": "morgen"}])
        assert s.native_value == "keine"
        assert s.extra_state_attributes == {}

    @pytest.mark.parametrize("raw", [None, [], "kaputt", {}, [5, None, "x"], [{"Date": "2026-12-22"}]])
    def test_none_for_missing_or_malformed(self, raw):
        assert _sensor(raw).native_value == "keine"

    def test_state_truncated_full_text_kept(self):
        long = "x" * 400
        s = _sensor([{"Date": "2026-12-22T00:00:00", "Message": long}])
        assert len(s.native_value) == 255
        assert s.extra_state_attributes["full_text"] == long

    def test_case_insensitive_keys(self):
        s = _sensor([{"date": "2026-12-22T00:00:00", "MESSAGE": "klein"}])
        assert s.native_value == "klein"

    def test_timezone_berlin_utc_evening_is_next_local_day(self):
        # 21.12. 23:30 UTC = 22.12. 00:30 Berlin -> heute
        s = _sensor([{"Date": "2026-12-21T23:30:00Z", "Message": "lokal heute"}])
        assert s.native_value == "lokal heute"
        # 22.12. 23:30 UTC = 23.12. 00:30 Berlin -> nicht heute
        s = _sensor([{"Date": "2026-12-22T23:30:00Z", "Message": "morgen lokal"}])
        assert s.native_value == "keine"

    def test_multichild_reads_own_payload(self):
        s = _sensor([{"Date": "2026-12-22T00:00:00", "Message": "zweites Kind"}], child={"id": 5, "name": "Lena"})
        assert s.native_value == "zweites Kind"

    def test_name_key_and_translation(self):
        d = sensor_mod.CHECKIN_MESSAGE_DESCRIPTION
        assert d.key == "checkin_message_today"
        assert d.translation_key == "checkin_message_today"
        assert d.name == "Check-in Nachricht heute"
        assert (sensor_mod.LkosKitaCheckinMessageSensor, d) in sensor_mod._EXTRA_PER_CHILD_ENTITIES
        assert _sensor([]) ._attr_unique_id == "entryA_checkin_message_today"

    def test_pure_helper_picks_latest_of_today(self):
        raw = [{"Date": "2026-12-22T07:00:00", "Message": "alt"}, {"Date": "2026-12-22T09:00:00", "Message": "neu"}]
        assert cm_mod.todays_checkin_message(raw)["text"] == "neu"


# ------------------------------------------------------------------ Dry run infrastructure


class NoNetworkSession:
    posts = 0

    def request(self, *args, **kwargs):
        type(self).posts += 1
        raise AssertionError("DRY RUN violated: a real HTTP request was attempted")


class FakeCoordinator:
    def __init__(self, client, children):
        self.client = client
        self._children = children

    @property
    def children(self):
        return list(self._children)

    def async_add_listener(self, cb):
        return lambda: None


class FakeConfigEntry:
    def __init__(self, entry_id, runtime_data, data=None):
        self.entry_id = entry_id
        self.runtime_data = runtime_data
        self.data = data or {}


def _child(id_, name="Max"):
    return {"id": id_, "institution_id": None, "name": name}


def _setup(children=None):
    children = children or [_child(99)]
    hass = HomeAssistant()
    client = api_mod.LkosKitaApiClient(NoNetworkSession(), "user", "pass", session_token="tok123")
    coord = FakeCoordinator(client, children)
    hass.config_entries._entries["entryA"] = FakeConfigEntry("entryA", coord, data={"username": "user"})
    return hass, client, coord


class Helpers:
    def __init__(self, hass, child=None):
        kw = {"child": child} if child else {"legacy_child_name": "Max"}
        self.text = text_mod.LkosKitaCheckinMessageText(hass, "entryA", "user", **kw)
        self.datum = date_mod.LkosKitaCheckinMessageDatumDate(hass, "entryA", "user", **kw)
        self.button = button_mod.LkosKitaCheckinMessageButton("entryA", "user", **kw)
        self.button.hass = hass


async def _dry(hass, message="Heute frueher abholen", day=TODAY, identifier="entryA"):
    await services_mod.async_checkin_message_dry_run_for_identifier(
        hass, "entryA", identifier, message=message, day=day
    )


# ------------------------------------------------------------------ Helfer


class TestHelpers:
    def test_defaults_names_ids(self):
        hass, _c, _co = _setup()
        h = Helpers(hass)
        assert h.text.native_value == ""
        assert h.datum.native_value == TODAY
        assert text_mod.CHECKIN_MESSAGE_TEXT_DESCRIPTION.name == "Check-in Nachricht Text"
        assert date_mod.CHECKIN_MESSAGE_DATUM_DESCRIPTION.name == "Check-in Nachricht Datum"
        assert button_mod.CHECKIN_MESSAGE_BUTTON_DESCRIPTION.name == "Check-in Nachricht melden"
        names = [
            sensor_mod.CHECKIN_MESSAGE_DESCRIPTION.name,
            text_mod.CHECKIN_MESSAGE_TEXT_DESCRIPTION.name,
            date_mod.CHECKIN_MESSAGE_DATUM_DESCRIPTION.name,
            button_mod.CHECKIN_MESSAGE_BUTTON_DESCRIPTION.name,
        ]
        assert all(n.startswith("Check-in Nachricht") for n in names)
        assert not any(ch.isdigit() for n in names for ch in n)
        assert h.text._attr_unique_id == "entryA_checkin_message_text"
        assert h.datum._attr_unique_id == "entryA_checkin_message_datum"
        assert h.button._attr_unique_id == "entryA_checkin_message_dry_run_senden"
        assert h.text._attr_native_max == const_mod.CHECKIN_MESSAGE_MAX_LENGTH == 500

    def test_existing_unique_ids_unchanged(self):
        hass, _c, coord = _setup()
        a = date_mod.LkosKitaAbholungDatumDate(hass, "entryA", "user", legacy_child_name="Max")
        assert a._attr_unique_id == "entryA_abholung_datum"
        assert sensor_mod.LAST_MESSAGE_DESCRIPTION.key == "last_message"

    def test_registered_under_own_kinds_only(self):
        hass, _c, _co = _setup()
        Helpers(hass)
        reg = entity_mod.get_krankmeldung_helpers(hass, "entryA", "entryA")
        assert set(reg) == set(entity_mod.CHECKIN_MESSAGE_HELPER_KINDS)

    async def test_midnight_reset_and_no_restore(self):
        hass, _c, _co = _setup()
        h = Helpers(hass)
        h.datum.hass = hass
        regs = sys.modules["homeassistant.helpers.event"].TIME_CHANGE_REGISTRATIONS
        regs.clear()
        h.datum._mock_last_state = sys.modules["homeassistant.helpers.restore_state"].State("2030-01-01")
        await h.datum.async_added_to_hass()
        assert h.datum.native_value == TODAY
        await h.datum.async_set_value(TODAY + timedelta(days=9))
        regs[0][1](None)
        assert h.datum.native_value == TODAY


# ------------------------------------------------------------------ Validierung


def _key(excinfo):
    return excinfo.value.translation_key


class TestValidation:
    async def test_valid(self):
        hass, _c, _co = _setup()
        await _dry(hass)
        assert len(hass.notifications) == 1

    @pytest.mark.parametrize("msg", ["", "   ", None])
    async def test_empty_rejected(self, msg):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError) as ei:
            await _dry(hass, message=msg)
        assert _key(ei) == "checkin_message_empty"
        assert getattr(hass, "notifications", []) == []

    async def test_length_limit(self):
        hass, _c, _co = _setup()
        await _dry(hass, message="a" * 500)
        with pytest.raises(ServiceValidationError) as ei:
            await _dry(hass, message="a" * 501)
        assert _key(ei) == "checkin_message_too_long"
        assert ei.value.translation_placeholders == {"max": "500"}

    def test_limit_is_integration_guard_not_app_limit(self):
        import json
        base = "custom_components/lkos_kita/"
        for f in ("strings.json", "translations/de.json", "translations/en.json"):
            msg = json.load(open(base + f))["exceptions"]["checkin_message_too_long"]["message"]
            assert "Schutzgrenze" in msg or "safety limit" in msg.lower()
            assert "App" not in msg
        assert "Schutzgrenze" in open(base + "const.py").read()

    async def test_past_rejected_today_ok(self):
        hass, _c, _co = _setup()
        await _dry(hass, day=TODAY)
        with pytest.raises(ServiceValidationError) as ei:
            await _dry(hass, day=TODAY - timedelta(days=1))
        assert _key(ei) == "checkin_message_date_past"

    async def test_past_uses_berlin_not_system_time(self, monkeypatch):
        # 22.12. 00:30 Berlin: gestern (21.12.) ist Vergangenheit, heute erlaubt
        late = datetime(2026, 12, 22, 0, 30, tzinfo=BERLIN)
        monkeypatch.setattr(dt_util, "now", lambda: late)
        hass, _c, _co = _setup()
        await _dry(hass, day=date(2026, 12, 22))
        with pytest.raises(ServiceValidationError):
            await _dry(hass, day=date(2026, 12, 21))


# ------------------------------------------------------------------ Preview / kein POST


class TestPreview:
    def _spy(self, monkeypatch, client):
        cap = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            cap["preview"] = original(method, path, json_body=json_body, params=params)
            return cap["preview"]

        monkeypatch.setattr(client, "build_request_preview", spy)
        return cap

    async def test_body_keys_exact_and_no_http(self, monkeypatch):
        hass, client, _co = _setup()
        cap = self._spy(monkeypatch, client)
        await _dry(hass, message="Hallo", day=date(2026, 12, 22))
        assert set(cap["preview"]["body"]) == {"Message", "UserId", "Date"}
        assert cap["preview"]["body"]["Date"] == "2026-12-22T00:00:00"
        assert "Z" not in cap["preview"]["body"]["Date"] and "+" not in cap["preview"]["body"]["Date"]

    def test_payload_builder_keys(self):
        body = cm_mod.build_checkin_message_payload("x", 7, date(2026, 12, 24))
        assert body == {"Message": "x", "UserId": 7, "Date": "2026-12-24T00:00:00"}

    async def test_body_and_notification(self, monkeypatch):
        hass, client, _co = _setup()
        cap = self._spy(monkeypatch, client)
        await _dry(hass, message="  Bitte Jacke einpacken ", day=date(2026, 12, 23))
        p = cap["preview"]
        assert p["method"] == "POST" and p["url"].endswith("/users/99/dailymessages")
        assert p["body"] == {"Message": "Bitte Jacke einpacken", "UserId": 99, "Date": "2026-12-23T00:00:00"}
        n = hass.notifications[0]
        assert "DRY RUN" in n["title"]
        assert "Bitte Jacke einpacken" in n["message"]
        assert "nicht live bestätigt" in n["message"].lower()
        assert "es wird nichts gesendet" in n["message"]
        assert "tok123" not in n["message"]

    async def test_no_http_post_ever(self, monkeypatch):
        hass, client, coord = _setup()
        NoNetworkSession.posts = 0

        async def boom(*a, **k):
            raise AssertionError("real _request called")

        monkeypatch.setattr(client, "_request", boom)
        h = Helpers(hass)
        await h.text.async_set_value("Hallo Kita")
        await h.button.async_press()
        await _dry(hass)
        assert NoNetworkSession.posts == 0
        assert len(hass.notifications) == 2
        # kein Sende-Pfad im API-Client
        assert not hasattr(client, "post_daily_message")
        assert not hasattr(client, "send_checkin_message")


# ------------------------------------------------------------------ Button


class TestButton:
    async def test_press_resets_helpers(self):
        hass, _c, _co = _setup()
        h = Helpers(hass)
        await h.text.async_set_value("Text eins")
        await h.datum.async_set_value(TODAY + timedelta(days=2))
        await h.button.async_press()
        assert len(hass.notifications) == 1
        assert h.text.native_value == ""
        assert h.datum.native_value == TODAY

    async def test_validation_error_keeps_inputs(self):
        hass, _c, _co = _setup()
        h = Helpers(hass)
        await h.datum.async_set_value(TODAY + timedelta(days=3))
        with pytest.raises(ServiceValidationError):
            await h.button.async_press()  # leerer Text
        assert h.datum.native_value == TODAY + timedelta(days=3)

    async def test_past_date_keeps_inputs(self):
        hass, _c, _co = _setup()
        h = Helpers(hass)
        await h.text.async_set_value("bleibt")
        await h.datum.async_set_value(TODAY - timedelta(days=1))
        with pytest.raises(ServiceValidationError):
            await h.button.async_press()
        assert h.text.native_value == "bleibt"

    async def test_missing_helpers(self):
        hass, _c, _co = _setup()
        b = button_mod.LkosKitaCheckinMessageButton("entryA", "user", legacy_child_name="Max")
        b.hass = hass
        with pytest.raises(ServiceValidationError) as ei:
            await b.async_press()
        assert _key(ei) == "checkin_message_helpers_missing"

    async def test_multichild_isolated(self):
        children = [_child(99), _child(5, "Lena")]
        hass, client, _co = _setup(children)
        bodies = []
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            bodies.append((path, json_body))
            return original(method, path, json_body=json_body, params=params)

        client.build_request_preview = spy
        a = Helpers(hass)
        b = Helpers(hass, child=children[1])
        await a.text.async_set_value("fuer Max")
        await b.text.async_set_value("fuer Lena")
        await b.button.async_press()
        assert bodies == [("/users/5/dailymessages", {"Message": "fuer Lena", "UserId": 5, "Date": "2026-12-22T00:00:00"})]
        assert a.text.native_value == "fuer Max"  # unberuehrt
        assert b.text.native_value == ""


# ------------------------------------------------------------------ Service


class TestService:
    def test_registered(self):
        hass, _c, _co = _setup()
        services_mod.async_setup_services(hass)
        assert hass.services.has_service("lkos_kita", "send_checkin_message")
        assert hass.services.has_service("lkos_kita", "abholung_dry_run")

    def test_services_yaml_documents_service(self):
        text = (sys.modules["custom_components.lkos_kita.const"].__file__.rsplit("/", 1)[0] + "/services.yaml")
        content = open(text, encoding="utf-8").read()
        assert "send_checkin_message:" in content

    async def test_service_equals_button(self, monkeypatch):
        hass, client, _co = _setup()
        monkeypatch.setattr(
            services_mod, "_resolve_target",
            lambda h, device_id: services_mod._resolve_target_by_identifier(h, "entryA", "entryA"),
        )
        h = Helpers(hass)
        await h.text.async_set_value("Gleicher Text")
        await h.button.async_press()
        call = core_mod.ServiceCall(
            hass, "lkos_kita", "send_checkin_message",
            services_mod.CHECKIN_MESSAGE_SERVICE_SCHEMA(
                {"device_id": "dev1", "message": "Gleicher Text", "date": TODAY.isoformat()}
            ),
        )
        await services_mod._async_handle_send_checkin_message(call)
        assert hass.notifications[0]["message"] == hass.notifications[1]["message"]

    async def test_service_date_optional_defaults_today(self, monkeypatch):
        hass, _c, _co = _setup()
        monkeypatch.setattr(
            services_mod, "_resolve_target",
            lambda h, device_id: services_mod._resolve_target_by_identifier(h, "entryA", "entryA"),
        )
        call = core_mod.ServiceCall(
            hass, "lkos_kita", "send_checkin_message",
            services_mod.CHECKIN_MESSAGE_SERVICE_SCHEMA({"device_id": "d", "message": "Hi"}),
        )
        await services_mod._async_handle_send_checkin_message(call)
        assert '"Date": "2026-12-22T00:00:00"' in hass.notifications[0]["message"]

    async def test_service_bad_date(self):
        hass, _c, _co = _setup()
        call = core_mod.ServiceCall(
            hass, "lkos_kita", "send_checkin_message",
            services_mod.CHECKIN_MESSAGE_SERVICE_SCHEMA({"device_id": "d", "message": "Hi", "date": "morgen"}),
        )
        with pytest.raises(ServiceValidationError) as ei:
            await services_mod._async_handle_send_checkin_message(call)
        assert _key(ei) == "checkin_message_date_invalid"


# ------------------------------------------------------------------ Uebersetzungen


class TestTranslations:
    def _load(self, name):
        base = const_mod.__file__.rsplit("/", 1)[0]
        return json.load(open(f"{base}/{name}", encoding="utf-8"))

    @pytest.mark.parametrize("name", ["strings.json", "translations/de.json", "translations/en.json"])
    def test_keys_present(self, name):
        d = self._load(name)
        assert d["entity"]["sensor"]["checkin_message_today"]["name"]
        assert d["entity"]["text"]["checkin_message_text"]["name"]
        assert d["entity"]["date"]["checkin_message_datum"]["name"]
        assert d["entity"]["button"]["checkin_message_dry_run_senden"]["name"]
        for key in ("checkin_message_empty", "checkin_message_too_long", "checkin_message_date_past",
                    "checkin_message_date_invalid", "checkin_message_helpers_missing"):
            assert d["exceptions"][key]["message"]

    def test_german_names(self):
        d = self._load("translations/de.json")["entity"]
        assert d["sensor"]["checkin_message_today"]["name"] == "Check-in Nachricht heute"
        assert d["text"]["checkin_message_text"]["name"] == "Check-in Nachricht Text"
        assert d["date"]["checkin_message_datum"]["name"] == "Check-in Nachricht Datum"
        assert d["button"]["checkin_message_dry_run_senden"]["name"] == "Check-in Nachricht melden"
