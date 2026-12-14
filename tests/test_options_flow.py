"""Tests for the poll-interval options flow (config_flow.py).

Covers: the form is shown with the right default, a saved option is read
back by the coordinator, a missing option falls back to the 15-minute
default (back-compat for existing config entries), and out-of-range values
are rejected by the schema's vol.Range validation.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
import voluptuous as vol

from custom_components.lkos_kita.config_flow import LkosKitaOptionsFlowHandler
from custom_components.lkos_kita.const import (
    CONF_UPDATE_INTERVAL_MINUTES,
    DEFAULT_UPDATE_INTERVAL,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    MAX_UPDATE_INTERVAL_MINUTES,
    MIN_UPDATE_INTERVAL_MINUTES,
)
from custom_components.lkos_kita.coordinator import _update_interval_from_options
from homeassistant.config_entries import ConfigEntry


def _entry(options=None) -> ConfigEntry:
    return ConfigEntry(data={}, entry_id="test_entry", options=options)


@pytest.mark.asyncio
async def test_options_flow_shows_form_with_current_default():
    """No option set yet -> form pre-filled with the 15-minute default."""
    handler = LkosKitaOptionsFlowHandler()
    handler.config_entry = _entry()

    result = await handler.async_step_init()

    assert result["type"] == "form"
    assert result["step_id"] == "init"
    schema_dict = result["data_schema"].schema
    (marker,) = [k for k in schema_dict if str(k) == CONF_UPDATE_INTERVAL_MINUTES]
    assert marker.default() == DEFAULT_UPDATE_INTERVAL_MINUTES


@pytest.mark.asyncio
async def test_options_flow_shows_form_with_previously_saved_value():
    """A previously saved option is used as the form's default, not 15."""
    handler = LkosKitaOptionsFlowHandler()
    handler.config_entry = _entry(options={CONF_UPDATE_INTERVAL_MINUTES: 30})

    result = await handler.async_step_init()

    schema_dict = result["data_schema"].schema
    (marker,) = [k for k in schema_dict if str(k) == CONF_UPDATE_INTERVAL_MINUTES]
    assert marker.default() == 30


@pytest.mark.asyncio
async def test_options_flow_saves_submitted_value():
    """Submitting the form creates/updates the options entry with the value."""
    handler = LkosKitaOptionsFlowHandler()
    handler.config_entry = _entry()

    result = await handler.async_step_init({CONF_UPDATE_INTERVAL_MINUTES: 45})

    assert result["type"] == "create_entry"
    assert result["data"] == {CONF_UPDATE_INTERVAL_MINUTES: 45}


def test_options_flow_schema_rejects_below_minimum():
    """A value under MIN_UPDATE_INTERVAL_MINUTES fails schema validation."""
    from custom_components.lkos_kita.config_flow import _options_schema

    schema = _options_schema(DEFAULT_UPDATE_INTERVAL_MINUTES)
    with pytest.raises(vol.Invalid):
        schema({CONF_UPDATE_INTERVAL_MINUTES: MIN_UPDATE_INTERVAL_MINUTES - 1})


def test_options_flow_schema_rejects_above_maximum():
    """A value over MAX_UPDATE_INTERVAL_MINUTES fails schema validation."""
    from custom_components.lkos_kita.config_flow import _options_schema

    schema = _options_schema(DEFAULT_UPDATE_INTERVAL_MINUTES)
    with pytest.raises(vol.Invalid):
        schema({CONF_UPDATE_INTERVAL_MINUTES: MAX_UPDATE_INTERVAL_MINUTES + 1})


def test_options_flow_schema_accepts_boundary_values():
    """The documented 5 and 240 minute boundaries are themselves valid."""
    from custom_components.lkos_kita.config_flow import _options_schema

    schema = _options_schema(DEFAULT_UPDATE_INTERVAL_MINUTES)
    assert schema({CONF_UPDATE_INTERVAL_MINUTES: MIN_UPDATE_INTERVAL_MINUTES})
    assert schema({CONF_UPDATE_INTERVAL_MINUTES: MAX_UPDATE_INTERVAL_MINUTES})


def test_coordinator_uses_saved_option():
    """coordinator._update_interval_from_options reads a saved option."""
    entry = _entry(options={CONF_UPDATE_INTERVAL_MINUTES: 60})
    assert _update_interval_from_options(entry) == timedelta(minutes=60)


def test_coordinator_falls_back_to_default_when_option_missing():
    """Back-compat: a config entry without the option keeps the old default."""
    entry = _entry(options={})
    assert _update_interval_from_options(entry) == DEFAULT_UPDATE_INTERVAL


def test_coordinator_falls_back_to_default_when_options_dict_absent():
    """A config entry whose options attribute is an empty dict (the normal
    HA state for an entry that never went through the options flow) still
    yields the default - simulating the real pre-upgrade entry shape."""
    entry = ConfigEntry(data={}, entry_id="legacy_entry")  # options=None -> {}
    assert entry.options == {}
    assert _update_interval_from_options(entry) == DEFAULT_UPDATE_INTERVAL
