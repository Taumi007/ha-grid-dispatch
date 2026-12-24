"""Distribute the surplus over the loads by priority.

The engine keeps only timers between calls. Device states come in with every
snapshot, so it recovers from restarts and from devices that ignore a command.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

from .battery import battery_share
from .model import (
    Decision,
    Kind,
    LimitInput,
    LoadConfig,
    LoadInput,
    Mode,
    Reason,
    Result,
    Settings,
    Snapshot,
)


@dataclass
class _Track:
    on: bool
    since: float
    want_since: float | None = None
    short_since: float | None = None
    over_since: float | None = None
    adjusted: float = -math.inf
    target_w: float = 0
    pending_until: float = -math.inf  # waiting for the device to follow a command
    shadow: bool = False
    shadow_done: bool = False
    reason: Reason = Reason.SURPLUS


@dataclass
class _Budget:
    """What is still free while going through the loads."""

    pool: float | None
    real: dict[str, float | None]  # from measured draw: decides about shedding
    planned: dict[str, float | None]  # from nominal draw: decides about starting
    preempted: bool = False


class Engine:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._tracks: dict[str, _Track] = {}
        self._samples: deque[tuple[float, float]] = deque()
        self._hold_until = -math.inf
        self._no_data_since: float | None = None
        self._fit: dict[str, bool] = {}

    # --- Public ---------------------------------------------------------------

    def step(self, now: float, snap: Snapshot) -> Result:
        tracks = self._update_tracks(now, snap)
        managed = [ld for ld in snap.loads if _is_managed(ld)]
        shadow = [ld for ld in snap.loads if ld.mode is Mode.SHADOW]
        order = sorted(managed, key=_order)

        surplus = self._surplus(now, snap, managed, tracks)
        limits = {limit.id: limit for limit in snap.limits}
        real = {
            limit.id: _headroom(
                limit, managed, lambda ld: self._draw(ld, tracks[ld.config.id], now)
            )
            for limit in snap.limits
        }
        self._fit = self._who_fits(order, tracks, now, dict(real), limits)
        budget = _Budget(surplus, dict(real), dict(real))
        decisions: dict[str, Decision] = {}

        # Loads that cannot be shed now take their share first.
        locked = [ld for ld in order if self._is_locked(ld, tracks[ld.config.id], now)]
        for load in locked:
            track = tracks[load.config.id]
            decisions[load.config.id] = self._keep_locked(load, track, now, budget, limits)
        for load in order:
            if load.config.id not in decisions:
                track = tracks[load.config.id]
                decisions[load.config.id] = self._decide(load, track, now, budget, limits, snap)
        remaining = budget.pool
        budget.preempted = False

        # Shadow loads see what the active ones leave over and never influence them.
        for load in sorted(shadow, key=_order):
            track = tracks[load.config.id]
            own = self._draw(load, track, now) if load.on else 0.0
            if budget.pool is not None:
                budget.pool += own
            for limit_id in load.config.limits:
                for room in (budget.real, budget.planned):
                    if room.get(limit_id) is not None:
                        room[limit_id] += _part(load.config, limits[limit_id], own)
            decisions[load.config.id] = self._decide_shadow(load, track, now, budget, limits, snap)

        for load in snap.loads:
            if load.config.id in decisions:
                continue
            reason = Reason.UNAVAILABLE if not load.available else Reason.MANUAL
            decisions[load.config.id] = Decision(load.on, reason)

        for load in snap.loads:
            decision, track = decisions[load.config.id], tracks[load.config.id]
            if decision.active and decision.run != track.on:
                track.on = decision.run
                track.since = now
                track.pending_until = now + self.settings.command_grace
                self._hold_until = now + self.settings.settle
        return Result(
            decisions,
            surplus,
            remaining,
            {
                limit.id: None if limit.measured_w is None else limit.max_w - limit.measured_w
                for limit in snap.limits
            },
            {
                limit.id: limit.measured_w is not None and limit.measured_w > limit.max_w
                for limit in snap.limits
            },
        )

    # --- Observations -----------------------------------------------------------

    def _update_tracks(self, now: float, snap: Snapshot) -> dict[str, _Track]:
        for load in snap.loads:
            key = load.config.id
            shadow = load.mode is Mode.SHADOW
            track = self._tracks.get(key)
            if track is None or track.shadow != shadow:
                self._tracks[key] = _Track(load.on, now - load.age, shadow=shadow)
                self._tracks[key].target_w = load.setpoint_w or 0
                continue
            if not shadow and track.on != load.on:
                if now < track.pending_until and _is_managed(load):
                    load.on = track.on  # commanded, not confirmed yet
                    continue
                track.on = load.on
                track.since = now
                track.want_since = track.short_since = track.over_since = None
        known = {load.config.id for load in snap.loads}
        self._tracks = {key: track for key, track in self._tracks.items() if key in known}
        return self._tracks

    def _draw(self, load: LoadInput, track: _Track, now: float) -> float:
        """What a load takes right now."""
        cfg = load.config
        if not load.on:
            return 0.0
        if load.measured_w is not None:
            return max(load.measured_w, 0.0)
        if cfg.kind is Kind.VARIABLE:
            return load.setpoint_w or 0.0
        return cfg.nominal_w

    def _surplus(
        self, now: float, snap: Snapshot, managed: list[LoadInput], tracks: dict[str, _Track]
    ) -> float | None:
        """Mean surplus as if no managed load was running."""
        battery = battery_share(snap.batteries)
        if snap.grid_w is None or battery is None:
            if self._no_data_since is None:
                self._no_data_since = now
            self._samples.clear()
            return None
        self._no_data_since = None
        # Meter and load sensors do not update together: skip the moments after a switch.
        if now >= self._hold_until or not self._samples:
            draw = sum(self._draw(ld, tracks[ld.config.id], now) for ld in managed)
            self._samples.append((now, draw - snap.grid_w + battery))
        while len(self._samples) > 1 and self._samples[0][0] < now - self.settings.window:
            self._samples.popleft()
        return sum(value for _, value in self._samples) / len(self._samples)

    # --- Decisions ----------------------------------------------------------------

    def _is_locked(self, load: LoadInput, track: _Track, now: float) -> bool:
        if not load.on:
            return False
        if load.config.kind is Kind.JOB:
            return True
        return load.mode is not Mode.OFF and now - track.since < load.config.min_on

    def _keep_locked(
        self,
        load: LoadInput,
        track: _Track,
        now: float,
        budget: _Budget,
        limits: dict[str, LimitInput],
    ) -> Decision:
        cfg = load.config
        draw = self._draw(load, track, now)
        if cfg.kind is Kind.JOB:
            _take(cfg, draw, budget, limits)
            return Decision(True, Reason.JOB_RUNNING, cfg.nominal_w, True)
        if self._overloaded(load, track, now, budget, limits, draw):
            return Decision(False, Reason.LIMIT, 0, True)
        target = cfg.nominal_w
        if cfg.kind is Kind.VARIABLE:
            wanted = max(cfg.min_w, self._follow(cfg, budget.pool))
            target = self._adjust(load, track, now, wanted, budget, limits)
            draw = _expected(draw, track, target, now, self.settings.settle)
        _take(cfg, draw, budget, limits)
        return Decision(True, Reason.MIN_ON, target, True)

    def _decide(
        self,
        load: LoadInput,
        track: _Track,
        now: float,
        budget: _Budget,
        limits: dict[str, LimitInput],
        snap: Snapshot,
        *,
        active: bool = True,
    ) -> Decision:
        cfg, cfg_set = load.config, self.settings
        on = track.on
        next_start = load.plan.next_start

        def off(reason: Reason) -> Decision:
            track.short_since = None
            return Decision(False, reason, 0, active, next_start)

        if load.mode is Mode.OFF:
            return off(Reason.FORCED_OFF)
        if cfg.kind is Kind.JOB and not on and not load.ready:
            track.want_since = None
            return off(Reason.NOT_READY)

        draw = self._draw(load, track, now) if load.on else cfg.start_w
        grid_reason = _grid_reason(load, snap.price)
        share = cfg.surplus_share

        if on:
            if self._overloaded(load, track, now, budget, limits, draw):
                return off(Reason.LIMIT)
            reason = grid_reason
            if reason is None:
                floor = cfg.min_w if cfg.kind is Kind.VARIABLE else draw
                if cfg.kind is Kind.VARIABLE and load.measured_w is not None:
                    floor = min(floor, draw)
                if budget.pool is None:
                    lost = self._no_data_since
                    if lost is not None and now - lost >= cfg_set.data_timeout:
                        return off(Reason.NO_DATA)
                    reason = Reason.NO_DATA
                elif budget.pool >= share * floor - cfg_set.import_tolerance:
                    track.short_since = None
                    reason = Reason.SURPLUS
                else:
                    if track.short_since is None:
                        track.short_since = now
                    waited = now - track.short_since >= cfg_set.off_delay
                    if waited or budget.preempted:
                        return off(_idle_reason(load))
                    reason = Reason.STOPPING
            else:
                track.short_since = None
        else:
            if grid_reason is None:
                if budget.pool is None:
                    track.want_since = None
                    return off(Reason.NO_DATA)
                if budget.pool < share * cfg.start_w + cfg_set.start_margin:
                    track.want_since = None
                    return off(_idle_reason(load))
            if load.mode is not Mode.ON and now - track.since < cfg.min_off:
                return off(Reason.MIN_OFF)
            if not _fits(cfg, cfg.start_w, budget.planned, limits):
                track.want_since = None
                return off(Reason.LIMIT)
            if grid_reason is None:
                if track.want_since is None:
                    track.want_since = now
                if now - track.want_since < cfg_set.on_delay:
                    # Keep the power reserved so that a lower priority does not grab it.
                    if budget.pool is not None:
                        budget.pool -= cfg.start_w
                    return off(Reason.CONFIRMING)
            reason = grid_reason or Reason.SURPLUS
            track.want_since = None
            track.short_since = None
            budget.preempted = True

        target = cfg.nominal_w
        if cfg.kind is Kind.VARIABLE:
            if grid_reason is not None:
                wanted = cfg.max_w
            else:
                wanted = max(cfg.min_w, self._follow(cfg, budget.pool))
                if budget.pool is None:
                    wanted = max(track.target_w, cfg.min_w)
            target = self._adjust(load, track, now, wanted, budget, limits)
            draw = _expected(draw, track, target, now, cfg_set.settle) if on else target
        _take(cfg, draw, budget, limits)
        return Decision(True, reason, target, active, next_start)

    def _decide_shadow(
        self,
        load: LoadInput,
        track: _Track,
        now: float,
        budget: _Budget,
        limits: dict[str, LimitInput],
        snap: Snapshot,
    ) -> Decision:
        """Same rules, but the device state is only imagined."""
        cfg = load.config
        if cfg.kind is Kind.JOB:
            if load.on:
                _take(cfg, self._draw(load, track, now), budget, limits)
                return Decision(True, Reason.JOB_RUNNING, cfg.nominal_w)
            if not load.ready:
                track.shadow_done = False
            track.on = False
            if track.shadow_done:
                # It would have been started; the ready signal is still there.
                return Decision(True, track.reason, cfg.nominal_w, False, load.plan.next_start)
        elif track.on and now - track.since < cfg.min_on:
            _take(cfg, cfg.start_w, budget, limits)
            return Decision(True, Reason.MIN_ON, cfg.start_w)
        imagined = LoadInput(
            config=cfg,
            mode=Mode.AUTO,
            priority=load.priority,
            on=track.on,
            measured_w=load.measured_w if load.on else None,
            setpoint_w=track.target_w,
            ready=load.ready,
            plan=load.plan,
        )
        decision = self._decide(imagined, track, now, budget, limits, snap, active=False)
        if decision.run != track.on:
            track.on = decision.run
            track.since = now
        if cfg.kind is Kind.JOB and decision.run:
            track.shadow_done = True
            track.reason = decision.reason
        return decision

    def _who_fits(
        self,
        order: list[LoadInput],
        tracks: dict[str, _Track],
        now: float,
        headroom: dict[str, float | None],
        limits: dict[str, LimitInput],
    ) -> dict[str, bool]:
        """Which running loads fit into the limits: strictly by priority, jobs first."""
        result = {}
        running = [ld for ld in order if ld.on]
        for load in sorted(running, key=lambda ld: ld.config.kind is not Kind.JOB):
            cfg = load.config
            draw = self._draw(load, tracks[cfg.id], now)
            needed = min(draw, cfg.min_w) if cfg.kind is Kind.VARIABLE else draw
            fits = needed <= 0 or _fits(cfg, needed, headroom, limits, unknown_ok=True)
            result[cfg.id] = fits
            if not fits:
                continue
            for limit_id in cfg.limits:
                free = headroom.get(limit_id)
                if free is None:
                    continue
                part = _part(cfg, limits[limit_id], draw)
                # A setpoint that is too high shrinks instead of pushing others out.
                headroom[limit_id] = free - (min(part, free) if cfg.kind is Kind.VARIABLE else part)
        return result

    # --- Helpers --------------------------------------------------------------------

    @staticmethod
    def _follow(cfg: LoadConfig, pool: float | None) -> float:
        return 0.0 if pool is None else pool / cfg.surplus_share

    def _overloaded(
        self,
        load: LoadInput,
        track: _Track,
        now: float,
        budget: _Budget,
        limits: dict[str, LimitInput],
        draw: float,
    ) -> bool:
        """True once a load that is running has to go because of a limit."""
        cfg = load.config
        needed = min(draw, cfg.min_w) if cfg.kind is Kind.VARIABLE else draw
        fits = self._fit.get(cfg.id)
        if fits is None:  # shadow load
            fits = needed <= 0 or _fits(cfg, needed, budget.real, limits, unknown_ok=True)
        if fits:
            track.over_since = None
            return False
        if track.over_since is None:
            track.over_since = now
        return now - track.over_since >= self.settings.overload_delay

    def _adjust(
        self,
        load: LoadInput,
        track: _Track,
        now: float,
        wanted: float,
        budget: _Budget,
        limits: dict[str, LimitInput],
    ) -> float:
        """New setpoint: inside device range and limits, changed in calm steps."""
        cfg = load.config
        room = min(
            (
                free / _part(cfg, limits[limit_id], 1.0)
                for limit_id in cfg.limits
                if (free := budget.planned.get(limit_id)) is not None
            ),
            default=math.inf,
        )
        steps = math.floor(min(wanted, room, cfg.max_w) / cfg.step_w + 1e-6)
        target = max(cfg.min_w, steps * cfg.step_w)
        if track.on and track.target_w >= cfg.min_w:
            too_much = track.target_w > room
            calm = now - track.adjusted < self.settings.adjust_interval
            small = abs(target - track.target_w) < cfg.step_w - 1e-6
            if (calm or small) and not too_much:
                return track.target_w
        if target != track.target_w:
            track.adjusted = now
        track.target_w = target
        return target


def _is_managed(load: LoadInput) -> bool:
    return load.mode is not Mode.SHADOW and load.available and not load.override


def _order(load: LoadInput) -> tuple:
    return (load.mode is not Mode.ON, load.priority, load.config.id)


def _grid_reason(load: LoadInput, price: float | None) -> Reason | None:
    """Reason to run even without surplus."""
    if load.mode is Mode.ON:
        return Reason.FORCED_ON
    if load.plan.run_now:
        return load.plan.reason or Reason.CATCH_UP
    if load.config.max_price is not None and price is not None and price <= load.config.max_price:
        return Reason.PRICE
    return None


def _idle_reason(load: LoadInput) -> Reason:
    return Reason.WAITING_SLOT if load.plan.waiting else Reason.WAITING_SURPLUS


def _part(cfg: LoadConfig, limit: LimitInput, power: float) -> float:
    """Part of a load's power that goes through a limit."""
    if limit.phases >= cfg.phases:
        return power
    return power * limit.phases / cfg.phases


def _headroom(limit: LimitInput, managed: list[LoadInput], draw) -> float | None:
    """Free power without the managed loads."""
    if limit.measured_w is None:
        return None
    own = sum(
        _part(load.config, limit, draw(load)) for load in managed if limit.id in load.config.limits
    )
    return limit.max_w - (limit.measured_w - own)


def _fits(
    cfg: LoadConfig,
    power: float,
    headroom: dict[str, float | None],
    limits: dict[str, LimitInput],
    *,
    unknown_ok: bool = False,
) -> bool:
    for limit_id in cfg.limits:
        if limit_id not in limits:
            continue
        free = headroom.get(limit_id)
        if free is None:
            if not unknown_ok:
                return False
        elif free < _part(cfg, limits[limit_id], power):
            return False
    return True


def _expected(draw: float, track: _Track, target: float, now: float, settle: float) -> float:
    """Power to book for a setpoint; a device that stays below it only books its draw."""
    if now - max(track.adjusted, track.since) > settle and draw < 0.8 * target:
        return draw
    return target


def _take(cfg: LoadConfig, draw: float, budget: _Budget, limits: dict[str, LimitInput]) -> None:
    if budget.pool is not None:
        budget.pool -= draw
    planned = draw if cfg.kind is Kind.VARIABLE else max(draw, cfg.nominal_w)
    for limit_id in cfg.limits:
        if limit_id not in limits:
            continue
        for room, power in ((budget.real, draw), (budget.planned, planned)):
            if room.get(limit_id) is not None:
                room[limit_id] -= _part(cfg, limits[limit_id], power)
