"""One load: its configuration, remembered values and the link to its device."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant

from . import device
from .const import (
    CONF_BY_PRICE,
    CONF_CONTROL,
    CONF_DEADLINE,
    CONF_DURATION,
    CONF_KIND,
    CONF_LIMITS,
    CONF_MAX,
    CONF_MAX_PRICE,
    CONF_MIN,
    CONF_MIN_OFF,
    CONF_MIN_ON,
    CONF_MIN_RUNTIME,
    CONF_NOMINAL,
    CONF_PHASES,
    CONF_POWER,
    CONF_PRIORITY,
    CONF_READY,
    CONF_RUNNING,
    CONF_SHARE,
    CONF_STEP,
)
from .core.model import Decision, Kind, LoadConfig, LoadInput, Mode, Plan
from .core.plan import Slot, make_plan, next_deadline

START_GRACE = 300  # seconds a program may take to show that it runs
PAUSE = 600  # a program may pause this long before it counts as finished
CONFIRM = 30  # seconds between repeated commands


class Load:
    def __init__(
        self,
        hass: HomeAssistant,
        subentry: ConfigSubentry,
        voltage: float,
        stored: Mapping[str, Any],
        house_limits: tuple[str, ...],
        override_seconds: float,
    ) -> None:
        self.hass = hass
        self.id = subentry.subentry_id
        self.name = subentry.title
        self.conf = conf = subentry.data
        self.kind = Kind(conf[CONF_KIND])
        self.phases = int(conf.get(CONF_PHASES, 1))
        self.volts = voltage * self.phases
        self.override_seconds = override_seconds
        self._limits = house_limits + tuple(conf.get(CONF_LIMITS, ()))
        self.setpoint = (
            device.Setpoint(hass, conf, self.volts) if self.kind is Kind.VARIABLE else None
        )

        # Remembered over restarts
        self.mode = Mode(stored.get("mode", Mode.SHADOW))
        self.priority: float = stored.get("priority", conf.get(CONF_PRIORITY, 50))
        self.deadline: time | None = _time(stored.get("deadline") or conf.get(CONF_DEADLINE))
        if not conf.get(CONF_DEADLINE):
            self.deadline = None
        self.armed: bool = stored.get("armed", False)
        self.runtime: float = stored.get("runtime", 0)
        self.period_end: float | None = stored.get("period_end")
        self.job_started: float | None = stored.get("job_started")
        self.job_used: bool = stored.get("job_used", False)
        self.job_deadline: float | None = stored.get("job_deadline")

        # Only for this run
        self.decision: Decision | None = None
        self.released = False
        self.override_until: float | None = None
        self.start_failed = False
        self._expected: bool | None = None
        self._commanded: tuple[bool, float] | None = None
        self._active_at: float | None = None
        self._seen = False

    def store(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "priority": self.priority,
            "deadline": self.deadline.isoformat() if self.deadline else None,
            "armed": self.armed,
            "runtime": round(self.runtime),
            "period_end": self.period_end,
            "job_started": self.job_started,
            "job_used": self.job_used,
            "job_deadline": self.job_deadline,
        }

    # --- Settings from entities ----------------------------------------------------

    def set_mode(self, mode: Mode) -> None:
        self.mode = mode
        self.override_until = None
        self.forget_device()

    def forget_device(self) -> None:
        self._expected = None
        self._commanded = None

    def set_deadline(self, value: time) -> None:
        self.deadline = value
        self.period_end = None
        self.job_deadline = None

    @property
    def needs_arming(self) -> bool:
        """A program without a ready signal is armed by hand."""
        return self.kind is Kind.JOB and not self.conf.get(CONF_READY)

    @property
    def min_runtime(self) -> float:
        return float(self.conf.get(CONF_MIN_RUNTIME, 0)) * 3600

    # --- Observations -----------------------------------------------------------------

    def config(self) -> LoadConfig:
        conf = self.conf
        factor = self.setpoint.factor if self.setpoint else 1.0
        nominal = float(conf[CONF_MAX]) * factor if self.setpoint else float(conf[CONF_NOMINAL])
        max_price = conf.get(CONF_MAX_PRICE)
        return LoadConfig(
            id=self.id,
            kind=self.kind,
            nominal_w=nominal,
            min_w=float(conf.get(CONF_MIN, 0)) * factor,
            max_w=nominal,
            step_w=max(float(conf.get(CONF_STEP, 1)) * factor, 1.0),
            phases=self.phases,
            surplus_share=max(float(conf.get(CONF_SHARE, 100)), 5) / 100,
            max_price=None if max_price is None else float(max_price),
            min_on=float(conf.get(CONF_MIN_ON, 0)) * 60,
            min_off=float(conf.get(CONF_MIN_OFF, 0)) * 60,
            limits=self._limits,
        )

    @property
    def power(self) -> float | None:
        return device.watts(self.hass, self.conf.get(CONF_POWER), self.volts)

    @property
    def available(self) -> bool:
        if self.kind is Kind.RELEASE:
            return True
        if self.setpoint:
            return self.setpoint.available
        return device.exists(self.hass, self.conf[CONF_CONTROL])

    def observe(self, now: datetime, elapsed: float, slots: list[Slot], master: bool) -> LoadInput:
        """Read the device and prepare the input for the engine."""
        ts = now.timestamp()
        measured = self.power
        on = self._is_on(ts, measured)
        available = self.available or (self.kind is Kind.JOB and on)
        self._roll_period(now)
        if on:
            self.runtime += elapsed
        ready = self._update_ready(now, on)
        mode = self.mode if master else Mode.SHADOW
        self._watch_override(ts, on, available, mode)
        return LoadInput(
            config=self.config(),
            mode=mode,
            priority=self.priority,
            on=on,
            age=self._age(ts),
            measured_w=measured,
            setpoint_w=self.setpoint.power if self.setpoint else None,
            available=available,
            override=self.override_until is not None,
            ready=ready,
            plan=self._plan(ts, ready, slots),
        )

    def _is_on(self, now: float, measured: float | None) -> bool:
        if self.kind is Kind.JOB:
            return self._job_runs(now, measured)
        if self.kind is Kind.RELEASE:
            if self.released:
                return True
            return self.mode is Mode.SHADOW and self._takes_power(measured)
        return self._raw_on()

    def _raw_on(self) -> bool:
        if self.setpoint:
            return self.setpoint.on
        return device.is_on(self.hass, self.conf[CONF_CONTROL])

    def _takes_power(self, measured: float | None) -> bool:
        return measured is not None and measured > max(10.0, 0.02 * float(self.conf[CONF_NOMINAL]))

    def _job_runs(self, now: float, measured: float | None) -> bool:
        running = self.conf.get(CONF_RUNNING)
        if running and device.usable(self.hass, running):
            active = device.is_on(self.hass, running)
        else:
            if self._takes_power(measured):
                self._active_at = now
            active = self._active_at is not None and now - self._active_at < PAUSE
            running = running or self.conf.get(CONF_POWER)
        if self.job_started is None:
            return active
        elapsed = now - self.job_started
        if active:
            self._seen = True
            return True
        if not running:
            finished = elapsed >= float(self.conf[CONF_DURATION]) * 60
        elif self._seen:
            finished = True
        elif self.conf.get(CONF_RUNNING) or measured is not None:
            finished = elapsed >= START_GRACE
            self.start_failed = finished
        else:  # sensor gone: rely on the configured duration
            finished = elapsed >= float(self.conf[CONF_DURATION]) * 60
        if finished:
            self.job_started = None
            self._seen = False
        return not finished

    def _update_ready(self, now: datetime, on: bool) -> bool:
        if self.kind is not Kind.JOB:
            return True
        if self.needs_arming:
            wanted = self.armed
        else:
            wanted = device.is_on(self.hass, self.conf[CONF_READY])
            if not wanted and device.usable(self.hass, self.conf[CONF_READY]):
                self.job_used = False
            wanted = wanted and not self.job_used
        ready = wanted and not on
        if not ready:
            self.job_deadline = None
        elif self.deadline and self.job_deadline is None:
            # Not reachable any more today: aim for the next day.
            end = next_deadline(now, self.deadline)
            if end.timestamp() - now.timestamp() < float(self.conf[CONF_DURATION]) * 60:
                end = next_deadline(end + timedelta(seconds=1), self.deadline)
            self.job_deadline = end.timestamp()
        return ready

    def _roll_period(self, now: datetime) -> None:
        if self.period_end is None or now.timestamp() >= self.period_end:
            if self.period_end is not None:
                self.runtime = 0
            self.period_end = next_deadline(now, self.deadline).timestamp()

    def _plan(self, now: float, ready: bool, slots: list[Slot]) -> Plan:
        usable = slots if self.conf.get(CONF_BY_PRICE) else []
        if self.kind is Kind.JOB:
            if not ready:
                return Plan()
            needed = float(self.conf[CONF_DURATION]) * 60
            return make_plan(now, needed, self.job_deadline, usable, contiguous=True)
        return make_plan(now, self.min_runtime - self.runtime, self.period_end, usable)

    def _age(self, now: float) -> float:
        entity_id = self.conf.get(CONF_CONTROL)
        if self.setpoint:
            entity_id = self.setpoint.enable
        state = self.hass.states.get(entity_id) if entity_id else None
        return 1e9 if state is None else max(now - state.last_changed.timestamp(), 0)

    # --- Commands ---------------------------------------------------------------------

    def _watch_override(self, now: float, on: bool, available: bool, mode: Mode) -> None:
        """Somebody switched the device by hand: keep off for a while."""
        if self.override_until is not None and now >= self.override_until:
            self.override_until = None
        if self.kind not in (Kind.SWITCH, Kind.VARIABLE):
            return
        if not available or mode is Mode.SHADOW:
            self.forget_device()
            return
        if self._commanded is not None and self._commanded[0] == on:
            self._expected = on
        if self._expected is not None and self._expected != on and self.override_until is None:
            if self._commanded is not None and self._commanded[0] != self._expected:
                return  # our own command is still on its way
            self.forget_device()
            if self.override_seconds > 0:
                self.override_until = now + self.override_seconds

    async def apply(self, now: float, decision: Decision, on: bool) -> None:
        """Send the decision to the device, if it differs and we are in charge."""
        self.decision = decision
        self.released = decision.active and decision.run
        if not decision.active:
            return
        run = decision.run
        if self.kind is Kind.JOB:
            if run and not on:
                self.job_started = now
                self.job_used = True
                self.armed = False
                self.start_failed = False
                self._seen = False
                await device.start_job(self.hass, self.conf[CONF_CONTROL])
            return
        if self.kind is Kind.RELEASE:
            return
        if run == on and self._commanded is None:
            self._commanded = (run, now)
        recent = (
            self._commanded is not None
            and self._commanded[0] == run
            and now - self._commanded[1] < CONFIRM
        )
        if run != on and recent:
            return
        if run != on:
            self._commanded = (run, now)
        if self.setpoint:
            await self.setpoint.set(run, decision.target_w)
        elif run != on:
            await device.switch(self.hass, self.conf[CONF_CONTROL], run)
        # Many devices report back at once: a change after that was made by hand.
        if self._commanded is not None and self._raw_on() == run:
            self._expected = run


def _time(value: str | None) -> time | None:
    return time.fromisoformat(value) if value else None
