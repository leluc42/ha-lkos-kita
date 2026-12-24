"""Config flow for LK Osnabrück Kita.

Implements the multi-step flow derived from the instance-trust analysis:

  1. `user` step: username + password.
     -> try_logon() with an empty/unknown InstanceGuid.
     -> On success (already-trusted instance, e.g. re-adding with a GUID we
        already stored once): go straight to registering the config entry.
     -> On 409 "Instance is not trusted": move to the `otp` step.
  2. `otp` step: shows a one-time-code input field in the HA UI.
     -> submit_otp() redeems the code, obtaining a SessionToken.
     -> register_instance() + approve_instance() make this "device" trusted
        for future logins.
     -> create the config entry, storing username/password/instance_guid.

NOTE: credentials are stored in the config entry (HA encrypts config entries
at rest) because the private API has no documented refresh-token concept -
re-authentication after a session expiry needs the original Username/Password
again, not just a token.
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import (
    LkosKitaApiClient,
    LkosKitaApiError,
    LkosKitaAuthError,
    LkosKitaInstanceNotTrustedError,
    LkosKitaInvalidOtpError,
)
from .const import (
    CONF_INSTANCE_GUID,
    CONF_MESSENGER_FETCH_SENDER,
    CONF_PASSWORD,
    CONF_SESSION_TOKEN,
    CONF_UPDATE_INTERVAL_MINUTES,
    CONF_USERNAME,
    DEFAULT_MESSENGER_FETCH_SENDER,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    ERR_CANNOT_CONNECT,
    ERR_INVALID_AUTH,
    ERR_INVALID_OTP,
    ERR_UNKNOWN,
    MAX_UPDATE_INTERVAL_MINUTES,
    MIN_UPDATE_INTERVAL_MINUTES,
)

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)

STEP_OTP_SCHEMA = vol.Schema(
    {
        vol.Required("one_time_code"): str,
    }
)


def _options_schema(
    current_interval: int, fetch_sender: bool = DEFAULT_MESSENGER_FETCH_SENDER
) -> vol.Schema:
    """Build the options-flow schema, prefilled with the current interval.

    ``current_interval`` is the poll interval (in minutes) already in
    effect - either a previously-saved option, or
    DEFAULT_UPDATE_INTERVAL_MINUTES for a config entry that has never had
    the option set. Bounds (5-240 min) are enforced here so an out-of-range
    value can never be submitted via the UI.
    """
    return vol.Schema(
        {
            vol.Required(
                CONF_UPDATE_INTERVAL_MINUTES, default=current_interval
            ): vol.All(
                vol.Coerce(int),
                vol.Range(min=MIN_UPDATE_INTERVAL_MINUTES, max=MAX_UPDATE_INTERVAL_MINUTES),
            ),
            # 0.49.0: Messenger-Verlauf (kann serverseitig als gelesen markieren).
            vol.Optional(CONF_MESSENGER_FETCH_SENDER, default=fetch_sender): bool,
        }
    )


class LkosKitaOptionsFlowHandler(OptionsFlow):
    """Lets the user change the poll interval from the \"Configure\" cog.

    A single step (`init`) showing one numeric field. Saving writes the
    value into ``config_entry.options`` via ``async_create_entry`` - HA's
    options-flow manager then fires the ``update_listener`` registered in
    __init__.py, which reloads the config entry so the new interval takes
    effect immediately (see coordinator.py for how it is read back).
    """

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current_interval = self.config_entry.options.get(
            CONF_UPDATE_INTERVAL_MINUTES, DEFAULT_UPDATE_INTERVAL_MINUTES
        )
        fetch_sender = bool(
            self.config_entry.options.get(
                CONF_MESSENGER_FETCH_SENDER, DEFAULT_MESSENGER_FETCH_SENDER
            )
        )
        return self.async_show_form(
            step_id="init", data_schema=_options_schema(current_interval, fetch_sender)
        )


class LkosKitaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the multi-step login for the private LKOS Kita API."""

    VERSION = 1

    def __init__(self) -> None:
        self._username: str | None = None
        self._password: str | None = None
        self._client: LkosKitaApiClient | None = None
        self._session: aiohttp.ClientSession | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LkosKitaOptionsFlowHandler:
        """Entry point for the "Configure"/Options cog in the HA UI."""
        return LkosKitaOptionsFlowHandler()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            self._username = user_input[CONF_USERNAME]
            self._password = user_input[CONF_PASSWORD]
            self._session = async_get_clientsession(self.hass)
            self._client = LkosKitaApiClient(
                self._session, self._username, self._password
            )

            try:
                await self._client.try_logon()
            except LkosKitaInstanceNotTrustedError:
                # Expected on first login from a brand new "device" - start
                # the OTP challenge instead of failing.
                _LOGGER.debug(
                    "async_step_user: instance not trusted (409) - starting OTP challenge"
                )
                try:
                    await self._client.send_challenge(use_email=False)
                except LkosKitaApiError:
                    _LOGGER.debug(
                        "SMS challenge request failed, falling back to email",
                        exc_info=True,
                    )
                    try:
                        await self._client.send_challenge(use_email=True)
                    except LkosKitaApiError as err:
                        _LOGGER.exception("Could not request OTP challenge")
                        errors["base"] = ERR_CANNOT_CONNECT
                        return self.async_show_form(
                            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
                        )
                return await self.async_step_otp()
            except LkosKitaAuthError as err:
                _LOGGER.debug(
                    "async_step_user: try_logon rejected credentials (status_code=%s)",
                    getattr(err, "status_code", None),
                )
                errors["base"] = ERR_INVALID_AUTH
            except LkosKitaApiError:
                _LOGGER.exception("Unexpected error talking to LKOS Kita API")
                errors["base"] = ERR_CANNOT_CONNECT
            else:
                # Already-trusted instance (e.g. the user re-entered a
                # previously registered account) - no OTP step needed.
                return await self._async_create_entry()

        return self.async_show_form(
            step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors
        )

    async def async_step_otp(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None and self._client is not None:
            code = user_input["one_time_code"]
            _LOGGER.debug("async_step_otp: submitting code (len=%d)", len(code.strip()))
            try:
                await self._client.submit_otp(code)
                await self._client.register_instance()
                await self._client.fetch_user_id()
                await self._client.approve_instance("Home Assistant")
            except LkosKitaInvalidOtpError as err:
                _LOGGER.debug(
                    "async_step_otp: server rejected the OTP code (status_code=%s): %s",
                    getattr(err, "status_code", None),
                    err,
                )
                errors["base"] = ERR_INVALID_OTP
            except LkosKitaApiError:
                # NOTE: this also catches LkosKitaInstanceNotTrustedError
                # (409) and any other non-OTP-specific failure. Deliberately
                # NOT mapped to ERR_INVALID_OTP - see api.py submit_otp()
                # docstring: only a genuine 401/403/406/410/251 from the
                # server means "the code was wrong", everything else is a
                # different problem and must not be reported as such.
                _LOGGER.exception("Error finishing instance registration")
                errors["base"] = ERR_UNKNOWN
            else:
                return await self._async_create_entry()

        return self.async_show_form(
            step_id="otp", data_schema=STEP_OTP_SCHEMA, errors=errors
        )

    async def _async_create_entry(self) -> ConfigFlowResult:
        assert self._client is not None
        assert self._username is not None
        assert self._password is not None

        await self.async_set_unique_id(self._username.lower())
        self._abort_if_unique_id_configured()

        return self.async_create_entry(
            title=self._username,
            data={
                CONF_USERNAME: self._username,
                CONF_PASSWORD: self._password,
                CONF_INSTANCE_GUID: self._client.instance_guid,
                CONF_SESSION_TOKEN: self._client.session_token,
            },
        )
