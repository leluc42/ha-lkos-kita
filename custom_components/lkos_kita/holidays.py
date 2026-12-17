"""Pure helpers for the Urlaubszeiten/Ferien sensor.

Sources (APK analysis, static - NOT live-confirmed, see api.py):
``GET /users/{childId}/holidayperiods`` -> ``HolidayPeriod[]`` (``Id``,
``Name``, ``HolidayStart``, ``HolidayEnd``, ``Deadline``, ``ShowFrom``,
``IsComplete``) and ``GET /users/{childId}/vacationperiods`` ->
``VacationPeriodWrapper[]`` (``ChildId``, ``VacationPeriods[]`` with
``VacationPeriodId``, ``VacationPeriodName``, ``Days[]{DayId,
InstitutionId, date}``). Vacation periods carry no explicit start/end, so
the first/last day of ``Days`` is used. Every function degrades
gracefully: unexpected shapes yield ``None``/empty, never an exception.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.util import dt as dt_util

from .common import local_today, parse_dt, text

MAX_ITEMS = 5
MAX_TITLE_LENGTH = 100


def _shorten(value: str | None) -> str | None:
    if value is not None and len(value) > MAX_TITLE_LENGTH:
        return value[: MAX_TITLE_LENGTH - 1].rstrip() + "\u2026"
    return value


def _holiday_items(raw: Any) -> list[tuple[datetime | None, datetime | None, dict[str, Any]]]:
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict):
            continue
        start = parse_dt(item.get("HolidayStart"))
        end = parse_dt(item.get("HolidayEnd"))
        out.append((start, end, _entry(item.get("Name"), start, end, "holiday")))
    return out


def _vacation_items(raw: Any) -> list[tuple[datetime | None, datetime | None, dict[str, Any]]]:
    out = []
    if not isinstance(raw, list):
        return out
    for wrapper in raw:
        periods = wrapper.get("VacationPeriods") if isinstance(wrapper, dict) else None
        if not isinstance(periods, list):
            continue
        for period in periods:
            if not isinstance(period, dict):
                continue
            days = period.get("Days")
            parsed = [
                d
                for d in (
                    parse_dt(day.get("date") or day.get("Date"))
                    for day in (days if isinstance(days, list) else [])
                    if isinstance(day, dict)
                )
                if d is not None
            ]
            start = min(parsed) if parsed else None
            end = max(parsed) if parsed else None
            out.append((start, end, _entry(period.get("VacationPeriodName"), start, end, "vacation")))
    return out


def _entry(title: Any, start: datetime | None, end: datetime | None, kind: str) -> dict[str, Any]:
    return {
        "title": _shorten(text(title)),
        "from": start.isoformat() if start else None,
        "to": end.isoformat() if end else None,
        "kind": kind,
    }


def summarize_holidays(
    holiday_raw: Any, vacation_raw: Any, today: date | None = None
) -> dict[str, Any] | None:
    """Condense holiday + vacation periods for the sensor.

    Returns ``None`` when neither source is a list (both fetches failed or
    unexpected shape -> sensor state unknown). Otherwise ``count`` (periods
    that have not ended yet, i.e. end - or start if there is no end - on or
    after ``today``), ``next_*`` of the earliest one and ``items`` (the
    next ``MAX_ITEMS`` by start date).
    """
    if not isinstance(holiday_raw, list) and not isinstance(vacation_raw, list):
        return None
    today = today or local_today()
    upcoming = []
    for start, end, entry in _holiday_items(holiday_raw) + _vacation_items(vacation_raw):
        last = end or start
        if last is None or last.date() < today:
            continue
        upcoming.append((start or end, entry))
    upcoming.sort(key=lambda e: e[0].timestamp())
    items = [e[1] for e in upcoming[:MAX_ITEMS]]
    nxt = items[0] if items else {}
    return {
        "count": len(upcoming),
        "next_title": nxt.get("title"),
        "next_from": nxt.get("from"),
        "next_to": nxt.get("to"),
        "items": items,
    }


def holiday_periods(holiday_raw: Any, vacation_raw: Any) -> list[dict[str, Any]]:
    """Holiday + vacation periods as local calendar dates for the calendar.

    Each entry: ``kind`` (``holiday``/``vacation``), ``title`` (or ``None``),
    ``start``/``end`` (inclusive local ``date``). A missing end falls back to
    the start (and vice versa); periods without any date or with end before
    start are dropped. Aware datetimes are converted to the HA time zone
    first. Never raises; unexpected shapes yield ``[]``.
    """

    def _local_date(value: datetime | None) -> date | None:
        if value is None:
            return None
        return value.astimezone(dt_util.DEFAULT_TIME_ZONE).date()

    out: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for start, end, entry in _holiday_items(holiday_raw) + _vacation_items(vacation_raw):
        first, last = _local_date(start), _local_date(end)
        first = first or last
        last = last or first
        if first is None or last is None or last < first:
            continue
        key = (entry["kind"], entry["title"], first, last)
        if key in seen:
            continue
        seen.add(key)
        out.append({"kind": entry["kind"], "title": entry["title"], "start": first, "end": last})
    return out
