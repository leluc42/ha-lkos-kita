"""Pure helpers for the Bulletin ("Posts") feed.

Source: GET /users/{parentUserId}/bulletin (see api.py ``get_bulletin``).
The response shape is only known from the decompiled app models (recon),
NOT from a live payload, so every function here degrades gracefully:
missing fields become ``None``, unexpected shapes yield ``None``/empty.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .common import get_ci

# Number of newest items exposed in the ``items`` attribute: all that the
# coordinator fetches (api.get_bulletin default take=10), read and unread.
MAX_ITEMS = 10
# Max length of the teaser shown per item (incl. the trailing ellipsis).
MAX_TEASER_LENGTH = 200


def _parse_published(value: Any) -> datetime | None:
    """Parse ``PublishDate`` into a timezone-aware datetime, or None.

    The API sends naive local wall-clock strings (``2026-12-10T08:00:00``);
    like calendar.py's ``_parse_dt`` they are localized to HA's configured
    time zone (attached, not shifted). Never raises.
    """
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            parsed = datetime.fromisoformat(text)
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
    return parsed


def _text(value: Any) -> str | None:
    """Scalar -> str; None/bool/containers/empty -> None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (str, int, float)):
        text = str(value)
        return text if text else None
    return None


def _shorten(text: str | None) -> str | None:
    if text is not None and len(text) > MAX_TEASER_LENGTH:
        return text[: MAX_TEASER_LENGTH - 1].rstrip() + "\u2026"
    return text


def summarize_bulletin(raw: Any) -> dict[str, Any] | None:
    """Condense a raw bulletin array for the sensor.

    Returns ``None`` when ``raw`` is not a list (failed fetch/unexpected
    shape -> sensor state unknown). Otherwise a dict with ``unread`` (count
    of entries whose ``IsRead`` is the JSON bool ``False``), ``latest_*``
    of the newest entry and ``items`` (newest ``MAX_ITEMS``, newest first;
    undated entries last, original order kept).
    """
    if not isinstance(raw, list):
        return None
    entries: list[tuple[datetime | None, dict[str, Any]]] = []
    unread = 0
    for item in raw:
        if not isinstance(item, dict):
            continue
        is_read = get_ci(item, "IsRead")
        read = is_read if isinstance(is_read, bool) else None
        if read is False:
            unread += 1
        published = _parse_published(get_ci(item, "PublishDate"))
        entries.append(
            (
                published,
                {
                    "type": _text(get_ci(item, "Type")),
                    "title": _text(get_ci(item, "Title")),
                    "teaser": _shorten(_text(get_ci(item, "Teaser"))),
                    "published": published.isoformat() if published else None,
                    "read": read,
                },
            )
        )
    # Stable sort: dated newest first, undated after all dated ones.
    entries.sort(
        key=lambda e: e[0].timestamp() if e[0] is not None else float("-inf"),
        reverse=True,
    )
    items = [e[1] for e in entries[:MAX_ITEMS]]
    latest = items[0] if items else {}
    return {
        "unread": unread,
        "latest_title": latest.get("title"),
        "latest_type": latest.get("type"),
        "latest_published": latest.get("published"),
        "items": items,
    }
