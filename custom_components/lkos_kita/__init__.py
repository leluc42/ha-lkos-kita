"""The LK Osnabrück Kita integration."""
from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import DeviceEntry

from .api import LkosKitaApiClient
from .const import (
    CONF_INSTANCE_GUID,
    CONF_PASSWORD,
    CONF_SESSION_TOKEN,
    CONF_USERNAME,
    DOMAIN,
    PLATFORMS,
)
from .entity import (
    all_group_identifiers,
    async_clear_entry_data,
    async_disable_care_schedule_default,
    async_ensure_devices,
    async_fix_doubled_entity_ids,
    async_migrate_daily_messages_entity_ids,
    async_remove_last_message_sensors,
    async_remove_legacy_time_texts,
)
from .coordinator import LkosKitaConfigEntry, LkosKitaCoordinator
from .services import async_setup_services

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> bool:
    """Set up LK Osnabrück Kita from a config entry."""
    session = async_get_clientsession(hass)
    client = LkosKitaApiClient(
        session,
        entry.data[CONF_USERNAME],
        entry.data[CONF_PASSWORD],
        instance_guid=entry.data.get(CONF_INSTANCE_GUID, ""),
        session_token=entry.data.get(CONF_SESSION_TOKEN),
    )

    coordinator = LkosKitaCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator

    # 0.49.4: Betreuungsplan einmalig deaktivieren (Merker in entry.data).
    # Vor add_update_listener: async_update_entry ruft die Update-Listener,
    # sonst wuerde der Merker einen Reload ausloesen.
    async_disable_care_schedule_default(hass, entry)

    # Re-create the coordinator (picking up the new update_interval) whenever
    # the user saves the options flow (see config_flow.py) - HA calls any
    # listener registered here on every options change, and
    # async_reload_entry below tears down + re-runs async_setup_entry, which
    # re-reads entry.options via coordinator.py's
    # _update_interval_from_options(). add_update_listener returns an
    # unsub callback; nothing here currently needs to call it (the listener
    # lives for the entry's lifetime, same as everything else set up here).
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))

    # Hass-wide (not per-entry) services, e.g. the DRY-RUN-only
    # krankmeldung_dry_run service (see services.py) - idempotent so a
    # second account/config entry does not try to double-register it.
    async_setup_services(hass)

    # Kind- und Untergeraete vorab anlegen (via_device braucht das Kind-Geraet).
    async_ensure_devices(hass, entry)

    # 0.46.1: alte text-Entities Bringzeit/Abholzeit (jetzt time) entfernen.
    async_remove_legacy_time_texts(hass, entry)

    # 0.47.0: Sensor "Tagesmitteilung zuletzt" (last_message) entfernen.
    async_remove_last_message_sensors(hass, entry)

    # 0.46.4: Entity-IDs mit doppeltem Kindnamen (X_X_...) einmalig korrigieren.
    async_fix_doubled_entity_ids(hass, entry)

    # 0.49.3: Verlauf-Sensor mit Alt-ID auf sensor.<kind>_tagesmitteilung_verlauf.
    async_migrate_daily_messages_entity_ids(hass, entry)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_reload_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> None:
    """Reload the config entry after its options change.

    Registered as the update_listener in async_setup_entry above. HA's
    options-flow manager calls every registered update_listener after
    async_create_entry() on the options flow saves new data to
    entry.options - this then triggers the full
    async_unload_entry -> async_setup_entry cycle so a changed poll
    interval takes effect immediately instead of only after the next
    HA restart.
    """
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: LkosKitaConfigEntry) -> bool:
    """Unload a config entry; on success drop its per-entry data (0.49.1)."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_clear_entry_data(hass, entry.entry_id)
    return unloaded


def _current_device_identifiers(entry: LkosKitaConfigEntry) -> set[str] | None:
    """Device identifiers the integration would create entities for right now.

    Mirrors the device_identifier scheme in sensor.py/calendar.py
    (``entry_id`` for the legacy/first child, ``f"{entry_id}_{child['id']}"``
    for every additional active child, plus the account-level aggregate
    device ``f"{entry_id}_aggregate"`` which sensor.py always creates
    alongside at least one active child). Returns ``None`` (not an empty
    set) when ``coordinator.children`` is currently empty, so callers can
    tell "no active children resolved right now" apart from "resolved, and
    there really are none" - see coordinator.py's ``_ensure_children``
    docstring: a transient ``/users/me`` failure also yields an empty list
    without aborting entry setup, so an empty list here is NOT reliable
    proof that a device is truly gone.
    """
    coordinator = entry.runtime_data
    children = coordinator.children if coordinator else []
    if not children:
        return None

    entry_id = entry.entry_id
    identifiers = {entry_id, f"{entry_id}_aggregate"}
    identifiers.update(f"{entry_id}_{child['id']}" for child in children[1:])
    identifiers.update(all_group_identifiers(children))
    return identifiers


async def async_remove_config_entry_device(
    hass: HomeAssistant,
    config_entry: LkosKitaConfigEntry,
    device_entry: DeviceEntry,
) -> bool:
    """Allow deleting a device only if it has no currently-active entities.

    Returns ``True`` (removal allowed) if none of the device's ``lkos_kita``
    identifiers match a device the integration would create from the
    coordinator's current, live ``children`` snapshot (same data
    sensor.py/calendar.py use in ``async_setup_entry``). Returns ``False``
    (removal refused) if the device is still current, OR if the current
    child list could not be resolved at all right now (conservative by
    design - see ``_current_device_identifiers`` docstring; refusing is
    safer than risking removal of a child's device during a transient API
    hiccup). This only decides whether HA may remove the device at the
    user's request from the UI; it never deletes anything itself.
    """
    current_identifiers = _current_device_identifiers(config_entry)
    if current_identifiers is None:
        return False

    return not any(
        identifier
        for domain, identifier in device_entry.identifiers
        if domain == DOMAIN and identifier in current_identifiers
    )
