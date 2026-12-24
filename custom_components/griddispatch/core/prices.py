"""Read price forecasts from the attributes of common price sensors."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from .plan import Slot

LIST_KEYS = (
    "raw_today",
    "raw_tomorrow",
    "data",
    "prices",
    "prices_today",
    "prices_tomorrow",
    "forecast",
    "today",
    "tomorrow",
)
START_KEYS = ("start", "start_time", "startsAt", "from", "time", "hour", "datetime")
END_KEYS = ("end", "end_time", "endsAt", "till", "to")
PRICE_KEYS = ("value", "price", "price_per_kwh", "price_ct_per_kwh", "total")


def parse_slots(attributes: Mapping[str, Any], now: datetime) -> list[Slot]:
    """All price slots found; empty when the format is unknown."""
    points: dict[float, tuple[float | None, float]] = {}
    for key in LIST_KEYS:
        rows = attributes.get(key)
        if not isinstance(rows, (list, tuple)) or not rows:
            continue
        if all(_number(row) is not None for row in rows):
            if key in ("today", "tomorrow"):
                points.update(_plain_day(rows, now, 1 if key == "tomorrow" else 0))
            continue
        for row in rows:
            if isinstance(row, Mapping) and (parsed := _row(row, now)):
                points[parsed[0]] = (parsed[1], parsed[2])
    starts = sorted(points)
    slots = []
    for index, start in enumerate(starts):
        end, price = points[start]
        if end is None:
            following = starts[index + 1] if index + 1 < len(starts) else None
            step = starts[index] - starts[index - 1] if index else 3600.0
            end = following if following is not None else start + min(step, 3600.0)
            end = min(end, start + 3600.0)
        if end > start:
            slots.append(Slot(start, end, price))
    return slots


def _plain_day(rows, now: datetime, offset: int) -> dict[float, tuple[float, float]]:
    """Bare numbers for one local day, also with 23 or 25 hours."""
    day = now.date() + timedelta(days=offset)
    begin = datetime(day.year, day.month, day.day, tzinfo=now.tzinfo).timestamp()
    following = day + timedelta(days=1)
    end = datetime(following.year, following.month, following.day, tzinfo=now.tzinfo).timestamp()
    step = (end - begin) / len(rows)
    return {
        begin + i * step: (begin + (i + 1) * step, float(value)) for i, value in enumerate(rows)
    }


def _row(row: Mapping[str, Any], now: datetime) -> tuple[float, float | None, float] | None:
    start = _first(row, START_KEYS, lambda v: _timestamp(v, now))
    price = _first(row, PRICE_KEYS, _number)
    if start is None or price is None:
        return None
    return start, _first(row, END_KEYS, lambda v: _timestamp(v, now)), price


def _first(row: Mapping[str, Any], keys, convert):
    for key in keys:
        if key in row and (value := convert(row[key])) is not None:
            return value
    return None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def _timestamp(value: Any, now: datetime) -> float | None:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=now.tzinfo)
    return value.timestamp()
