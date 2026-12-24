"""Shared per-child device plumbing for the Krankmeldung helper entities.

The Krankmeldung (sick-leave dry-run) feature needs FIVE small helper
entities per child - two ``select``, two ``date``, one ``text`` - plus one
``button`` that reads all five and replays the exact same dry-run logic
``services.py`` already exposes as the ``lkos_kita.krankmeldung_dry_run``
service (see that module's docstring). All six must appear on the very
same HA device as the child's existing sensors (``sensor.py``) and
calendar (``calendar.py``), so they reuse the identical
unique_id/device_info convention those modules already use:

- legacy/first child: device identifier is the bare ``entry_id``.
- any additional active child: device identifier is
  ``f"{entry_id}_{child['id']}"``.

This module factors that convention out ONCE for the four new platform
files (select.py/date.py/text.py/button.py) instead of re-deriving it a
fourth and fifth time - ``sensor.py``/``calendar.py`` are left untouched
(pre-existing duplication there is out of scope for this feature).

It also provides a tiny in-``hass.data`` registry so the button entity can
read the CURRENT (possibly restart-restored, possibly just-edited) values
of its sibling select/date/text entities directly - no device/entity
registry round-trip, no reliance on the state machine string formatting.
Each helper entity registers itself under the same ``(entry_id,
device_identifier)`` key it computes for its own device_info.
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, NamedTuple

from homeassistant.helpers.device_registry import DeviceInfo, async_get as async_get_device_registry
from homeassistant.helpers.entity_registry import (
    RegistryEntryDisabler,
    async_entries_for_config_entry,
    async_get as async_get_entity_registry,
)
from homeassistant.util import slugify

try:  # HA ab 2026.9: echte Child Devices
    from homeassistant.helpers.device_registry import ChildDeviceInfo
except ImportError:  # aeltere HA-Version: Fallback auf via_device (0.45.0)
    ChildDeviceInfo = None  # type: ignore[assignment,misc]

try:  # Typ der Child-Device-Eintraege (0.49.2, nur fuer die Erkennung)
    from homeassistant.helpers.device_registry import ChildDeviceEntry
except ImportError:
    ChildDeviceEntry = None  # type: ignore[assignment,misc]

from .const import (
    CARE_SCHEDULE_KEY,
    CONF_CARE_SCHEDULE_DISABLED_MARKER,
    DEVICE_GROUP_NAMES,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


MANUFACTURER = "Assemble/Nemborn (inoffiziell)"
MODEL = "LK Osnabrück Kita"


# Kind-Geraete-Identifier -> Registry-Id des Kind-Geraets, je Config-Entry in
# hass.data[DOMAIN][entry_id]["parent_device_ids"] (0.49.1, vorher ein
# Modul-Cache). Wird in async_ensure_devices vor dem Plattform-Setup gefuellt
# und in async_unload_entry entfernt; ChildDeviceInfo verlangt die Registry-Id
# (DeviceEntry.id) des Elterngeraets, nicht dessen Identifier.
_PARENT_IDS_KEY = "parent_device_ids"


def parent_device_ids(hass: Any, entry_id: str) -> dict[str, str]:
    """Eltern-Geraete-Ids eines Config-Entries (leer ohne hass/ohne Eintrag).

    Liest nur; legt nichts an (siehe :func:`_parent_ids_for_write`).
    """
    data = getattr(hass, "data", None)
    if not isinstance(data, dict):
        return {}
    entry_data = data.get(DOMAIN, {}).get(entry_id)
    if not isinstance(entry_data, dict):
        return {}
    return entry_data.get(_PARENT_IDS_KEY, {})


def _parent_ids_for_write(hass: Any, entry_id: str) -> dict[str, str]:
    entry_data = hass.data.setdefault(DOMAIN, {}).setdefault(entry_id, {})
    return entry_data.setdefault(_PARENT_IDS_KEY, {})


def async_clear_entry_data(hass: Any, entry_id: str) -> None:
    """Per-Entry-Daten (Eltern-Geraete-Ids) beim Entladen entfernen (0.49.1)."""
    data = getattr(hass, "data", None)
    if isinstance(data, dict):
        data.get(DOMAIN, {}).pop(entry_id, None)


class ChildDeviceContext(NamedTuple):
    """Everything a per-child Krankmeldung helper entity needs to attach itself."""

    device_identifier: str
    device_info: DeviceInfo
    child_id: int | None  # None only for the legacy child with no children resolved yet


def resolve_child_device_context(
    entry_id: str,
    username: str,
    child: dict[str, Any] | None = None,
    legacy_child_name: str | None = None,
    legacy_child_id: int | str | None = None,
    group: str | None = None,
    hass: Any = None,
) -> ChildDeviceContext:
    """Compute (device_identifier, DeviceInfo) exactly like sensor.py/calendar.py.

    ``child=None`` means the legacy/first child (flat ``entry_id`` device,
    same as every other LkosKitaChildEntityBase subclass); otherwise
    ``child`` is one of ``coordinator.children[1:]``.
    """
    if child is None:
        device_identifier = entry_id
        device_name = legacy_child_name or username
        child_id = None
    else:
        device_identifier = f"{entry_id}_{child['id']}"
        device_name = child.get("name") or str(child["id"])
        child_id = child["id"]

    if group:
        device_info = group_device_info(
            entry_id,
            username,
            group,
            child=child,
            legacy_child_name=legacy_child_name,
            legacy_child_id=legacy_child_id,
            hass=hass,
        )
    else:
        device_info = DeviceInfo(
            identifiers={(DOMAIN, device_identifier)},
            name=device_name,
            manufacturer=MANUFACTURER,
            model=MODEL,
        )
    return ChildDeviceContext(device_identifier, device_info, child_id)


def group_device_info(
    entry_id: str,
    username: str,
    group: str,
    child: dict[str, Any] | None = None,
    legacy_child_name: str | None = None,
    legacy_child_id: int | str | None = None,
    hass: Any = None,
) -> DeviceInfo:
    """Untergeraet einer Funktionsgruppe je Kind (Child Device, 0.45.1).

    Identifier ``(DOMAIN, f"{kind_id}_{gruppe}")`` (Kind-Id statt Entry-Id,
    damit zwei Kinder getrennte Untergeraete bekommen). Als
    ``ChildDeviceInfo`` mit ``parent_device_id`` = Registry-Id des
    Kind-Geraets (aus ``async_ensure_devices``), ohne
    via_device/Hersteller/Modell, Name nur ``"<Gruppe>"`` (0.46.4): HA stellt
    bei Child Devices den Namen des Elterngeraets selbst voran (voller Name
    und neue Entity-IDs), ein ``"<Kind> <Gruppe>"`` ergab den Kindnamen
    doppelt. Fallback (``ChildDeviceInfo`` nicht importierbar oder Eltern-Id
    unbekannt): ``DeviceInfo`` mit ``via_device`` und Name
    ``"<Kind> <Gruppe>"`` wie in 0.45.0. Ist die Id des Legacy-Kindes unbekannt (nur
    Alt-Aufrufer/Tests), dient die Entry-Id als Ersatz. Die Eltern-Id kommt
    seit 0.49.1 aus ``hass.data`` dieses Config-Entries (``hass`` None ->
    keine Eltern-Id -> Fallback).
    """
    if child is None:
        parent_identifier = entry_id
        child_name = legacy_child_name or username
        child_key = legacy_child_id if legacy_child_id is not None else entry_id
    else:
        parent_identifier = f"{entry_id}_{child['id']}"
        child_name = child.get("name") or str(child["id"])
        child_key = child["id"]
    identifiers = {(DOMAIN, f"{child_key}_{group}")}
    group_name = DEVICE_GROUP_NAMES[group]
    parent_id = parent_device_ids(hass, entry_id).get(parent_identifier)
    if ChildDeviceInfo is not None and parent_id:
        return ChildDeviceInfo(identifiers=identifiers, name=group_name, parent_device_id=parent_id)
    return DeviceInfo(
        identifiers=identifiers,
        name=f"{child_name} {group_name}",
        manufacturer=MANUFACTURER,
        model=MODEL,
        via_device=(DOMAIN, parent_identifier),
    )


def all_group_identifiers(children: list[dict[str, Any]]) -> set[str]:
    """Alle Gruppen-Identifier der aktuellen Kinder (fuer die Geraete-Entfernung)."""
    return {f"{child['id']}_{group}" for child in children for group in DEVICE_GROUP_NAMES}


def _info_kwargs(info: Any) -> dict[str, Any]:
    """DeviceInfo (Dict oder Dataclass ab HA 2026.11) als Keyword-Argumente."""
    as_dict = getattr(info, "as_dict", None)
    return dict(as_dict() if callable(as_dict) else info)


def _is_child_device(device: Any) -> bool:
    """Child Device erkennen, ohne ``via_device_id`` anzufassen (0.49.2).

    Typ ``ChildDeviceEntry`` (falls importierbar) oder gesetztes
    ``parent_device_id``. HA warnt beim Lesen von ``via_device_id`` auf
    Child Devices (ab 2027.9 Fehler).
    """
    if ChildDeviceEntry is not None and isinstance(device, ChildDeviceEntry):
        return True
    return bool(getattr(device, "parent_device_id", None))


def _drop_via_link(registry: Any, device: Any) -> None:
    """Migration aus 0.45.0: via-Link eines klassischen Geraets entfernen.

    Nur fuer klassische ``DeviceEntry`` ohne Eltern-Id; bei Child Devices
    wird ``via_device_id`` nie gelesen (0.49.2), HA kennt dort keinen
    via-Link. Idempotent: ohne Link passiert nichts. Fehler brechen das
    Setup nicht ab.
    """
    if _is_child_device(device):
        return
    if not getattr(device, "via_device_id", None):
        return
    try:
        registry.async_update_device(device.id, via_device_id=None)
    except Exception as err:  # noqa: BLE001 - nie das Setup blockieren
        _LOGGER.warning(
            "via_device_id des Untergeraets %s konnte nicht entfernt werden: %s",
            sorted(device.identifiers),
            err,
        )


def async_ensure_devices(hass: "HomeAssistant", entry: Any) -> None:
    """Kind-Geraete und Untergeraete im Device-Registry anlegen (vor den Plattformen).

    Ein Child Device verlangt die Registry-Id des bereits registrierten
    Kind-Geraets; deshalb zuerst Kind (Id wird gemerkt), dann Gruppen.
    Gleiche Identifier wie in 0.45.0: HA wandelt vorhandene Geraete in
    Child Devices um und behaelt deren Id. Ohne aufgeloeste Kinder passiert
    nichts.
    """
    children = entry.runtime_data.children if entry.runtime_data else []
    if not children:
        return
    registry = async_get_device_registry(hass)
    username = entry.data.get("username", "")
    parent_ids = _parent_ids_for_write(hass, entry.entry_id)
    parent_ids.clear()
    use_child = ChildDeviceInfo is not None and callable(
        getattr(registry, "async_get_or_create_child", None)
    )
    if not use_child:
        _LOGGER.warning(
            "ChildDeviceInfo/async_get_or_create_child nicht verfuegbar (aeltere "
            "Home-Assistant-Version): Untergeraete werden wie in 0.45.0 per via_device angelegt"
        )
    for idx, child in enumerate(children):
        kwargs: dict[str, Any] = (
            {"legacy_child_name": child.get("name"), "legacy_child_id": child.get("id")}
            if idx == 0
            else {}
        )
        sub = None if idx == 0 else child
        ctx = resolve_child_device_context(entry.entry_id, username, sub, kwargs.get("legacy_child_name"))
        parent = registry.async_get_or_create(
            config_entry_id=entry.entry_id, **_info_kwargs(ctx.device_info)
        )
        if use_child:
            parent_ids[ctx.device_identifier] = parent.id
        for group in DEVICE_GROUP_NAMES:
            info = group_device_info(entry.entry_id, username, group, child=sub, hass=hass, **kwargs)
            if use_child and ChildDeviceInfo is not None and isinstance(info, ChildDeviceInfo):
                device = registry.async_get_or_create_child(
                    config_entry_id=entry.entry_id,
                    identifiers=info.identifiers,
                    name=info.name,
                    parent_device_id=info.parent_device_id,
                )
                _drop_via_link(registry, device)
            else:
                registry.async_get_or_create(config_entry_id=entry.entry_id, **_info_kwargs(info))


# 0.46.1: Bringzeit/Abholzeit sind time-Entities; die alten text-Entities
# (unique_id "<geraet>_abholung_ankunft" / "_abholung_abholzeit") entfallen.
LEGACY_TIME_TEXT_KEYS = ("abholung_ankunft", "abholung_abholzeit")


def async_remove_legacy_time_texts(hass: "HomeAssistant", entry: Any) -> list[str]:
    """Remove ONLY the two old text registry entries per child (idempotent).

    Looks each one up by (``text``, ``lkos_kita``, unique_id) - never by
    entity_id pattern - so renamed entities are found and nothing else of
    this or another integration is touched. Without resolved children
    nothing happens. Returns the removed entity_ids (logged on INFO).
    """
    children = entry.runtime_data.children if entry.runtime_data else []
    if not children:
        return []
    registry = async_get_entity_registry(hass)
    removed: list[str] = []
    for idx, child in enumerate(children):
        device_identifier = entry.entry_id if idx == 0 else f"{entry.entry_id}_{child['id']}"
        for key in LEGACY_TIME_TEXT_KEYS:
            entity_id = registry.async_get_entity_id("text", DOMAIN, f"{device_identifier}_{key}")
            if entity_id is None:
                continue
            registry.async_remove(entity_id)
            removed.append(entity_id)
            _LOGGER.info(
                "Alte text-Entity %s entfernt (seit 0.46.1 time-Entity fuer Bringzeit/Abholzeit)",
                entity_id,
            )
    return removed


# 0.47.0: Sensor "Tagesmitteilung zuletzt" (unique_id "<geraet>_last_message") entfaellt.
OBSOLETE_SENSOR_KEYS = ("last_message",)


def async_remove_last_message_sensors(hass: "HomeAssistant", entry: Any) -> list[str]:
    """Remove ONLY the old last_message sensor registry entry per child (idempotent).

    Lookup by (``sensor``, ``lkos_kita``, unique_id), never by entity_id
    pattern; ``messenger_last_message`` and other entities stay untouched.
    Returns the removed entity_ids (logged on INFO).
    """
    children = entry.runtime_data.children if entry.runtime_data else []
    if not children:
        return []
    registry = async_get_entity_registry(hass)
    removed: list[str] = []
    for idx, child in enumerate(children):
        device_identifier = entry.entry_id if idx == 0 else f"{entry.entry_id}_{child['id']}"
        for key in OBSOLETE_SENSOR_KEYS:
            entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{device_identifier}_{key}")
            if entity_id is None:
                continue
            registry.async_remove(entity_id)
            removed.append(entity_id)
            _LOGGER.info(
                "Sensor %s entfernt (seit 0.47.0 ersetzt durch Tagesmitteilung Verlauf/Heute)",
                entity_id,
            )
    return removed


# --- Krankmeldung helper-entity registry (button.py reads this) ---

_REGISTRY_KEY = "krankmeldung_helpers"

# Keys used both as the registry's inner dict keys and as the
# human-readable field names in error messages.
HELPER_TYP = "typ"
HELPER_GRUND = "grund"
HELPER_VON = "von"
HELPER_BIS = "bis"
HELPER_KOMMENTAR = "kommentar"


def _registry(hass: "HomeAssistant") -> dict[tuple[str, str], dict[str, Any]]:
    domain_data = hass.data.setdefault(DOMAIN, {})
    return domain_data.setdefault(_REGISTRY_KEY, {})


def register_krankmeldung_helper(
    hass: "HomeAssistant",
    entry_id: str,
    device_identifier: str,
    kind: str,
    entity: Any,
) -> None:
    """Register one Krankmeldung helper entity so the button can find it."""
    _registry(hass).setdefault((entry_id, device_identifier), {})[kind] = entity
    try:
        entity._lkos_helper_ctx = (hass, entry_id, device_identifier)
    except AttributeError:  # pragma: no cover - slots/frozen test doubles
        pass


# --- Aenderungs-Listener der Helfer (0.46.2, Vorschau-Sensor) ---

_LISTENER_KEY = "helper_listeners"


def add_helper_listener(
    hass: "HomeAssistant", entry_id: str, device_identifier: str, listener: Any
) -> Any:
    """Call ``listener()`` whenever a helper of this device writes its state.

    Returns the unsubscribe callable (for ``async_on_remove``).
    """
    listeners = hass.data.setdefault(DOMAIN, {}).setdefault(_LISTENER_KEY, {})
    bucket = listeners.setdefault((entry_id, device_identifier), [])
    bucket.append(listener)

    def _remove() -> None:
        if listener in bucket:
            bucket.remove(listener)

    return _remove


def notify_helper_change(hass: Any, entry_id: str, device_identifier: str) -> None:
    """Inform the listeners of one device (fail-open: a listener error is only logged)."""
    if hass is None:
        return
    listeners = hass.data.get(DOMAIN, {}).get(_LISTENER_KEY, {})
    for listener in list(listeners.get((entry_id, device_identifier), [])):
        try:
            listener()
        except Exception:  # noqa: BLE001 - eine Vorschau darf nie die Eingabe stoeren
            _LOGGER.debug("Helper listener failed", exc_info=True)


class HelperChangeNotifier:
    """Mixin (vor der Basisklasse): meldet jede Wertaenderung an die Listener.

    Die Basisklasse schreibt ihren State in ``_state_changed()``; das Mixin
    ruft danach die Listener (``async_write_ha_state`` ist in HA ``@final``
    und wird deshalb nicht ueberschrieben).
    """

    def _notify_helper_change(self) -> None:
        ctx = getattr(self, "_lkos_helper_ctx", None)
        if ctx is not None:
            notify_helper_change(*ctx)

    def _state_changed(self) -> None:
        super()._state_changed()  # type: ignore[misc]
        self._notify_helper_change()


def get_krankmeldung_helpers(
    hass: "HomeAssistant", entry_id: str, device_identifier: str
) -> dict[str, Any]:
    """Return ``{"typ": entity, "grund": entity, ...}`` for one child's device."""
    return _registry(hass).get((entry_id, device_identifier), {})


# --- Abholung (deviating pickup, dry run) helper kinds ---
# Same registry as the Krankmeldung helpers (register_krankmeldung_helper /
# get_krankmeldung_helpers), only with distinct kind keys.
HELPER_ABHOLUNG_DATUM = "abholung_datum"
HELPER_ABHOLUNG_PERSON = "abholung_person"
HELPER_ABHOLUNG_FREITEXT = "abholung_freitext"
HELPER_ABHOLUNG_KOMMENTAR = "abholung_kommentar"
HELPER_ABHOLUNG_ANKUNFT = "abholung_ankunft"
HELPER_ABHOLUNG_ABHOLZEIT = "abholung_abholzeit"
ABHOLUNG_HELPER_KINDS = (
    HELPER_ABHOLUNG_DATUM,
    HELPER_ABHOLUNG_PERSON,
    HELPER_ABHOLUNG_FREITEXT,
    HELPER_ABHOLUNG_KOMMENTAR,
    HELPER_ABHOLUNG_ANKUNFT,
    HELPER_ABHOLUNG_ABHOLZEIT,
)


# --- Check-in Nachricht (Tagesmitteilung, dry run) helper kinds ---
HELPER_CHECKIN_MESSAGE_TEXT = "checkin_message_text"
HELPER_CHECKIN_MESSAGE_DATUM = "checkin_message_datum"
CHECKIN_MESSAGE_HELPER_KINDS = (
    HELPER_CHECKIN_MESSAGE_TEXT,
    HELPER_CHECKIN_MESSAGE_DATUM,
)


def async_fix_doubled_entity_ids(hass: "HomeAssistant", entry: Any) -> list[tuple[str, str]]:
    """Einmalige Korrektur der Entity-IDs mit doppeltem Kindnamen (0.46.4).

    Bis 0.46.3 hiessen die Untergeraete ``"<Kind> <Gruppe>"``; HA stellt bei
    Child Devices den Elternnamen selbst voran, neu angelegte Entities
    bekamen so ``DOMAIN.X_X_REST`` (X = slug des Kindnamens). Nur Entities
    dieses Config-Entries und dieser Integration mit genau diesem Muster
    werden auf ``DOMAIN.X_REST`` umbenannt, wenn das Ziel frei ist; sonst nur
    eine Warnung. Idempotent: nach der Korrektur passt das Muster nicht mehr.
    Gibt die Paare (alt, neu) zurueck.
    """
    children = entry.runtime_data.children if entry.runtime_data else []
    slugs = sorted(
        {slugify(name) for child in children if (name := child.get("name"))} - {""},
        key=len,
        reverse=True,
    )
    if not slugs:
        return []
    registry = async_get_entity_registry(hass)
    renamed: list[tuple[str, str]] = []
    for reg_entry in async_entries_for_config_entry(registry, entry.entry_id):
        if reg_entry.platform != DOMAIN:
            continue
        domain, object_id = reg_entry.entity_id.split(".", 1)
        slug = next((x for x in slugs if object_id.startswith(f"{x}_{x}_")), None)
        if slug is None or len(object_id) <= 2 * len(slug) + 2:
            continue
        target = f"{domain}.{object_id[len(slug) + 1:]}"
        if registry.async_get(target) is not None:
            _LOGGER.warning(
                "Entity-ID %s nicht korrigiert: Ziel %s ist schon vergeben",
                reg_entry.entity_id,
                target,
            )
            continue
        try:
            registry.async_update_entity(reg_entry.entity_id, new_entity_id=target)
        except ValueError as err:
            _LOGGER.warning(
                "Entity-ID %s konnte nicht auf %s korrigiert werden: %s",
                reg_entry.entity_id,
                target,
                err,
            )
            continue
        renamed.append((reg_entry.entity_id, target))
        _LOGGER.info("Entity-ID %s -> %s (doppelter Kindname entfernt)", reg_entry.entity_id, target)
    return renamed


# 0.49.3: Verlauf-Sensor (unique_id "<geraet>_daily_messages") mit Alt-ID
# (z. B. "sensor.lkos_kita_<konto>_tagesmitteilungen") einheitlich benennen.
DAILY_MESSAGES_KEY = "daily_messages"
DAILY_MESSAGES_OBJECT_SUFFIX = "tagesmitteilung_verlauf"


def async_migrate_daily_messages_entity_ids(hass: "HomeAssistant", entry: Any) -> list[tuple[str, str]]:
    """Einmalige, idempotente Umbenennung des Verlauf-Sensors je Kind (0.49.3).

    Sucht per (``sensor``, ``lkos_kita``, unique_id) - nie per
    entity_id-Muster. Beginnt die entity_id nicht mit ``sensor.<kindslug>_``,
    wird sie auf ``sensor.<kindslug>_tagesmitteilung_verlauf`` umbenannt,
    sofern frei; sonst nur eine Warnung. Neuinstallationen erhalten diese ID
    bereits von HA (Kind + Untergeraet "Tagesmitteilung" + Name "Verlauf").
    Gibt die Paare (alt, neu) zurueck.
    """
    children = entry.runtime_data.children if entry.runtime_data else []
    if not children:
        return []
    registry = async_get_entity_registry(hass)
    renamed: list[tuple[str, str]] = []
    for idx, child in enumerate(children):
        slug = slugify(child.get("name") or "")
        if not slug:
            continue
        device_identifier = entry.entry_id if idx == 0 else f"{entry.entry_id}_{child['id']}"
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{device_identifier}_{DAILY_MESSAGES_KEY}"
        )
        if entity_id is None or entity_id.startswith(f"sensor.{slug}_"):
            continue
        target = f"sensor.{slug}_{DAILY_MESSAGES_OBJECT_SUFFIX}"
        if registry.async_get(target) is not None:
            _LOGGER.warning(
                "Entity-ID %s nicht umbenannt: Ziel %s ist schon vergeben", entity_id, target
            )
            continue
        try:
            registry.async_update_entity(entity_id, new_entity_id=target)
        except ValueError as err:
            _LOGGER.warning(
                "Entity-ID %s konnte nicht auf %s umbenannt werden: %s", entity_id, target, err
            )
            continue
        renamed.append((entity_id, target))
        _LOGGER.info("Entity-ID %s -> %s (Verlauf einheitlich benannt)", entity_id, target)
    return renamed


def async_disable_care_schedule_default(hass: "HomeAssistant", entry: Any) -> list[str]:
    """Betreuungsplan bestehender Installationen einmalig deaktivieren (0.49.4).

    Nur ohne Merker ``care_schedule_default_disabled_v1`` in ``entry.data``
    und nur Eintraege mit ``disabled_by`` None (per (``sensor``,
    ``lkos_kita``, unique_id)) bekommen ``disabled_by=INTEGRATION``; danach
    wird der Merker gesetzt, ein spaeter vom Nutzer wieder aktivierter
    Sensor wird nie erneut deaktiviert. Ohne aufgeloeste Kinder passiert
    nichts (Merker bleibt offen). Gibt die deaktivierten entity_ids zurueck.
    """
    if entry.data.get(CONF_CARE_SCHEDULE_DISABLED_MARKER):
        return []
    children = entry.runtime_data.children if entry.runtime_data else []
    if not children:
        return []
    registry = async_get_entity_registry(hass)
    disabled: list[str] = []
    for idx, child in enumerate(children):
        device_identifier = entry.entry_id if idx == 0 else f"{entry.entry_id}_{child['id']}"
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{device_identifier}_{CARE_SCHEDULE_KEY}"
        )
        if entity_id is None:
            continue
        reg_entry = registry.async_get(entity_id)
        if reg_entry is None or reg_entry.disabled_by is not None:
            continue
        registry.async_update_entity(entity_id, disabled_by=RegistryEntryDisabler.INTEGRATION)
        disabled.append(entity_id)
        _LOGGER.info("Betreuungsplan %s standardmaessig deaktiviert (0.49.4)", entity_id)
    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_CARE_SCHEDULE_DISABLED_MARKER: True}
    )
    return disabled
