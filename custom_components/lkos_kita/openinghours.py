"""Pure helpers for the Öffnungszeiten sensor.

Source: ``GET /institutions/{institutionId}/openinghours`` (APK analysis,
static - NOT live-confirmed): a single object ``InstitutionOpeningHours``
with ``MondayOpen``/``MondayClose`` ... ``SundayOpen``/``SundayClose`` as
time strings. Only the wall-clock ``HH:MM`` part is used (no time zone
involved). A day without a valid open+close pair counts as closed.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from .common import local_today

_DAYS = (
    ("Monday", "Montag"),
    ("Tuesday", "Dienstag"),
    ("Wednesday", "Mittwoch"),
    ("Thursday", "Donnerstag"),
    ("Friday", "Freitag"),
    ("Saturday", "Samstag"),
    ("Sunday", "Sonntag"),
)
CLOSED = "geschlossen"
_TIME_RE = re.compile(r"(\d{1,2}):(\d{2})")


def _hhmm(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    match = _TIME_RE.search(value)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return f"{hour:02d}:{minute:02d}"


def _day_text(raw: dict[str, Any], english: str) -> str:
    opens = _hhmm(raw.get(f"{english}Open"))
    closes = _hhmm(raw.get(f"{english}Close"))
    if opens is None or closes is None or opens == closes:
        return CLOSED
    return f"{opens}-{closes}"


def summarize_opening_hours(raw: Any, today: date | None = None) -> dict[str, Any] | None:
    """Condense the opening hours for the sensor.

    Returns ``None`` when ``raw`` is not a non-empty dict (failed fetch or
    unexpected shape -> sensor state unknown). Otherwise ``today`` (e.g.
    ``"07:00-16:00"`` or ``"geschlossen"``) and ``week`` (German weekday ->
    same text).
    """
    if not isinstance(raw, dict) or not raw:
        return None
    today = today or local_today()
    week = {german: _day_text(raw, english) for english, german in _DAYS}
    return {"today": week[_DAYS[today.weekday()][1]], "week": week}
