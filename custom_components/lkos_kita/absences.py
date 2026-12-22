"""Pure helpers: merge Cause/Comment from the absence history into calendar items.

The calendar ``Absence`` item (``GET /calendar/calendaritems``) carries
neither ``Cause`` nor ``Comment``; both only exist in the absence history
``GET /users/{childId}/absence?type=Illness|DayOff`` (APK analysis, static,
NOT live-confirmed): entries with ``Id``, ``Type``, ``Cause``, ``Comment``,
``FirstAbsentDay``, ``LastAbsentDay``, ``UserId``.

Matching (an item is only enriched if the match is unambiguous):

1. by id: the item's ``Id`` equals the history entry's ``Id`` (compared as
   strings; exactly one entry);
2. fallback: same absence type AND the item's ``Recipients`` contain the
   child AND the item's start date lies within ``FirstAbsentDay`` ..
   ``LastAbsentDay`` of exactly one entry.

Only non-empty ``Cause``/``Comment`` strings are merged and an existing
value in the item is never overwritten. Inputs are never mutated.

Detail fallback (0.41.0): when the history yields nothing, the calendar asks
``GET /absence/{id}`` (APK recon only; response structure NOT live-confirmed).
``extract_detail`` reads ``Cause``/``Comment`` defensively (case-insensitive,
several candidate key names, ``Cause`` as text, dict or enum name, translated
to the German dropdown text via the select translations in strings.json).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .common import parse_dt, text

ABSENCE_TYPES = ("Illness", "DayOff")


def _is_absence(item: Any) -> bool:
    return isinstance(item, dict) and item.get("ItemType") == "Absence"


def _item_type(item: dict[str, Any]) -> str | None:
    value = item.get("AbsenceType") or item.get("absenceType")
    return value if value in ABSENCE_TYPES else None


def absence_types_in(items: Any) -> list[str]:
    """Distinct known absence types (sorted) present among calendar items."""
    found = {
        t
        for item in (items if isinstance(items, list) else [])
        if _is_absence(item) and (t := _item_type(item)) is not None
    }
    return sorted(found)


def _has_recipient(item: dict[str, Any], child_id: int) -> bool:
    recipients = item.get("Recipients")
    if not isinstance(recipients, list):
        return False
    for recipient in recipients:
        if isinstance(recipient, dict) and text(recipient.get("Id")) == str(child_id):
            return True
    return False


def _covers(entry: dict[str, Any], day) -> bool:
    first = parse_dt(entry.get("FirstAbsentDay"))
    if first is None:
        return False
    last = parse_dt(entry.get("LastAbsentDay")) or first
    return first.date() <= day <= last.date()


def _match(item: dict[str, Any], entries: list[dict[str, Any]], child_id: int) -> dict[str, Any] | None:
    item_id = text(item.get("Id"))
    if item_id is not None:
        by_id = [e for e in entries if text(e.get("Id")) == item_id]
        if len(by_id) == 1:
            return by_id[0]
        if len(by_id) > 1:
            return None
    start = parse_dt(item.get("StartDate"))
    if start is None or not _has_recipient(item, child_id):
        return None
    covering = [e for e in entries if _covers(e, start.date())]
    return covering[0] if len(covering) == 1 else None


def merge_absence_details(items: Any, histories: Any, child_id: int) -> Any:
    """Return ``items`` with ``Cause``/``Comment`` merged from ``histories``.

    ``histories`` maps absence type -> raw history list (``None``/garbage
    tolerated). Items are copied only when something is merged; anything
    unmatched or ambiguous is returned unchanged.
    """
    if not isinstance(items, list) or not isinstance(histories, dict):
        return items
    out = []
    for item in items:
        if not _is_absence(item):
            out.append(item)
            continue
        absence_type = _item_type(item)
        raw = histories.get(absence_type) if absence_type else None
        entries = [e for e in raw if isinstance(e, dict)] if isinstance(raw, list) else []
        entry = _match(item, entries, child_id) if entries else None
        if entry is None:
            out.append(item)
            continue
        merged = dict(item)
        for field in ("Cause", "Comment"):
            value = text(entry.get(field))
            if value is not None and not merged.get(field):
                merged[field] = value
        out.append(merged)
    return out


# --- Detail fallback (GET /absence/{id}, structure NOT live-confirmed) ----------

_CAUSE_KEYS = ("cause", "reason", "illness", "illnesscause", "absencecause", "grund")
_COMMENT_KEYS = ("comment", "comments", "note", "notes", "remark", "message")
_NAME_KEYS = ("name", "text", "title", "value", "displayname")


def _norm(value: str) -> str:
    return re.sub(r"[^0-9a-z\u00e4\u00f6\u00fc\u00df]", "", value.casefold())


@lru_cache(maxsize=1)
def _cause_lookup() -> dict[str, str]:
    """Normalised German/English cause name -> German dropdown text (fail-open)."""
    try:
        path = Path(__file__).with_name("strings.json")
        states = json.loads(path.read_text(encoding="utf-8"))["entity"]["select"]["krankmeldung_grund"]["state"]
    except Exception:  # noqa: BLE001 - translation is optional
        return {}
    lookup: dict[str, str] = {}
    for german, english in states.items():
        lookup[_norm(german)] = german
        lookup[_norm(str(english))] = german
    return lookup


def _get_ci(data: dict[str, Any], keys: tuple[str, ...]) -> Any:
    lowered = {str(k).casefold(): v for k, v in data.items()}
    for key in keys:
        if key in lowered and lowered[key] not in (None, ""):
            return lowered[key]
    return None


def _scalar_text(value: Any) -> str | None:
    if isinstance(value, dict):
        value = _get_ci(value, _NAME_KEYS)
    return text(value)


def extract_detail(raw: Any, child_id: int | None = None) -> dict[str, str]:
    """``Cause``/``Comment`` from a ``GET /absence/{id}`` response, else ``{}``.

    Accepts a dict or a one-element list. A record whose ``UserId``/``ChildId``
    names another child is rejected. Never raises.
    """
    if isinstance(raw, list):
        dicts = [e for e in raw if isinstance(e, dict)]
        raw = dicts[0] if len(dicts) == 1 else None
    if not isinstance(raw, dict):
        return {}
    owner = text(_get_ci(raw, ("userid", "childid")))
    if owner is not None and child_id is not None and owner != str(child_id):
        return {}
    out: dict[str, str] = {}
    cause = _scalar_text(_get_ci(raw, _CAUSE_KEYS))
    if cause:
        out["Cause"] = _cause_lookup().get(_norm(cause), cause)
    comment = _scalar_text(_get_ci(raw, _COMMENT_KEYS))
    if comment:
        out["Comment"] = comment
    return out


def detail_candidate_ids(item: Any) -> list[str]:
    """Ids to try for ``GET /absence/{id}``: ``Id`` first, then ``AbsenceTypeId``."""
    if not isinstance(item, dict):
        return []
    ids: list[str] = []
    for key in ("Id", "AbsenceTypeId"):
        value = text(item.get(key))
        if value is not None and value not in ids:
            ids.append(value)
    return ids


def needs_detail(item: Any) -> bool:
    """Absence item without Cause and Comment that has an id to ask for."""
    return (
        _is_absence(item)
        and not item.get("Cause")
        and not item.get("Comment")
        and bool(detail_candidate_ids(item))
    )


def apply_detail(item: dict[str, Any], detail: Any) -> dict[str, Any]:
    """Copy of ``item`` with non-empty ``Cause``/``Comment`` added (never overwritten)."""
    if not isinstance(detail, dict) or not detail:
        return item
    merged = dict(item)
    for field in ("Cause", "Comment"):
        value = text(detail.get(field))
        if value is not None and not merged.get(field):
            merged[field] = value
    return merged
