"""How home batteries count towards the surplus."""

from __future__ import annotations

from collections.abc import Iterable

from .model import BatteryInput


def battery_share(batteries: Iterable[BatteryInput]) -> float | None:
    """Watts to add to the surplus; ``None`` when a battery cannot be read.

    Discharging is never surplus. Charging power is available to loads, but
    below its priority state of charge the battery keeps its full charge power.
    """
    total = 0.0
    for battery in batteries:
        if battery.power_w is None or battery.soc is None:
            return None
        total += battery.power_w
        if battery.soc < battery.priority_soc:
            total -= max(battery.max_charge_w, battery.power_w, 0)
    return total
