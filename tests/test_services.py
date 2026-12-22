"""Tests for the krankmeldung_dry_run service (Feature-Krankmeldung-DryRun).

This is a DRY-RUN ONLY mechanism: the real write endpoints
(POST/PUT/DELETE .../absence) are derived purely from APK decompilation,
never exercised against the live backend (see
lkos-kita-illness-write-recon.md). These tests verify the service builds
the correct AbsenceData payload/URL and NEVER performs a real HTTP call.
"""
import sys
from datetime import date, timedelta

import pytest

services_mod = sys.modules["custom_components.lkos_kita.services"]
api_mod = sys.modules["custom_components.lkos_kita.api"]
core_mod = sys.modules["homeassistant.core"]
dr_mod = sys.modules["homeassistant.helpers.device_registry"]
exc_mod = sys.modules["homeassistant.exceptions"]

SERVICE_KRANKMELDUNG_DRY_RUN = services_mod.SERVICE_KRANKMELDUNG_DRY_RUN
resolve_child_id = services_mod.resolve_child_id
LkosKitaApiClient = api_mod.LkosKitaApiClient
HomeAssistant = core_mod.HomeAssistant
DeviceEntry = dr_mod.DeviceEntry
FakeDeviceRegistry = dr_mod.FakeDeviceRegistry
ServiceValidationError = exc_mod.ServiceValidationError
DOMAIN = "lkos_kita"


class NoNetworkSession:
    """aiohttp.ClientSession stand-in that fails the test if ever called."""

    def request(self, *args, **kwargs):
        raise AssertionError(
            "DRY RUN violated: a real HTTP request was attempted"
        )


class FakeCoordinator:
    def __init__(self, client, children):
        self.client = client
        self._children = children

    @property
    def children(self):
        return list(self._children)


class FakeConfigEntry:
    def __init__(self, entry_id, runtime_data):
        self.entry_id = entry_id
        self.runtime_data = runtime_data


def _child(id_, name="Max"):
    return {"id": id_, "institution_id": None, "name": name}


def _make_hass_with_entry(entry_id, children, device_identifier):
    hass = HomeAssistant()
    client = LkosKitaApiClient(
        NoNetworkSession(), "user", "pass", session_token="tok123"
    )
    coordinator = FakeCoordinator(client, children)
    entry = FakeConfigEntry(entry_id, coordinator)
    hass.config_entries._entries[entry_id] = entry

    registry = FakeDeviceRegistry()
    registry.devices["device_1"] = DeviceEntry(
        identifiers={(DOMAIN, device_identifier)}, config_entries={entry_id}
    )
    hass.device_registry = registry

    from custom_components.lkos_kita.services import async_setup_services

    async_setup_services(hass)
    return hass, client, entry


def _valid_data(**overrides):
    data = {
        "device_id": "device_1",
        "type": "Illness",
        "first_absent_day": "2026-12-20",
        "last_absent_day": "2026-12-22",
        "comment": "Fieber",
        "cause": "Erkältung",
    }
    data.update(overrides)
    return data


def _recent_iso(days_ago: int) -> str:
    return (date.today() - timedelta(days=days_ago)).isoformat()


# ---------------------------------------------------------------------
# resolve_child_id() - pure unit tests
# ---------------------------------------------------------------------


class TestResolveChildId:
    def test_legacy_identifier_returns_first_child(self):
        children = [_child(99), _child(100, "Mia")]
        assert resolve_child_id("entryA", "entryA", children) == 99

    def test_legacy_identifier_no_children_returns_none(self):
        assert resolve_child_id("entryA", "entryA", []) is None

    def test_additional_child_identifier(self):
        children = [_child(99), _child(100, "Mia")]
        assert resolve_child_id("entryA", "entryA_100", children) == 100

    def test_aggregate_identifier_rejected(self):
        children = [_child(99)]
        assert resolve_child_id("entryA", "entryA_aggregate", children) is None

    def test_unknown_suffix_rejected(self):
        children = [_child(99)]
        assert resolve_child_id("entryA", "entryA_999", children) is None

    def test_non_numeric_suffix_rejected(self):
        children = [_child(99)]
        assert resolve_child_id("entryA", "entryA_stale_child", children) is None


# ---------------------------------------------------------------------
# Service call - single child (legacy device)
# ---------------------------------------------------------------------


class TestKrankmeldungDryRunSingleChild:
    @pytest.mark.asyncio
    async def test_valid_call_builds_correct_payload_and_sends_nothing(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )

        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
        )

        # No real HTTP call was made at all.
        assert len(hass.notifications) == 1
        notification = hass.notifications[0]
        assert "DRY RUN" in notification["title"]
        assert "DRY RUN" in notification["message"]
        assert "/users/99/absence" in notification["message"]
        assert "POST" in notification["message"]

    @pytest.mark.asyncio
    async def test_payload_structure_matches_absencedata_dto(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )

        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
        )

        preview = captured["preview"]
        assert preview["method"] == "POST"
        assert preview["url"] == "https://apilkos.nemborn.com/users/99/absence"
        body = preview["body"]
        assert set(body.keys()) == {
            "Type",
            "UserId",
            "FirstAbsentDay",
            "LastAbsentDay",
            "Comment",
            "Cause",
        }
        assert body["Type"] == "Illness"
        assert body["UserId"] == 99
        assert isinstance(body["UserId"], int)
        assert body["FirstAbsentDay"] == "2026-12-20T00:00:00"
        assert body["LastAbsentDay"] == "2026-12-22T00:00:00"
        assert body["Comment"] == "Fieber"
        assert body["Cause"] == "Common cold"
        assert "AbsenceTypeId" not in body and "Recipients" not in body

    @pytest.mark.asyncio
    async def test_headers_include_same_auth_prep_as_reads(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
        )

        headers = captured["preview"]["headers"]
        assert "Assemble-Metadata" in headers
        assert headers["X-SessionToken"] == "tok123"

    @pytest.mark.asyncio
    async def test_no_real_http_call_is_ever_attempted(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        # NoNetworkSession.request() raises AssertionError if called - the
        # service completing without raising already proves this, but
        # spell it out explicitly for clarity/regression safety.
        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
        )


# ---------------------------------------------------------------------
# Multi-child: correct UserId/device resolution
# ---------------------------------------------------------------------


class TestKrankmeldungDryRunMultiChild:
    @pytest.mark.asyncio
    async def test_second_child_device_resolves_to_its_own_userid(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max"), _child(100, "Mia")], "entryA_100"
        )
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
        )

        preview = captured["preview"]
        assert preview["url"].endswith("/users/100/absence")
        assert preview["body"]["UserId"] == 100
        assert "Mia" in hass.notifications[0]["message"]

    @pytest.mark.asyncio
    async def test_aggregate_device_is_rejected(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max"), _child(100, "Mia")], "entryA_aggregate"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data()
            )
        assert getattr(hass, "notifications", []) == []


# ---------------------------------------------------------------------
# Error handling: missing fields / bad input -> clear errors, no crash
# ---------------------------------------------------------------------


class TestKrankmeldungDryRunErrors:
    @pytest.mark.asyncio
    async def test_unknown_device_id_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(device_id="does_not_exist"),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_missing_required_field_rejected_by_schema(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        data = _valid_data()
        del data["first_absent_day"]
        with pytest.raises(Exception):
            await hass.services.async_call(
                DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, data
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_invalid_date_format_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(first_absent_day="not-a-date"),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_last_before_first_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(
                    first_absent_day="2026-12-22", last_absent_day="2026-12-20"
                ),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_invalid_type_rejected_by_schema(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(Exception):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(type="NotARealType"),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_illness_without_cause_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        data = _valid_data(type="Illness")
        del data["cause"]
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, data
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_illness_with_empty_cause_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(type="Illness", cause=""),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_dayoff_without_cause_is_accepted(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        data = _valid_data(type="DayOff")
        del data["cause"]
        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, data
        )
        assert len(hass.notifications) == 1

    @pytest.mark.asyncio
    async def test_first_absent_day_too_far_in_past_raises_validation_error(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        with pytest.raises(ServiceValidationError):
            await hass.services.async_call(
                DOMAIN,
                SERVICE_KRANKMELDUNG_DRY_RUN,
                _valid_data(
                    first_absent_day=_recent_iso(8),
                    last_absent_day=_recent_iso(7),
                ),
            )
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_first_absent_day_at_past_window_edge_is_accepted(self):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        await hass.services.async_call(
            DOMAIN,
            SERVICE_KRANKMELDUNG_DRY_RUN,
            _valid_data(
                first_absent_day=_recent_iso(7),
                last_absent_day=_recent_iso(6),
            ),
        )
        assert len(hass.notifications) == 1

    @pytest.mark.asyncio
    async def test_optional_comment_and_cause_can_be_omitted(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry(
            "entryA", [_child(99, "Max")], "entryA"
        )
        # DayOff ignores/does not require cause (unlike Illness, see
        # TestKrankmeldungDryRunErrors.test_illness_without_cause_*).
        data = _valid_data(type="DayOff")
        del data["comment"]
        del data["cause"]

        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            result = original(method, path, json_body=json_body, params=params)
            captured["preview"] = result
            return result

        monkeypatch.setattr(client, "build_request_preview", spy)

        await hass.services.async_call(DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, data)

        body = captured["preview"]["body"]
        assert body["Comment"] == ""
        assert "Cause" not in body


# ---------------------------------------------------------------------
# Service registration is idempotent across multiple config entries
# ---------------------------------------------------------------------


class TestServiceRegistration:
    def test_registering_twice_is_a_no_op(self):
        from custom_components.lkos_kita.services import async_setup_services

        hass = HomeAssistant()
        async_setup_services(hass)
        assert hass.services.has_service(DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN)
        handler_before = hass.services._services[(DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN)]
        async_setup_services(hass)
        handler_after = hass.services._services[(DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN)]
        assert handler_before is handler_after


# ---------------------------------------------------------------------
# 0.43.2: Cause mapping German option -> English app default value

_CAUSE_TABLE = [
    ("Durchfall", "Diarrhea"),
    ("Erbrechen", "Vomiting"),
    ("Durchfall + Erbrechen", "Diarrhea + vomit"),
    ("Eiterflechte", "Impetigo"),
    ("Erkältung", "Common cold"),
    ("Mittelohrentzündung", "Otitis"),
    ("Asthmatische Bronchitis", "Asthmatic bronchitis"),
    ("Lungenentzündung", "Pneumonia"),
    ("Asthma", "Asthma"),
    ("Halsentzündung", "Laryngitis"),
    ("Fieber, unbekannte Ursache", "Fever with unknown cause"),
    ("Grippe", "Influenza"),
    ("Windpocken", "Chickenpox"),
    ("Sonstiges", "Other"),
    ("Covid-19 Quarantäne", "Covid-19 Quarantine"),
    ("Augenentzündung", "Conjunctivitis"),
]


class TestCauseMapping:
    def test_table_covers_all_16_options_in_order(self):
        from custom_components.lkos_kita import const

        assert len(const.KRANKMELDUNG_CAUSE_OPTIONS) == 16
        assert list(const.KRANKMELDUNG_CAUSE_API.items()) == _CAUSE_TABLE
        assert tuple(const.KRANKMELDUNG_CAUSE_API) == const.KRANKMELDUNG_CAUSE_OPTIONS

    @pytest.mark.asyncio
    @pytest.mark.parametrize("german,english", _CAUSE_TABLE)
    async def test_each_option_maps_in_body_and_preview(self, monkeypatch, german, english):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")], "entryA")
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            captured["preview"] = original(method, path, json_body=json_body, params=params)
            return captured["preview"]

        monkeypatch.setattr(client, "build_request_preview", spy)
        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data(cause=german)
        )
        assert captured["preview"]["body"]["Cause"] == english
        msg = hass.notifications[0]["message"]
        assert german in msg and english in msg

    @pytest.mark.asyncio
    async def test_unknown_option_raises_german_error(self):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")], "entryA")
        with pytest.raises(ServiceValidationError) as ei:
            await hass.services.async_call(
                DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN, _valid_data(cause="Common cold")
            )
        assert "Grund" in str(ei.value)
        assert getattr(hass, "notifications", []) == []

    @pytest.mark.asyncio
    async def test_dayoff_with_cause_omits_cause_and_empty_comment_is_empty_string(self, monkeypatch):
        hass, client, entry = _make_hass_with_entry("entryA", [_child(99, "Max")], "entryA")
        captured = {}
        original = client.build_request_preview

        def spy(method, path, json_body=None, params=None):
            captured["preview"] = original(method, path, json_body=json_body, params=params)
            return captured["preview"]

        monkeypatch.setattr(client, "build_request_preview", spy)
        await hass.services.async_call(
            DOMAIN, SERVICE_KRANKMELDUNG_DRY_RUN,
            _valid_data(type="DayOff", cause="Grippe", comment=""),
        )
        body = captured["preview"]["body"]
        assert set(body) == {"Type", "UserId", "FirstAbsentDay", "LastAbsentDay", "Comment"}
        assert body["Comment"] == ""
