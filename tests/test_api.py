"""Unit tests for api.py using aioresponses mocks (no real network calls).

These tests exercise the HTTP-level logic (status code handling, header
construction, session-token extraction) against the exact response shapes
documented in lkos-kita-api-auth-verified.md / lkos-kita-instance-trust-analysis.md.
They do NOT prove the real backend behaves this way for authenticated
follow-up calls (header vs cookie transport) - see api.py's module docstring.
"""
from __future__ import annotations

import asyncio
import json

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.api import (
    LkosKitaApiClient,
    LkosKitaApiError,
    LkosKitaAuthError,
    LkosKitaInstanceNotTrustedError,
    LkosKitaInvalidOtpError,
)
from custom_components.lkos_kita.const import BASE_URL


@pytest.mark.asyncio
async def test_try_logon_instance_not_trusted():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            with pytest.raises(LkosKitaInstanceNotTrustedError):
                await client.try_logon()


@pytest.mark.asyncio
async def test_try_logon_wrong_credentials():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "wrong")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=251,
                payload={
                    "Title": {"TranslationKey": "generic_form_error"},
                    "Description": {"TranslationKey": "logon_wrong_username_or_password"},
                },
            )
            with pytest.raises(LkosKitaAuthError):
                await client.try_logon()


@pytest.mark.asyncio
async def test_try_logon_success_with_trusted_instance():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", instance_guid="known-guid")
        with aioresponses() as m:
            m.post(
                f"{BASE_URL}/auth/logon",
                status=200,
                payload={"SessionToken": "abc123"},
            )
            token = await client.try_logon()
            assert token == "abc123"
            assert client.session_token == "abc123"


@pytest.mark.asyncio
async def test_submit_otp_success_then_register_and_approve():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=200,
                payload={"SessionToken": "sess-xyz"},
            )
            m.post(
                f"{BASE_URL}/apps/instances",
                status=200,
                payload={"InstanceGuid": "new-guid-123"},
            )
            m.get(
                f"{BASE_URL}/users/me",
                status=200,
                payload={"id": 42},
            )
            m.post(
                f"{BASE_URL}/users/42/apps/approvals",
                status=200,
                payload={},
            )

            token = await client.submit_otp("123456")
            assert token == "sess-xyz"

            guid = await client.register_instance()
            assert guid == "new-guid-123"

            user_id = await client.fetch_user_id()
            assert user_id == 42

            await client.approve_instance("Home Assistant")
            assert client.instance_guid == "new-guid-123"


@pytest.mark.asyncio
async def test_submit_otp_success_with_leading_bom():
    """Regression test: live backend prefixes JSON bodies with a UTF-8 BOM.

    Confirmed live: `PUT /auth/challenge` returns status=200 with a body
    starting with U+FEFF (BOM) followed by `{"SessionToken": "..."}`. The
    previous parsing logic (`resp.json()`) choked on the BOM, fell back to
    treating the body as an opaque string, and raised
    "No SessionToken in challenge response" even though the login had
    actually succeeded - surfaced to the user as a misleading "code invalid
    or expired" error. `_request`/`_parse_json_body` must strip the BOM and
    extract the token correctly.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=200,
                body="\ufeff" + json.dumps({"SessionToken": "bom-token-456"}),
                content_type="application/json",
            )
            m.post(
                f"{BASE_URL}/apps/instances",
                status=200,
                payload={"InstanceGuid": "guid-after-bom"},
            )
            m.get(f"{BASE_URL}/users/me", status=200, payload={"id": 7})
            m.post(f"{BASE_URL}/users/7/apps/approvals", status=200, payload={})

            token = await client.submit_otp("123456")
            assert token == "bom-token-456"
            assert client.session_token == "bom-token-456"


@pytest.mark.asyncio
async def test_submit_otp_invalid_code():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=251,
                payload={"Description": {"TranslationKey": "challenge_invalid_code"}},
            )
            with pytest.raises(LkosKitaInvalidOtpError):
                await client.submit_otp("000000")


@pytest.mark.asyncio
async def test_submit_otp_instance_not_trusted_is_not_reported_as_invalid_code():
    """Regression test: a 409 during /auth/challenge must NOT be relabelled.

    Bug: the old submit_otp() caught *any* LkosKitaApiError - including
    LkosKitaInstanceNotTrustedError, a subclass - and always re-raised it as
    LkosKitaInvalidOtpError, so the HA config flow told the user their
    freshly received, correct OTP code was "invalid or expired" even when
    the real server failure had nothing to do with the code itself. The
    decompiled AuthActivity.challengeAnswerObserver only maps HTTP
    401/403/406/410 to an OTP-specific message; everything else (including
    409) falls through to a generic error there.
    """
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            with pytest.raises(LkosKitaInstanceNotTrustedError):
                await client.submit_otp("123456")


@pytest.mark.asyncio
async def test_submit_otp_server_error_is_not_reported_as_invalid_code():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass")
        with aioresponses() as m:
            m.put(
                f"{BASE_URL}/auth/challenge",
                status=500,
                payload={"Message": "General error"},
            )
            with pytest.raises(LkosKitaApiError) as excinfo:
                await client.submit_otp("123456")
            assert not isinstance(excinfo.value, LkosKitaInvalidOtpError)


@pytest.mark.asyncio
async def test_headers_include_assemble_metadata_and_no_leaking_password():
    async with aiohttp.ClientSession() as session:
        client = LkosKitaApiClient(session, "user", "pass", session_token="tok")
        headers = client._build_headers()  # noqa: SLF001 - intentional unit check
        assert "Assemble-Metadata" in headers
        metadata = json.loads(headers["Assemble-Metadata"])
        assert metadata["token"] == "tok"
        assert "pass" not in json.dumps(headers)
