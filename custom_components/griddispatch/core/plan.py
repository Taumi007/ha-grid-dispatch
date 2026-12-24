"""Decide when a load has to run to reach its runtime before a deadline."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from .model import Plan, Reason

RESERVE = 60.0  # seconds of slack before the latest start


@dataclass(frozen=True)
class Slot:
    start: float
    end: float
    price: float


def next_deadline(now: datetime, deadline: time | None) -> datetime:
    """Next occurrence of a local time of day; midnight without one."""
    candidate = datetime.combine(now.date(), deadline or time(0), now.tzinfo)
    if candidate <= now:
        candidate = datetime.combine(
            now.date() + timedelta(days=1), deadline or time(0), now.tzinfo
        )
    return candidate


def make_plan(
    now: float,
    needed: float,
    deadline: float | None,
    slots: Sequence[Slot] = (),
    *,
    contiguous: bool = False,
) -> Plan:
    """``slots`` empty: wait for surplus until the latest possible start."""
    if needed <= 0 or deadline is None:
        return Plan()
    latest = deadline - needed - RESERVE
    if now >= latest:
        return Plan(True, Reason.CATCH_UP, next_start=now)
    usable = _clip(slots, now, deadline)
    if usable:
        start = (
            _cheapest_block(usable, now, needed, latest)
            if contiguous
            else _cheapest_slots(usable, now, needed)
        )
        if start is not None:
            if start <= now:
                return Plan(True, Reason.PLANNED_SLOT, next_start=now)
            return Plan(waiting=True, next_start=min(start, latest))
    return Plan(next_start=latest)


def _clip(slots: Sequence[Slot], now: float, deadline: float) -> list[Slot]:
    return [
        Slot(max(slot.start, now), min(slot.end, deadline), slot.price)
        for slot in sorted(slots, key=lambda s: s.start)
        if slot.end > now and slot.start < deadline
    ]


def _cheapest_slots(slots: list[Slot], now: float, needed: float) -> float | None:
    """Start of the first of the cheapest slots that together cover ``needed``."""
    chosen: list[Slot] = []
    covered = 0.0
    for slot in sorted(slots, key=lambda s: (s.price, s.start)):
        chosen.append(slot)
        covered += slot.end - slot.start
        if covered >= needed:
            return min(s.start for s in chosen)
    return None  # prices do not reach far enough yet


def _cheapest_block(slots: list[Slot], now: float, needed: float, latest: float) -> float | None:
    """Start of the cheapest uninterrupted run."""
    candidates = {now}
    for slot in slots:
        candidates.update((slot.start, slot.end - needed))
    best: tuple[float, float] | None = None
    for start in sorted(candidates):
        if not now <= start <= latest:
            continue
        cost, covered = 0.0, 0.0
        for slot in slots:
            overlap = min(slot.end, start + needed) - max(slot.start, start)
            if overlap > 0:
                cost += overlap * slot.price
                covered += overlap
        if covered < needed - 1:
            continue
        if best is None or cost < best[0] - 1e-9:
            best = (cost, start)
    return None if best is None else best[1]
