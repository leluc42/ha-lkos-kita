"""Struktur-Probe GET {base}/AbsenceList (0.44.0): nur lesend, fail-open, nur Struktur im Log.

Erfundene Daten. Endpunkt nur aus der App-Analyse
(docs/recon/lkos-kita-pickup-sick-details-recon.md), NICHT live bestaetigt.
Es gibt bewusst keine Entity und keinen Sensor dazu.
"""
import logging
import sys

import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import (
    LkosKitaApiClient,
    LkosKitaApiError,
    LkosKitaForbiddenError,
    _redact,
)
from custom_components.lkos_kita.const import BASE_URL

absences = sys.modules["custom_components.lkos_kita.absences"]
coordinator_mod = sys.modules["custom_components.lkos_kita.coordinator"]

SECRET = "GEHEIMTEXT"

LIST_BODY = {
    "title": SECRET,
    "desc": SECRET,
    "sectionItems": {
        "items": [
            {
                "Title": SECRET,
                "Subtitle": SECRET,
                "Comment": SECRET,
                "Cause": SECRET,
                "metadata": '{"type": "%s", "formPath": "x"}' % SECRET,
            }
        ]
    },
    "createForm": {"formPath": "p"},
    "createOptions": [],
}


class _Session:
    pass


def _client():
    return LkosKitaApiClient(_Session(), "user", "pass", session_token="tok")


# --- API ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_absence_list_requests_base_url_get_only():
    client = _client()
    with aioresponses() as m:
        m.get(f"{BASE_URL}/AbsenceList", payload={"sectionItems": {"items": []}})
        client._session = __import__("aiohttp").ClientSession()
        try:
            out = await client.get_absence_list()
        finally:
            await client._session.close()
        assert out == {"sectionItems": {"items": []}}
        assert [k[0] for k in m.requests] == ["GET"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc,expected",
    [
        (LkosKitaForbiddenError("x", status_code=403), "403"),
        (LkosKitaApiError("x", status_code=404), "404"),
        (TimeoutError(), "TimeoutError"),
        (ValueError("x"), "ValueError"),
    ],
)
async def test_get_absence_list_fail_open_logs_one_line(monkeypatch, caplog, exc, expected):
    client = _client()

    async def boom(*a, **k):
        raise exc

    monkeypatch.setattr(client, "_request", boom)
    with caplog.at_level(logging.DEBUG):
        assert await client.get_absence_list() is None
    lines = [r.getMessage() for r in caplog.records if "AbsenceList fetch failed" in r.getMessage()]
    assert lines == [f"AbsenceList fetch failed ({expected})"]


def test_client_has_no_write_method_for_absence_list():
    assert not hasattr(LkosKitaApiClient, "post_absence_list")
    assert not hasattr(LkosKitaApiClient, "send_absence")


def test_redaction_hides_title_desc_comment_cause_metadata():
    text = repr(_redact(LIST_BODY))
    assert SECRET not in text
    assert "sectionItems" in text and "createForm" in text


# --- Struktur-Beschreibung -------------------------------------------------


def test_describe_absence_list_structure_has_no_values():
    info = absences.describe_absence_list_structure(LIST_BODY)
    text = repr(info)
    assert SECRET not in text
    assert info["type"] == "dict"
    assert "sectionItems" in info["keys"]
    assert info["lists"]["sectionItems.items"]["length"] == 1
    assert "Comment" in info["lists"]["sectionItems.items"]["first_keys"]


def test_describe_absence_list_structure_list_and_other():
    info = absences.describe_absence_list_structure([{"Id": SECRET}, {"X": 1}])
    assert info == {"type": "list", "length": 2, "first_keys": ["Id"]}
    assert SECRET not in repr(info)
    assert absences.describe_absence_list_structure(None) == {"type": "NoneType"}
    assert absences.describe_absence_list_structure("x" + SECRET) == {"type": "str"}


# --- Coordinator -----------------------------------------------------------


class _Client:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    async def get_absence_list(self):
        self.calls += 1
        r = self.results[min(self.calls - 1, len(self.results) - 1)]
        return r


def _coord(client):
    c = coordinator_mod.LkosKitaCoordinator.__new__(coordinator_mod.LkosKitaCoordinator)
    c.client = client
    c._slow_cache = {}
    return c


@pytest.fixture
def clock(monkeypatch):
    now = {"t": 1000.0}
    monkeypatch.setattr(coordinator_mod.time, "monotonic", lambda: now["t"])
    return now


@pytest.mark.asyncio
async def test_success_cached_six_hours_and_one_structure_line(clock, caplog):
    client = _Client([LIST_BODY])
    c = _coord(client)
    with caplog.at_level(logging.DEBUG):
        await c._fetch_absence_list()
        clock["t"] += 6 * 3600 - 1
        await c._fetch_absence_list()
        assert client.calls == 1
        clock["t"] += 2
        await c._fetch_absence_list()
    assert client.calls == 2
    lines = [r.getMessage() for r in caplog.records if "AbsenceList structure:" in r.getMessage()]
    assert len(lines) == 2  # genau eine Zeile je echtem Abruf
    assert SECRET not in caplog.text


@pytest.mark.asyncio
async def test_negative_cache_backs_off_10min_to_6h(clock):
    client = _Client([None])
    c = _coord(client)
    await c._fetch_absence_list()
    assert client.calls == 1
    clock["t"] += 599
    await c._fetch_absence_list()
    assert client.calls == 1  # innerhalb 10 min kein neuer Abruf
    clock["t"] += 2
    await c._fetch_absence_list()
    assert client.calls == 2
    clock["t"] += 600 * 2 - 1  # zweiter Fehlschlag: 20 min
    await c._fetch_absence_list()
    assert client.calls == 2
    for _ in range(10):  # Deckel 6 h
        clock["t"] += 6 * 3600 + 1
        await c._fetch_absence_list()
    assert c._absence_list_state["fails"] >= 5
    before = client.calls
    clock["t"] += 6 * 3600 - 1
    await c._fetch_absence_list()
    assert client.calls == before


@pytest.mark.asyncio
async def test_failure_logs_no_structure_line_and_returns_none(clock, caplog):
    c = _coord(_Client([None]))
    with caplog.at_level(logging.DEBUG):
        assert await c._fetch_absence_list() is None
    assert "AbsenceList structure:" not in caplog.text


@pytest.mark.asyncio
async def test_exception_from_client_is_swallowed(clock):
    class Bare:
        async def get_absence_list(self):
            raise RuntimeError("x")

    assert await _coord(Bare())._fetch_absence_list() is None


@pytest.mark.asyncio
async def test_missing_client_method_is_swallowed(clock):
    assert await _coord(object())._fetch_absence_list() is None


def test_no_new_entity_or_sensor_for_absence_list():
    sensor = sys.modules["custom_components.lkos_kita.sensor"]
    for name in dir(sensor):
        assert "absence_list" not in name.lower() and "absencelist" not in name.lower()
