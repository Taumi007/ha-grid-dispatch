"""Surplus, and the decision for every load with its reason."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfPower, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import GridDispatchEntry
from .core.model import Kind, Reason
from .entity import HubEntity, LimitEntity, LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    async_add_entities(
        [Surplus(hub, "surplus"), Remaining(hub, "remaining"), Managed(hub, "managed")]
    )
    for sub_id, load in hub.loads.items():
        entities: list[LoadEntity] = [Status(hub, load, "status")]
        if load.kind is not Kind.JOB:
            entities.append(Runtime(hub, load, "runtime"))
        if load.kind is Kind.VARIABLE:
            entities.append(Target(hub, load, "target"))
        async_add_entities(entities, config_subentry_id=sub_id)
    for sub_id, sub in hub.limits.items():
        async_add_entities([Headroom(hub, sub, "headroom")], config_subentry_id=sub_id)


class _Power(SensorEntity):
    _attr_device_class = SensorDeviceClass.POWER
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfPower.WATT
    _attr_suggested_display_precision = 0


class Surplus(HubEntity, _Power):
    """What could be shared out, before any controlled load takes its part."""

    @property
    def native_value(self) -> float | None:
        result = self.hub.result
        return None if result is None or result.surplus_w is None else round(result.surplus_w)


class Remaining(HubEntity, _Power):
    @property
    def native_value(self) -> float | None:
        result = self.hub.result
        return None if result is None or result.remaining_w is None else round(result.remaining_w)


class Managed(HubEntity, _Power):
    @property
    def native_value(self) -> float:
        return round(self.hub.managed_w)


class Headroom(LimitEntity, _Power):
    @property
    def native_value(self) -> float | None:
        result = self.hub.result
        free = result.headroom_w.get(self.limit_id) if result else None
        return None if free is None else round(free)


class Status(LoadEntity, SensorEntity):
    """Why the load runs or not."""

    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = [reason.value for reason in Reason]

    @property
    def native_value(self) -> str | None:
        return self.load.decision.reason.value if self.load.decision else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if (decision := self.load.decision) is None:
            return None
        start = decision.next_start
        return {
            "run": decision.run,
            "active": decision.active,
            "next_start": dt_util.utc_from_timestamp(start).isoformat() if start else None,
        }


class Runtime(LoadEntity, SensorEntity):
    """Runtime since the last deadline, or since midnight without one."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_suggested_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1

    @property
    def native_value(self) -> int:
        return int(self.load.runtime // 60)


class Target(LoadEntity, _Power):
    @property
    def native_value(self) -> float | None:
        decision = self.load.decision
        return None if decision is None else round(decision.target_w if decision.run else 0)
