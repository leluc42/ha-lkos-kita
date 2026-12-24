"""Tests for the Abholung (deviating pickup) dry run: helper entities, button, service.

DRY RUN ONLY: no real HTTP request may ever happen. All names/ids are invented.
"""
import json
import sys
from datetime import date, time as dtime, timedelta

import pytest

const_mod = sys.modules["custom_components.lkos_kita.const"]
services_mod = sys.modules["custom_components.lkos_kita.services"]
select_mod = sys.modules["custom_components.lkos_kita.select"]
date_mod = sys.modules["custom_components.lkos_kita.date"]
text_mod = sys.modules["custom_components.lkos_kita.text"]
button_mod = sys.modules["custom_components.lkos_kita.button"]
time_mod = sys.modules["custom_components.lkos_kita.time"]
entity_mod = sys.modules["custom_components.lkos_kita.entity"]
pickups_mod = sys.modules["custom_components.lkos_kita.pickups"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
exc_mod = sys.modules["homeassistant.exceptions"]

HomeAssistant = core_mod.HomeAssistant
LkosKitaApiClient = api_mod.LkosKitaApiClient
ServiceValidationError = exc_mod.ServiceValidationError
NO_PERSON = const_mod.ABHOLUNG_NO_PERSON

PERSONS = [
    {"id": 7001, "name": "Erika Beispiel", "ProfileImageId": 1},
    {"id": 7002, "name": "Otto Muster", "ProfileImageId": 2},
]


class NoNetworkSession:
    def request(self, *args, **kwargs):
        raise AssertionError("DRY RUN violated: a real HTTP request was attempted")


class FakeCoordinator:
    def __init__(self, client, children, persons=PERSONS):
        self.client = client
        self._children = children
        self.persons = persons
        self.listeners = []

    @property
    def children(self):
        return list(self._children)

    def cached_pickup_persons(self):
        return self.persons

    def async_add_listener(self, update_callback):
        self.listeners.append(update_callback)
        return lambda: self.listeners.remove(update_callback)


class FakeConfigEntry:
    def __init__(self, entry_id, runtime_data, data=None):
        self.entry_id = entry_id
        self.runtime_data = runtime_data
        self.data = data or {}


def _child(id_, name="Max"):
    return {"id": id_, "institution_id": None, "name": name}


def _setup(persons=PERSONS, children=None):
    children = children or [_child(99)]
    hass = HomeAssistant()
    client = LkosKitaApiClient(NoNetworkSession(), "user", "pass", session_token="tok123")
    coordinator = FakeCoordinator(client, children, persons)
    hass.config_entries._entries["entryA"] = FakeConfigEntry(
        "entryA", coordinator, data={"username": "user"}
    )
    return hass, client, coordinator


class Child:
    """All six helpers + button of one legacy child."""

    def __init__(self, hass, coordinator, child=None):
        kw = {"child": child} if child else {"legacy_child_name": "Max"}
        self.datum = date_mod.LkosKitaAbholungDatumDate(hass, "entryA", "user", **kw)
        self.person = select_mod.LkosKitaAbholungPersonSelect(
            hass, "entryA", "user", coordinator=coordinator, **kw
        )
        self.freitext = text_mod.LkosKitaAbholungFreitextText(hass, "entryA", "user", **kw)
        self.kommentar = text_mod.LkosKitaAbholungKommentarText(hass, "entryA", "user", **kw)
        self.ankunft = time_mod.LkosKitaAbholungBringzeitTime(hass, "entryA", "user", **kw)
        self.abholzeit = time_mod.LkosKitaAbholungAbholzeitTime(hass, "entryA", "user", **kw)
        self.button = button_mod.LkosKitaAbholungDryRunButton("entryA", "user", **kw)
        self.button.hass = hass

    @property
    def all(self):
        return [self.datum, self.person, self.freitext, self.kommentar, self.ankunft, self.abholzeit]


def _tomorrow():
    return date.today() + timedelta(days=1)


def _service_kwargs(**over):
    kw = dict(day=_tomorrow(), person=None, alternate="Oma Beispiel", comment=None, arrive=None, leave=None)
    kw.update(over)
    return kw


async def _dry(hass, **over):
    await services_mod.async_abholung_dry_run_for_identifier(
        hass, "entryA", "entryA", **_service_kwargs(**over)
    )


# ---------------------------------------------------------------- defaults


class TestDefaults:
    def test_defaults(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        assert ch.datum.native_value == date.today()
        assert ch.person.current_option == NO_PERSON
        for e in (ch.freitext, ch.kommentar):
            assert e.native_value == ""
        assert ch.ankunft.native_value is None and ch.abholzeit.native_value is None

    def test_names_share_prefix_and_ids_stable(self):
        names = [
            date_mod.ABHOLUNG_DATUM_DESCRIPTION.name,
            select_mod.ABHOLUNG_PERSON_DESCRIPTION.name,
            text_mod.ABHOLUNG_FREITEXT_DESCRIPTION.name,
            text_mod.ABHOLUNG_KOMMENTAR_DESCRIPTION.name,
            time_mod.BRINGZEIT_DESCRIPTION.name,
            time_mod.ABHOLZEIT_DESCRIPTION.name,
            button_mod.ABHOLUNG_BUTTON_DESCRIPTION.name,
        ]
        assert names == [
            "Datum",
            "Person",
            "Freitext",
            "Kommentar",
            "Bringzeit",
            "Abholzeit",
            "Melden",
        ]
        # display name only: key (entity_id/unique_id basis) stays stable
        assert time_mod.BRINGZEIT_DESCRIPTION.key == "abholung_ankunft"
        hass, _c, coord = _setup()
        assert Child(hass, coord).ankunft._attr_unique_id == "entryA_abholung_ankunft_time"

    def test_unique_ids_distinct_per_child(self):
        hass, _c, coord = _setup()
        a = Child(hass, coord)
        b = Child(hass, coord, child=_child(5, "Lena"))
        ids = {e._attr_unique_id for e in a.all + b.all}
        assert len(ids) == 12
        assert "entryA_abholung_datum" in ids and "entryA_5_abholung_person" in ids

    def test_krankmeldung_registry_untouched(self):
        hass, _c, coord = _setup()
        Child(hass, coord)
        helpers = entity_mod.get_krankmeldung_helpers(hass, "entryA", "entryA")
        assert "typ" not in helpers and "abholung_datum" in helpers


# ---------------------------------------------------------------- select


class TestPersonSelect:
    def test_options_from_cached_list(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        assert ch.person.options == [NO_PERSON, "Erika Beispiel", "Otto Muster", "other"]

    def test_options_change_with_list(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        coord.persons = [{"id": 1, "name": "Neue Person"}]
        assert ch.person.options == [NO_PERSON, "Neue Person", "other"]

    @pytest.mark.parametrize("raw", [None, [], "kaputt", [{"name": "ohne id"}]])
    def test_fail_open_only_no_selection(self, raw):
        hass, _c, coord = _setup(persons=raw)
        ch = Child(hass, coord)
        assert ch.person.options == [NO_PERSON, "other"]

    async def test_selection_dropped_when_person_vanishes(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ch.person.hass = hass
        await ch.person.async_added_to_hass()
        await ch.person.async_select_option("Otto Muster")
        coord.persons = [PERSONS[0]]
        for listener in coord.listeners:
            listener()
        assert ch.person.current_option == NO_PERSON

    async def test_select_rejects_unknown_option(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        with pytest.raises(ServiceValidationError):
            await ch.person.async_select_option("Unbekannt")

    def test_no_id_in_attributes(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        dumped = json.dumps(getattr(ch.person, "extra_state_attributes", None) or {})
        assert "7001" not in dumped and "7002" not in dumped


# ---------------------------------------------------------------- midnight / no restore


class TestMidnightAndRestore:
    async def test_date_midnight_reset_and_no_restore(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        ch.datum.hass = hass
        regs = sys.modules["homeassistant.helpers.event"].TIME_CHANGE_REGISTRATIONS
        regs.clear()
        ch.datum._mock_last_state = sys.modules["homeassistant.helpers.restore_state"].State(
            "2030-01-01"
        )
        await ch.datum.async_added_to_hass()
        assert ch.datum.native_value == date.today()
        await ch.datum.async_set_value(date.today() + timedelta(days=9))
        assert len(regs) == 1 and regs[0][2] == {"hour": 0, "minute": 0, "second": 5}
        regs[0][1](None)
        assert ch.datum.native_value == date.today()


# ---------------------------------------------------------------- validation


class TestValidation:
    async def test_valid_free_text_today(self):
        hass, _c, _co = _setup()
        await _dry(hass, day=date.today())
        assert len(hass.notifications) == 1

    async def test_valid_max_future_edge(self):
        hass, _c, _co = _setup()
        await _dry(hass, day=date.today() + timedelta(days=60))
        assert len(hass.notifications) == 1

    async def test_past_rejected(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="Vergangenheit"):
            await _dry(hass, day=date.today() - timedelta(days=1))
        assert getattr(hass, "notifications", []) == []

    async def test_too_far_future_rejected(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="60"):
            await _dry(hass, day=date.today() + timedelta(days=61))

    async def test_neither_person_nor_text(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="Abholperson auswählen oder"):
            await _dry(hass, alternate=None)

    async def test_blank_text_counts_as_empty(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError):
            await _dry(hass, alternate="   ")

    async def test_both_person_and_text(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="nicht beides"):
            await _dry(hass, person="Erika Beispiel", alternate="Oma")

    async def test_unknown_person_rejected(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="Liste"):
            await _dry(hass, person="Niemand", alternate=None)

    @pytest.mark.parametrize("value", ["8:00", "24:00", "12:60", "abc", "08:0", "08:00:60", "08:00:0"])
    async def test_bad_times_rejected(self, value):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="HH:MM"):
            await _dry(hass, arrive=value)
        with pytest.raises(ServiceValidationError, match="HH:MM"):
            await _dry(hass, leave=value)

    @pytest.mark.parametrize("value", ["00:00", "23:59", "07:30", "", "08:00:00"])
    async def test_good_times_accepted(self, value):
        hass, _c, _co = _setup()
        await _dry(hass, arrive=value)

    async def test_leave_before_arrive_rejected(self):
        hass, _c, _co = _setup()
        with pytest.raises(ServiceValidationError, match="nicht vor"):
            await _dry(hass, arrive="09:00", leave="08:59")

    async def test_leave_equal_arrive_ok(self):
        hass, _c, _co = _setup()
        await _dry(hass, arrive="09:00", leave="09:00")

    async def test_only_leave_set_ok(self):
        hass, _c, _co = _setup()
        await _dry(hass, leave="08:00")


# ---------------------------------------------------------------- preview / dry run


class TestPreview:
    def _spy(self, monkeypatch, client):
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            captured["preview"] = original(method, path, json_body=json_body, params=params)
            return captured["preview"]

        monkeypatch.setattr(client, "build_request_preview", spy)
        return captured

    async def test_person_body_exact(self, monkeypatch):
        hass, client, _co = _setup()
        cap = self._spy(monkeypatch, client)
        day = date(2026, 12, 21)  # Monday
        monkeypatch.setattr(services_mod, "_today", lambda: date(2026, 12, 18))
        await _dry(
            hass,
            day=day,
            person="Otto Muster",
            alternate=None,
            comment="Bitte klingeln",
            arrive="07:45",
            leave="15:30",
        )
        p = cap["preview"]
        assert p["method"] == "POST"
        assert p["url"].endswith("/users/99/schedule/overrides")
        assert p["body"] == {
            "Id": 0,
            "Type": "Pickup",
            "DayOfTheWeek": 0,
            "Arrive": "2026-12-21T07:45:00",
            "Leave": "2026-12-21T15:30:00",
            "ProxyId": 7002,
            "Comment": "Bitte klingeln",
        }

    async def test_free_text_body_exact_no_nulls_proxy_zero(self, monkeypatch):
        hass, client, _co = _setup()
        cap = self._spy(monkeypatch, client)
        monkeypatch.setattr(services_mod, "_today", lambda: date(2026, 12, 18))
        await _dry(hass, day=date(2026, 12, 20), alternate="  Oma Beispiel ")
        body = cap["preview"]["body"]
        assert body == {
            "Id": 0,
            "Type": "Pickup",
            "DayOfTheWeek": 0,
            "ProxyId": 0,
            "Alternate": "Oma Beispiel",
            "Comment": "",
        }
        assert None not in body.values()
        assert "BusName" not in body and "Name" not in body

    async def test_person_name_not_in_body(self, monkeypatch):
        hass, client, _co = _setup()
        cap = self._spy(monkeypatch, client)
        await _dry(hass, person="Erika Beispiel", alternate=None)
        assert "Erika Beispiel" not in str(cap["preview"]["body"])
        assert "Erika Beispiel" in hass.notifications[0]["message"]

    async def test_notification_marks_dry_run_assumptions_and_hides_proxy_id(self):
        hass, _c, _co = _setup()
        await _dry(hass, person="Otto Muster", alternate=None)
        n = hass.notifications[0]
        assert "DRY RUN" in n["title"]
        assert "Otto Muster" in n["message"]
        assert "7002" not in n["message"]
        assert "tok123" not in n["message"]
        assert "Nicht live bestätigt" in n["message"]
        assert "Server-Formular" in n["message"]
        assert "Altpfad der App, Server-Akzeptanz unbestätigt" in n["message"]
        assert "saveAttendanceForm" in n["message"] and "HAR nötig" in n["message"]
        assert "Sonntag" not in n["message"]

    async def test_no_real_request(self, monkeypatch):
        hass, client, _co = _setup()

        async def boom(*a, **k):
            raise AssertionError("real _request called")

        monkeypatch.setattr(client, "_request", boom)
        await _dry(hass, person="Erika Beispiel", alternate=None)  # NoNetworkSession also guards
        assert len(hass.notifications) == 1


# ---------------------------------------------------------------- button


class TestButton:
    async def test_press_uses_current_values_and_resets(self, monkeypatch):
        hass, client, coord = _setup()
        ch = Child(hass, coord)
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            captured["body"] = json_body
            return original(method, path, json_body=json_body, params=params)

        monkeypatch.setattr(client, "build_request_preview", spy)
        await ch.datum.async_set_value(_tomorrow())
        await ch.person.async_select_option("Erika Beispiel")
        await ch.kommentar.async_set_value("Test")
        await ch.ankunft.async_set_value(dtime(8, 0))
        await ch.abholzeit.async_set_value(dtime(16, 0))
        await ch.button.async_press()
        assert captured["body"]["ProxyId"] == 7001
        assert captured["body"]["Comment"] == "Test"
        assert captured["body"]["Arrive"].endswith("T08:00:00")
        assert len(hass.notifications) == 1
        assert ch.datum.native_value == date.today()
        assert ch.person.current_option == NO_PERSON
        for e in (ch.freitext, ch.kommentar):
            assert e.native_value == ""
        assert ch.ankunft.native_value is None and ch.abholzeit.native_value is None

    async def test_validation_error_keeps_inputs(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        await ch.kommentar.async_set_value("bleibt")
        with pytest.raises(ServiceValidationError):
            await ch.button.async_press()  # no person and no free text
        assert ch.kommentar.native_value == "bleibt"
        assert getattr(hass, "notifications", []) == []

    async def test_fail_open_free_text_works_with_empty_person_list(self):
        hass, _c, coord = _setup(persons=None)
        ch = Child(hass, coord)
        await ch.person.async_select_option("other")
        await ch.freitext.async_set_value("Nachbarin")
        await ch.button.async_press()
        assert len(hass.notifications) == 1

    async def test_missing_helpers_raises(self):
        hass, _c, coord = _setup()
        button = button_mod.LkosKitaAbholungDryRunButton("entryA", "user", legacy_child_name="Max")
        button.hass = hass
        with pytest.raises(ServiceValidationError, match="fehlen"):
            await button.async_press()

    async def test_krankmeldung_helpers_not_reset(self):
        hass, _c, coord = _setup()
        ch = Child(hass, coord)
        typ = select_mod.LkosKitaKrankmeldungTypSelect(hass, "entryA", "user", legacy_child_name="Max")
        await typ.async_select_option("Illness")
        await ch.person.async_select_option("other")
        await ch.freitext.async_set_value("X")
        await ch.button.async_press()
        assert typ.current_option == "Illness"


# ---------------------------------------------------------------- service path


class TestServicePath:
    def test_service_registered(self):
        hass, _c, _co = _setup()
        services_mod.async_setup_services(hass)
        assert hass.services.has_service("lkos_kita", "abholung_dry_run")
        assert hass.services.has_service("lkos_kita", "krankmeldung_dry_run")

    async def test_service_identical_to_button(self, monkeypatch):
        hass, client, coord = _setup()
        bodies = []
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            bodies.append((method, path, json_body))
            return original(method, path, json_body=json_body, params=params)

        monkeypatch.setattr(client, "build_request_preview", spy)
        monkeypatch.setattr(
            services_mod,
            "_resolve_target",
            lambda h, device_id: services_mod._resolve_target_by_identifier(h, "entryA", "entryA"),
        )
        ch = Child(hass, coord)
        day = _tomorrow()
        await ch.datum.async_set_value(day)
        await ch.person.async_select_option("Otto Muster")
        await ch.ankunft.async_set_value(dtime(7, 0))
        await ch.button.async_press()

        call = core_mod.ServiceCall(
            hass,
            "lkos_kita",
            "abholung_dry_run",
            services_mod.ABHOLUNG_SERVICE_SCHEMA(
                {
                    "device_id": "dev1",
                    "date": day.isoformat(),
                    "person": "Otto Muster",
                    "arrive": "07:00",
                }
            ),
        )
        await services_mod._async_handle_abholung_dry_run(call)
        assert len(bodies) == 2 and bodies[0] == bodies[1]
        assert hass.notifications[0]["message"] == hass.notifications[1]["message"]

    async def test_service_bad_date_string(self, monkeypatch):
        hass, _c, _co = _setup()
        call = core_mod.ServiceCall(
            hass,
            "lkos_kita",
            "abholung_dry_run",
            services_mod.ABHOLUNG_SERVICE_SCHEMA({"device_id": "d", "date": "morgen", "alternate": "x"}),
        )
        with pytest.raises(ServiceValidationError, match="YYYY-MM-DD"):
            await services_mod._async_handle_abholung_dry_run(call)


# ---------------------------------------------------------------- pure helpers


class TestPickupPersonIds:
    def test_map(self):
        assert pickups_mod.pickup_person_ids(PERSONS) == {"Erika Beispiel": 7001, "Otto Muster": 7002}

    def test_skips_bad_and_first_duplicate_wins(self):
        raw = [{"id": 1, "name": "A"}, {"id": 2, "name": "A"}, {"id": "3", "name": "B"}, {"name": "C"}, 5]
        assert pickups_mod.pickup_person_ids(raw) == {"A": 1}

    def test_non_list(self):
        assert pickups_mod.pickup_person_ids(None) == {}
