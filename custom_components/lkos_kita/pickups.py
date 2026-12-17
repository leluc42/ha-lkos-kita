"""Pure helpers for the Abholpersonen sensor.

Source: ``GET /users/{parentUserId}/GetPickupPersons`` (APK analysis,
static - NOT live-confirmed): ``PickupPerson[]`` with ``id``, ``name`` and
``ProfileImageId``. Privacy: only the ``name`` is ever exposed - no ids,
image ids, phone numbers or other contact data. The app model carries no
relationship field, so none is shown.
"""
from __future__ import annotations

from typing import Any

from .common import text

MAX_NAME_LENGTH = 100


def summarize_pickup_persons(raw: Any) -> dict[str, Any] | None:
    """Condense the pickup-person list: ``{"count": n, "persons": [{"name"}]}``.

    ``None`` when ``raw`` is not a list (failed fetch/unexpected shape ->
    sensor state unknown); entries without a usable name are skipped.
    """
    if not isinstance(raw, list):
        return None
    persons: list[dict[str, str]] = []
    for entry in raw:
        name = text(entry.get("name") if isinstance(entry, dict) else None)
        if name is None:
            continue
        if len(name) > MAX_NAME_LENGTH:
            name = name[: MAX_NAME_LENGTH - 1].rstrip() + "\u2026"
        persons.append({"name": name})
    return {"count": len(persons), "persons": persons}
