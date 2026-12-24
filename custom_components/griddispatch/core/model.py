"""Data the engine works on. Power is in watts, durations in seconds."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class Kind(StrEnum):
    SWITCH = "switch"  # on/off device
    VARIABLE = "variable"  # power follows a setpoint
    JOB = "job"  # program that is started once and must not be interrupted
    RELEASE = "release"  # no device control, only a release signal


class Mode(StrEnum):
    SHADOW = "shadow"
    AUTO = "auto"
    ON = "on"
    OFF = "off"


class Reason(StrEnum):
    # running
    FORCED_ON = "forced_on"
    SURPLUS = "surplus"
    PRICE = "price"
    CATCH_UP = "catch_up"
    PLANNED_SLOT = "planned_slot"
    JOB_RUNNING = "job_running"
    MIN_ON = "min_on"
    STOPPING = "stopping"
    # not running
    FORCED_OFF = "forced_off"
    WAITING_SURPLUS = "waiting_surplus"
    CONFIRMING = "confirming"
    WAITING_SLOT = "waiting_slot"
    MIN_OFF = "min_off"
    LIMIT = "limit"
    NOT_READY = "not_ready"
    NO_DATA = "no_data"
    # hands off
    MANUAL = "manual"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Settings:
    """House-wide control behaviour."""

    window: float = 60
    on_delay: float = 60
    off_delay: float = 180
    start_margin: float = 100
    import_tolerance: float = 100
    settle: float = 20
    adjust_interval: float = 30
    overload_delay: float = 15
    data_timeout: float = 300
    command_grace: float = 30


@dataclass(frozen=True)
class LoadConfig:
    id: str
    kind: Kind
    nominal_w: float
    min_w: float = 0
    max_w: float = 0
    step_w: float = 1
    phases: int = 1
    surplus_share: float = 1.0
    max_price: float | None = None
    min_on: float = 0
    min_off: float = 0
    limits: tuple[str, ...] = ()

    @property
    def start_w(self) -> float:
        """Power that must be available before the load may start."""
        return self.min_w if self.kind is Kind.VARIABLE else self.nominal_w


@dataclass(frozen=True)
class Plan:
    """What the runtime planner wants at this moment."""

    run_now: bool = False
    reason: Reason | None = None
    waiting: bool = False
    next_start: float | None = None


@dataclass
class LoadInput:
    """Current observations of one load."""

    config: LoadConfig
    mode: Mode = Mode.SHADOW
    priority: float = 50
    on: bool = False
    age: float = 1e9  # seconds since the device changed state; first cycle only
    measured_w: float | None = None
    setpoint_w: float | None = None
    available: bool = True
    override: bool = False
    ready: bool = True
    plan: Plan = field(default_factory=Plan)


@dataclass(frozen=True)
class LimitInput:
    """A fuse, phase or grid connection. ``phases`` is what ``measured_w`` sums over."""

    id: str
    max_w: float
    measured_w: float | None
    phases: int = 1


@dataclass(frozen=True)
class BatteryInput:
    """``power_w`` is positive while charging."""

    power_w: float | None
    soc: float | None
    priority_soc: float = 0
    max_charge_w: float = 0


@dataclass
class Snapshot:
    grid_w: float | None  # positive = import
    loads: list[LoadInput]
    limits: list[LimitInput] = field(default_factory=list)
    batteries: list[BatteryInput] = field(default_factory=list)
    price: float | None = None


@dataclass
class Decision:
    run: bool
    reason: Reason
    target_w: float = 0
    active: bool = False  # False: shadow, override or unavailable - do not touch
    next_start: float | None = None


@dataclass
class Result:
    decisions: dict[str, Decision]
    surplus_w: float | None  # surplus before any managed load takes its part
    remaining_w: float | None
    headroom_w: dict[str, float | None]  # measured, right now
    overloaded: dict[str, bool]
