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

from datetime import date, datetime, time, timedelta
from typing import Any

from homeassistant.util import dt as dt_util

from .common import get_ci, local_today, parse_dt, text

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
        start = parse_dt(get_ci(item, "HolidayStart"))
        end = parse_dt(get_ci(item, "HolidayEnd"))
        out.append((start, end, _entry(get_ci(item, "Name"), start, end, "holiday")))
    return out


def _vacation_items(raw: Any) -> list[tuple[datetime | None, datetime | None, dict[str, Any]]]:
    out = []
    if not isinstance(raw, list):
        return out
    for wrapper in raw:
        periods = get_ci(wrapper, "VacationPeriods") if isinstance(wrapper, dict) else None
        if not isinstance(periods, list):
            continue
        for period in periods:
            if not isinstance(period, dict):
                continue
            days = get_ci(period, "Days")
            parsed = [
                d
                for d in (
                    parse_dt(get_ci(day, "date"))
                    for day in (days if isinstance(days, list) else [])
                    if isinstance(day, dict)
                )
                if d is not None
            ]
            start = min(parsed) if parsed else None
            end = max(parsed) if parsed else None
            out.append((start, end, _entry(get_ci(period, "VacationPeriodName"), start, end, "vacation")))
    return out


def _entry(title: Any, start: datetime | None, end: datetime | None, kind: str) -> dict[str, Any]:
    return {
        "title": _shorten(text(title)),
        "from": start.isoformat() if start else None,
        "to": end.isoformat() if end else None,
        "kind": kind,
    }


VACATION_LOKALISE_KEY = "attendance_vacation"
HOLIDAY_ITEM_TYPE = "institutionholiday"
FALLBACK_VACATION_TITLE = "Urlaub"


def _local_date(value: datetime | None) -> date | None:
    if value is None:
        return None
    return value.astimezone(dt_util.DEFAULT_TIME_ZONE).date()


def vacation_days_from_attendance(attendance_weeks: Any) -> list[date]:
    """Sorted, unique dates of ``Attendance_Vacation`` days in ``attendanceWeeks``.

    Live shape: ``AttendanceDays[]`` with ``Date``, ``Type``, ``LokaliseKey``.
    The structure is walked defensively (any nesting); unparseable dates are
    skipped. Never raises.
    """
    found: set[date] = set()

    def _walk(node: Any) -> None:
        if isinstance(node, dict):
            key = text(get_ci(node, "LokaliseKey"))
            if key is not None and key.lower() == VACATION_LOKALISE_KEY:
                day = _local_date(parse_dt(get_ci(node, "Date")))
                if day is not None:
                    found.add(day)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    _walk(value)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    _walk(attendance_weeks)
    return sorted(found)


def _bridges_weekend(previous: date, following: date) -> bool:
    """True if ``following`` is the next day or only weekend days lie between."""
    gap = (following - previous).days
    if gap <= 0:
        return False
    return all((previous + timedelta(days=n)).weekday() >= 5 for n in range(1, gap))


def fallback_periods(
    calendar_items: Any, vacation_days: Any, today: date | None = None
) -> list[dict[str, Any]]:
    """Holiday periods derived from already fetched data (no API call).

    Used when ``holidayperiods``/``vacationperiods`` are empty. Sources:
    calendar items of type ``InstitutionHoliday`` (title =
    ``AdditionalInformation``; ``StartDate``/``EndDate`` converted to the HA
    time zone, missing end = start, both missing = ``today``, the day the
    items were fetched for) and consecutive ``vacation_days`` (see
    :func:`vacation_days_from_attendance`) merged into periods titled
    "Urlaub"; weekends between two days do not break a period. Vacation
    periods fully covered by a holiday period are dropped, duplicates removed.
    Each entry: ``kind``, ``title``, ``start``/``end`` (inclusive dates).
    """
    today = today or local_today()
    periods: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()
    for item in calendar_items if isinstance(calendar_items, list) else []:
        if not isinstance(item, dict):
            continue
        item_type = text(get_ci(item, "ItemType"))
        if item_type is None or item_type.lower() != HOLIDAY_ITEM_TYPE:
            continue
        first = _local_date(parse_dt(get_ci(item, "StartDate")))
        last = _local_date(parse_dt(get_ci(item, "EndDate")))
        first = first or last or today
        last = last or first
        if last < first:
            continue
        title = _shorten(text(get_ci(item, "AdditionalInformation")))
        key = ("holiday", title, first, last)
        if key in seen:
            continue
        seen.add(key)
        periods.append({"kind": "holiday", "title": title, "start": first, "end": last})

    days = sorted({d for d in (vacation_days if isinstance(vacation_days, list) else []) if isinstance(d, date)})
    runs: list[list[date]] = []
    for day in days:
        if runs and _bridges_weekend(runs[-1][-1], day):
            runs[-1].append(day)
        else:
            runs.append([day])
    holiday_spans = [(p["start"], p["end"]) for p in periods]
    for run in runs:
        first, last = run[0], run[-1]
        if any(s <= first and last <= e for s, e in holiday_spans):
            continue
        periods.append(
            {"kind": "vacation", "title": FALLBACK_VACATION_TITLE, "start": first, "end": last}
        )
    return periods


def _fallback_items(
    fallback: Any,
) -> list[tuple[datetime | None, datetime | None, dict[str, Any]]]:
    out = []
    for period in fallback if isinstance(fallback, list) else []:
        if not isinstance(period, dict):
            continue
        first, last = period.get("start"), period.get("end")
        if not isinstance(first, date) or not isinstance(last, date):
            continue
        start = datetime.combine(first, time.min, tzinfo=dt_util.DEFAULT_TIME_ZONE)
        end = datetime.combine(last, time.min, tzinfo=dt_util.DEFAULT_TIME_ZONE)
        out.append((start, end, _entry(period.get("title"), start, end, period.get("kind") or "holiday")))
    return out


def summarize_holidays(
    holiday_raw: Any, vacation_raw: Any, today: date | None = None, fallback: Any = None
) -> dict[str, Any] | None:
    """Condense holiday + vacation periods for the sensor.

    Returns ``None`` when neither source is a list (both fetches failed or
    unexpected shape -> sensor state unknown). Otherwise ``count`` (periods
    that have not ended yet, i.e. end - or start if there is no end - on or
    after ``today``), ``next_*`` of the earliest one and ``items`` (the
    next ``MAX_ITEMS`` by start date). ``fallback`` (see
    :func:`fallback_periods`) replaces the periods only when the API
    delivered none.
    """
    api_items = _holiday_items(holiday_raw) + _vacation_items(vacation_raw)
    fallback_items = [] if api_items else _fallback_items(fallback)
    if (
        not isinstance(holiday_raw, list)
        and not isinstance(vacation_raw, list)
        and not fallback_items
    ):
        return None
    today = today or local_today()
    upcoming = []
    for start, end, entry in api_items or fallback_items:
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
