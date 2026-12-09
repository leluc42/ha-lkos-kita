"""End-to-end test: successful config_flow -> coordinator refresh with same token."""
from __future__ import annotations

import aiohttp
import pytest
from aioresponses import aioresponses

from custom_components.lkos_kita.config_flow import LkosKitaConfigFlow
from custom_components.lkos_kita.const import (
    CONF_INSTANCE_GUID,
    CONF_PASSWORD,
    CONF_SESSION_TOKEN,
    CONF_USERNAME,
)
from custom_components.lkos_kita.coordinator import LkosKitaCoordinator
from custom_components.lkos_kita.__init__ import async_setup_entry
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed


@pytest.mark.asyncio
async def test_full_flow_config_to_coordinator_refresh():
    """Simulate: config_flow OTP success -> config entry -> coordinator refresh works."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        with aioresponses() as m:
            # Phase 1: config_flow user step -> 409
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=409,
                payload={"Message": "Instance is not trusted."},
            )
            # Phase 2: config_flow OTP step
            m.post(
                "https://apilkos.nemborn.com/auth/challengev2",
                status=200,
                payload={},
            )
            m.put(
                "https://apilkos.nemborn.com/auth/challenge",
                status=200,
                payload={"SessionToken": "sess-from-flow"},
            )
            m.post(
                "https://apilkos.nemborn.com/apps/instances",
                status=200,
                payload={"InstanceGuid": "guid-from-flow"},
            )
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload={"id": 42},
            )
            m.post(
                "https://apilkos.nemborn.com/users/42/apps/approvals",
                status=200,
                payload={},
            )
            # Phase 3: async_setup_entry -> users/me (from _async_setup)
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload={"id": 42},
            )
            # Phase 4 & 5: First and second refresh - use simple payloads
            # We don't care about exact values, just that calls succeed without auth error
            for payload in [
                {"meal": "pasta"},  # first refresh
                {"meal": "pizza"},  # second refresh
            ]:
                m.get(
                    "https://apilkos.nemborn.com/calendar/details/2026-12-09/mealplan",
                    status=200,
                    payload=payload,
                )
            for payload in [
                {"entry": "fun day"},
                {"entry": "another day"},
            ]:
                m.get(
                    "https://apilkos.nemborn.com/calendar/details/2026-12-09/diary",
                    status=200,
                    payload=payload,
                )
            for payload in [
                [{"msg": "hello"}],
                [{"msg": "bye"}],
            ]:
                m.get(
                    "https://apilkos.nemborn.com/users/42/dailymessages",
                    status=200,
                    payload=payload,
                )
            for payload in [
                {"count": 0},
                {"count": 1},
            ]:
                m.get(
                    "https://apilkos.nemborn.com/mailsunread",
                    status=200,
                    payload=payload,
                )

            # --- Run the flow ---
            flow = LkosKitaConfigFlow()
            flow.hass = hass

            # Step 1: user form submission
            result = await flow.async_step_user(
                {CONF_USERNAME: "testuser", CONF_PASSWORD: "testpass"}
            )
            assert result["type"] == "form"

            # Step 2: OTP submission
            result = await flow.async_step_otp({"one_time_code": "123456"})
            assert result["type"] == "create_entry"

            entry_data = result["data"]
            assert entry_data[CONF_USERNAME] == "testuser"
            assert entry_data[CONF_PASSWORD] == "testpass"
            assert entry_data[CONF_INSTANCE_GUID] == "guid-from-flow"
            assert entry_data[CONF_SESSION_TOKEN] == "sess-from-flow"

            # Setup entry
            entry = ConfigEntry(data=entry_data)
            entry.hass = hass
            setup_ok = await async_setup_entry(hass, entry)
            assert setup_ok is True
            assert entry.runtime_data is not None
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First refresh - should succeed without ConfigEntryAuthFailed
            data1 = await coordinator.async_config_entry_first_refresh()
            assert data1 is not None
            assert "mealplan" in data1
            assert "diary" in data1
            assert "daily_messages" in data1
            assert "unread_mail" in data1
            assert "fetched_date" in data1
            assert coordinator.data == data1

            # Second refresh - should also succeed
            data2 = await coordinator._async_update_data()
            assert data2 is not None
            assert "mealplan" in data2
            # Note: mock coordinator only updates .data in async_config_entry_first_refresh,
            # so we check return value instead of coordinator.data


@pytest.mark.asyncio
async def test_coordinator_refresh_reauth_on_expired_session():
    """If session expires, coordinator re-logs-in and updates entry token."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        entry_data = {
            CONF_USERNAME: "testuser",
            CONF_PASSWORD: "testpass",
            CONF_INSTANCE_GUID: "existing-guid",
            CONF_SESSION_TOKEN: "expired-token",
        }
        entry = ConfigEntry(data=entry_data)
        entry.hass = hass

        with aioresponses() as m:
            # Setup: users/me for _async_setup
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload={"id": 42},
            )
            await async_setup_entry(hass, entry)
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First call to get_mealplan -> 401 (session expired)
            m.get(
                "https://apilkos.nemborn.com/calendar/details/2026-12-09/mealplan",
                status=401,
                payload={"error": "unauthorized"},
            )
            # Re-authentication via try_logon
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=200,
                payload={"SessionToken": "new-refreshed-token"},
            )
            # Retry batch after re-auth (includes users/me for fetch_user_id)
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload={"id": 42},
            )
            m.get(
                "https://apilkos.nemborn.com/calendar/details/2026-12-09/mealplan",
                status=200,
                payload={"meal": "refreshed"},
            )
            m.get(
                "https://apilkos.nemborn.com/calendar/details/2026-12-09/diary",
                status=200,
                payload={"entry": "refreshed"},
            )
            m.get(
                "https://apilkos.nemborn.com/users/42/dailymessages",
                status=200,
                payload=[{"msg": "refreshed"}],
            )
            m.get(
                "https://apilkos.nemborn.com/mailsunread",
                status=200,
                payload={"count": 0},
            )

            # Call _async_update_data directly and check RETURN VALUE (not coordinator.data)
            data = await coordinator._async_update_data()

            # Should have updated the entry's session token
            assert entry.data[CONF_SESSION_TOKEN] == "new-refreshed-token"
            assert data is not None
            assert data["mealplan"] == {"meal": "refreshed"}
            assert data["diary"] == {"entry": "refreshed"}
            assert data["daily_messages"] == [{"msg": "refreshed"}]
            assert data["unread_mail"] == {"count": 0}


@pytest.mark.asyncio
async def test_coordinator_refresh_reauth_fails_raises_configentryauthfailed():
    """If re-auth also fails, ConfigEntryAuthFailed is raised (triggers HA reauth flow)."""
    hass = HomeAssistant()
    async with aiohttp.ClientSession() as session:
        hass.client_session = session

        entry_data = {
            CONF_USERNAME: "testuser",
            CONF_PASSWORD: "testpass",
            CONF_INSTANCE_GUID: "existing-guid",
            CONF_SESSION_TOKEN: "expired-token",
        }
        entry = ConfigEntry(data=entry_data)
        entry.hass = hass

        with aioresponses() as m:
            # Setup: users/me for _async_setup
            m.get(
                "https://apilkos.nemborn.com/users/me",
                status=200,
                payload={"id": 42},
            )
            await async_setup_entry(hass, entry)
            coordinator: LkosKitaCoordinator = entry.runtime_data

            # First batch: 401
            m.get(
                "https://apilkos.nemborn.com/calendar/details/2026-12-09/mealplan",
                status=401,
                payload={"error": "unauthorized"},
            )
            # Re-auth also fails (wrong password or instance un-trusted)
            m.post(
                "https://apilkos.nemborn.com/auth/logon",
                status=403,
                payload={"error": "forbidden"},
            )

            with pytest.raises(ConfigEntryAuthFailed):
                await coordinator._async_update_data()