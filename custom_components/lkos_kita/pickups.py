"""Pure helpers for the Abholpersonen sensor.

Source: ``GET /users/{parentUserId}/GetPickupPersons``: live a list of
``{Id, Name, ProfileImageId}`` (PascalCase; APK model had lower-case
``id``/``name`` - both are read case-insensitively). Privacy: only the ``name`` is ever exposed - no ids,
image ids, phone numbers or other contact data. The app model carries no
relationship field, so none is shown.
"""
from __future__ import annotations

from typing import Any

from .common import text

MAX_NAME_LENGTH = 100


def _field(entry: dict[str, Any], key: str) -> Any:
    """Case-insensitive dict lookup (live API: ``Id``/``Name``; app model: ``id``/``name``)."""
    if key in entry:
        return entry[key]
    wanted = key.lower()
    for k, v in entry.items():
        if isinstance(k, str) and k.lower() == wanted:
            return v
    return None


def summarize_pickup_persons(raw: Any) -> dict[str, Any] | None:
    """Condense the pickup-person list: ``{"count": n, "persons": [{"name"}]}``.

    ``None`` when ``raw`` is not a list (failed fetch/unexpected shape ->
    sensor state unknown); entries without a usable name are skipped.
    """
    if not isinstance(raw, list):
        return None
    persons: list[dict[str, str]] = []
    for entry in raw:
        name = text(_field(entry, "name") if isinstance(entry, dict) else None)
        if name is None:
            continue
        if len(name) > MAX_NAME_LENGTH:
            name = name[: MAX_NAME_LENGTH - 1].rstrip() + "\u2026"
        persons.append({"name": name})
    return {"count": len(persons), "persons": persons}


def pickup_person_ids(raw: Any) -> dict[str, int]:
    """Map pickup-person name -> ProxyId from the raw ``GetPickupPersons`` list.

    Used only internally to resolve a selected name into the ``ProxyId`` of
    the (dry-run) override body; the id is never exposed in entity
    attributes or notifications. Entries without usable name or integer id
    are skipped; on duplicate names the first one wins (names are the only
    thing the user sees, so a duplicate could not be told apart anyway).
    """
    result: dict[str, int] = {}
    if not isinstance(raw, list):
        return result
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        name = text(_field(entry, "name"))
        ident = _field(entry, "id")
        if name is None or isinstance(ident, bool) or not isinstance(ident, int):
            continue
        if len(name) > MAX_NAME_LENGTH:
            name = name[: MAX_NAME_LENGTH - 1].rstrip() + "\u2026"
        result.setdefault(name, ident)
    return result
