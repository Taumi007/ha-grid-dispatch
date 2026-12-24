"""The hub reads the house, asks the engine and passes the decisions on."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import device
from .const import (
    CONF_BATTERY_INVERT,
    CONF_BATTERY_POWER,
    CONF_CURRENT,
    CONF_GRID_EXPORT,
    CONF_GRID_IMPORT,
    CONF_GRID_INVERT,
    CONF_GRID_POWER,
    CONF_LIMITS,
    CONF_MARGIN,
    CONF_MAX_CHARGE,
    CONF_MAX_IMPORT,
    CONF_OFF_DELAY,
    CONF_ON_DELAY,
    CONF_OVERRIDE,
    CONF_PHASES,
    CONF_PRICE,
    CONF_PRIORITY_SOC,
    CONF_PV_POWER,
    CONF_SENSOR,
    CONF_SOC,
    CONF_START_MARGIN,
    CONF_TOLERANCE,
    CONF_VOLTAGE,
    DOMAIN,
    GRID_LIMIT,
    HOUSE_DEFAULTS,
    INTERVAL_SECONDS,
    SUBENTRY_BATTERY,
    SUBENTRY_LIMIT,
    SUBENTRY_LOAD,
)
from .core.engine import Engine
from .core.model import BatteryInput, LimitInput, LoadInput, Result, Settings, Snapshot
from .core.plan import Slot
from .core.prices import parse_slots
from .load import Load

_LOGGER = logging.getLogger(__name__)
SAVE_DELAY = 60


class Hub:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.conf = {**HOUSE_DEFAULTS, **entry.options}
        self.voltage = float(self.conf[CONF_VOLTAGE])
        self.engine = Engine(
            Settings(
                on_delay=float(self.conf[CONF_ON_DELAY]),
                off_delay=float(self.conf[CONF_OFF_DELAY]),
                start_margin=float(self.conf[CONF_START_MARGIN]),
                import_tolerance=float(self.conf[CONF_TOLERANCE]),
            )
        )
        self.loads: dict[str, Load] = {}
        self.limits: dict[str, ConfigSubentry] = {}
        self.batteries: dict[str, ConfigSubentry] = {}
        self.master = True
        self.result: Result | None = None
        self.grid_w: float | None = None
        self.log: deque[dict[str, Any]] = deque(maxlen=60)
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: set[Callable[[], None]] = set()
        self._lock = asyncio.Lock()
        self._last: float | None = None
        self._stopped = False

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.master = stored.get("master", True)
        remembered = stored.get("loads", {})
        house = (GRID_LIMIT,) if self.conf.get(CONF_MAX_IMPORT) else ()
        for sub_id, sub in self.entry.subentries.items():
            if sub.subentry_type == SUBENTRY_LOAD:
                self.loads[sub_id] = Load(
                    self.hass,
                    sub,
                    self.voltage,
                    remembered.get(sub_id, {}),
                    house,
                    float(self.conf[CONF_OVERRIDE]) * 60,
                )
            elif sub.subentry_type == SUBENTRY_LIMIT:
                self.limits[sub_id] = sub
            elif sub.subentry_type == SUBENTRY_BATTERY:
                self.batteries[sub_id] = sub

    @callback
    def async_start(self) -> None:
        """Wait for Home Assistant to be up: before that most states are missing."""

        @callback
        def started(_hass: HomeAssistant) -> None:
            if self._stopped:
                return
            self.entry.async_on_unload(
                async_track_time_interval(
                    self.hass, self._tick, timedelta(seconds=INTERVAL_SECONDS)
                )
            )
            self.async_request_update()

        self.entry.async_on_unload(async_at_started(self.hass, started))

    async def async_stop(self) -> None:
        self._stopped = True
        async with self._lock:
            await self._store.async_save(self._data())

    # --- Listeners and storage ----------------------------------------------------------

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _data(self) -> dict[str, Any]:
        return {
            "master": self.master,
            "loads": {key: load.store() for key, load in self.loads.items()},
        }

    @callback
    def async_changed(self) -> None:
        """A setting changed: remember it and decide again right away."""
        self._store.async_delay_save(self._data, 1)
        self.async_request_update()

    @callback
    def set_master(self, on: bool) -> None:
        self.master = on
        self.async_changed()

    # --- Cycle ----------------------------------------------------------------------------

    @callback
    def async_request_update(self) -> None:
        self.entry.async_create_task(self.hass, self.async_update(), "griddispatch update")

    async def _tick(self, _now: datetime) -> None:
        if not self._lock.locked():
            await self.async_update()

    async def async_update(self) -> None:
        async with self._lock:
            if self._stopped:
                return
            now = dt_util.now()
            ts = now.timestamp()
            elapsed = min(max(ts - self._last, 0), 60) if self._last is not None else 0
            self._last = ts
            price, slots = self._prices(now)
            inputs = [
                load.observe(now, elapsed, slots, self.master) for load in self.loads.values()
            ]
            self.grid_w = self._grid()
            snapshot = Snapshot(
                self.grid_w, inputs, self._limit_inputs(inputs), self._battery_inputs(), price
            )
            observed = {item.config.id: item.on for item in inputs}
            self.result = self.engine.step(ts, snapshot)
            commands = []
            for key, load in self.loads.items():
                decision = self.result.decisions[key]
                self._write_log(ts, load, decision)
                commands.append(load.apply(ts, decision, observed[key]))
            for outcome in await asyncio.gather(*commands, return_exceptions=True):
                if isinstance(outcome, Exception):
                    _LOGGER.error("Command failed", exc_info=outcome)
            self._store.async_delay_save(self._data, SAVE_DELAY)
        for listener in list(self._listeners):
            listener()

    def _write_log(self, now: float, load: Load, decision) -> None:
        before = load.decision
        event = None
        if load.start_failed:
            load.start_failed = False
            event = "start_failed"
            _LOGGER.warning("%s did not start", load.name)
        elif before is not None and before.run != decision.run:
            event = "on" if decision.run else "off"
        elif before is not None and before.reason != decision.reason == "manual":
            event = "manual"
        if event:
            self.log.appendleft(
                {
                    "ts": now,
                    "load": load.id,
                    "event": event,
                    "reason": decision.reason,
                    "active": decision.active,
                }
            )

    # --- Reading the house --------------------------------------------------------------------

    def _grid(self) -> float | None:
        """Grid power, positive while importing."""
        conf, volts = self.conf, self.voltage
        if conf.get(CONF_GRID_POWER):
            value = device.watts(self.hass, conf[CONF_GRID_POWER], volts)
            if value is None:
                return None
            return -value if conf[CONF_GRID_INVERT] else value
        bought = device.watts(self.hass, conf.get(CONF_GRID_IMPORT), volts)
        sold = device.watts(self.hass, conf.get(CONF_GRID_EXPORT), volts)
        return None if bought is None or sold is None else bought - abs(sold)

    @property
    def pv_w(self) -> float | None:
        return device.watts(self.hass, self.conf.get(CONF_PV_POWER), self.voltage)

    def _prices(self, now: datetime) -> tuple[float | None, list[Slot]]:
        entity_id = self.conf.get(CONF_PRICE)
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None:
            return None, []
        return device.number(self.hass, entity_id), parse_slots(state.attributes, now)

    def _battery_inputs(self) -> list[BatteryInput]:
        result = []
        for sub in self.batteries.values():
            conf = sub.data
            power = device.watts(self.hass, conf[CONF_BATTERY_POWER], self.voltage)
            if power is not None and conf.get(CONF_BATTERY_INVERT):
                power = -power
            result.append(
                BatteryInput(
                    power,
                    device.number(self.hass, conf[CONF_SOC]),
                    float(conf.get(CONF_PRIORITY_SOC, 0)),
                    float(conf.get(CONF_MAX_CHARGE, 0)),
                )
            )
        return result

    def limit_max(self, sub: ConfigSubentry) -> float:
        conf = sub.data
        phases = int(conf.get(CONF_PHASES, 1))
        usable = 1 - float(conf.get(CONF_MARGIN, 0)) / 100
        return float(conf[CONF_CURRENT]) * self.voltage * phases * usable

    def _limit_inputs(self, loads: list[LoadInput]) -> list[LimitInput]:
        result = []
        for sub_id, sub in self.limits.items():
            phases = int(sub.data.get(CONF_PHASES, 1))
            if sensor := sub.data.get(CONF_SENSOR):
                measured = device.watts(self.hass, sensor, self.voltage * phases)
                measured = None if measured is None else abs(measured)
            else:  # no meter: only the loads assigned to it are known
                measured = sum(
                    _known_power(load) * min(1, phases / load.config.phases)
                    for load in loads
                    if sub_id in load.config.limits
                )
            result.append(LimitInput(sub_id, self.limit_max(sub), measured, phases))
        if cap := self.conf.get(CONF_MAX_IMPORT):
            result.append(LimitInput(GRID_LIMIT, float(cap), self.grid_w, 3))
        return result

    # --- For the panel ----------------------------------------------------------------------------

    @property
    def managed_w(self) -> float:
        """Power of the loads that are controlled and running."""
        total = 0.0
        for load in self.loads.values():
            if load.decision and load.decision.active and load.decision.run:
                measured = load.power
                total += load.decision.target_w if measured is None else measured
        return total

    def limit_ids(self, load: Load) -> list[str]:
        return [key for key in load.conf.get(CONF_LIMITS, ()) if key in self.limits]


def _known_power(load: LoadInput) -> float:
    if not load.on:
        return 0.0
    if load.measured_w is not None:
        return max(load.measured_w, 0.0)
    return load.setpoint_w if load.setpoint_w is not None else load.config.nominal_w
