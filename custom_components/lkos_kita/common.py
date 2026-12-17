"""Small pure helpers shared by the optional read-only summary modules."""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.util import dt as dt_util


def parse_dt(value: Any) -> datetime | None:
    """Parse an API date/datetime into a timezone-aware datetime, or None.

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


def text(value: Any) -> str | None:
    """Scalar -> stripped str; None/bool/containers/empty -> None."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (str, int, float)):
        out = str(value).strip()
        return out or None
    return None


def local_today() -> date:
    """Today's date in Home Assistant's configured time zone."""
    return dt_util.now().date()
