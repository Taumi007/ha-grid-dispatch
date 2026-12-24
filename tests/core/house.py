"""A small simulated house: devices follow the engine, the meter shows the result."""

from __future__ import annotations

from dataclasses import dataclass, field

from custom_components.griddispatch.core.engine import Engine
from custom_components.griddispatch.core.model import (
    BatteryInput,
    Kind,
    LimitInput,
    LoadConfig,
    LoadInput,
    Mode,
    Plan,
    Settings,
    Snapshot,
)


@dataclass
class Device:
    config: LoadConfig
    mode: Mode = Mode.AUTO
    priority: float = 50
    on: bool = False
    setpoint: float = 0
    takes: float | None = None  # real draw when on, default: as configured
    metered: bool = True
    follows: bool = True
    ready: bool = True
    override: bool = False
    available: bool = True
    plan: Plan = field(default_factory=Plan)
    switches: int = 0

    @property
    def power(self) -> float:
        if not self.on:
            return 0
        wanted = self.setpoint if self.config.kind is Kind.VARIABLE else self.config.nominal_w
        return wanted if self.takes is None else min(self.takes, wanted)


@dataclass
class House:
    devices: list[Device]
    pv: float = 0
    base: float = 300
    settings: Settings = field(default_factory=Settings)
    fuses: dict[str, float] = field(default_factory=dict)  # id -> max W
    fuse_phases: int = 3
    other_on_fuse: float = 0
    battery: tuple[float, float, float] | None = None  # soc, priority soc, max charge
    price: float | None = None
    grid_known: bool = True
    fuse_known: bool = True
    now: float = 0

    def __post_init__(self) -> None:
        self.engine = Engine(self.settings)
        self.result = None

    @property
    def net(self) -> float:
        return self.base + sum(d.power for d in self.devices) - self.pv

    def step(self, dt: float = 10):
        battery_w = 0.0
        batteries = []
        if self.battery:
            soc, priority, charge = self.battery
            battery_w = max(-charge, min(charge, -self.net))
            batteries = [BatteryInput(battery_w, soc, priority, charge)]
        grid = self.net + battery_w if self.grid_known else None
        limits = []
        for key, max_w in self.fuses.items():
            used = self.other_on_fuse + sum(
                d.power * min(1, self.fuse_phases / d.config.phases)
                for d in self.devices
                if key in d.config.limits
            )
            limits.append(
                LimitInput(key, max_w, used if self.fuse_known else None, self.fuse_phases)
            )
        loads = [
            LoadInput(
                d.config,
                d.mode,
                d.priority,
                d.on,
                measured_w=d.power if d.metered else None,
                setpoint_w=d.setpoint,
                available=d.available,
                override=d.override,
                ready=d.ready,
                plan=d.plan,
            )
            for d in self.devices
        ]
        self.result = self.engine.step(
            self.now, Snapshot(grid, loads, limits, batteries, self.price)
        )
        for d in self.devices:
            decision = self.result.decisions[d.config.id]
            if decision.active and d.follows:
                if decision.run != d.on:
                    d.switches += 1
                d.on = decision.run
                if d.config.kind is Kind.VARIABLE:
                    d.setpoint = decision.target_w
        self.now += dt
        return self.result

    def run(self, seconds: float):
        for _ in range(int(seconds // 10)):
            self.step()
        return self.result

    def reason(self, key: str) -> str:
        return self.result.decisions[key].reason


def switch(key: str, watts: float, **kw) -> LoadConfig:
    return LoadConfig(key, Kind.SWITCH, watts, **kw)


def variable(key: str, low: float, high: float, step: float = 100, **kw) -> LoadConfig:
    return LoadConfig(key, Kind.VARIABLE, high, min_w=low, max_w=high, step_w=step, **kw)


def job(key: str, watts: float, **kw) -> LoadConfig:
    return LoadConfig(key, Kind.JOB, watts, **kw)
