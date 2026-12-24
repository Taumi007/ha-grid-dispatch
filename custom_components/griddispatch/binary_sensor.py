"""Release signal per load, overload per limit."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridDispatchEntry
from .entity import LimitEntity, LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    for sub_id, load in hub.loads.items():
        async_add_entities([Released(hub, load, "released")], config_subentry_id=sub_id)
    for sub_id, sub in hub.limits.items():
        async_add_entities([Overload(hub, sub, "overload")], config_subentry_id=sub_id)


class Released(LoadEntity, BinarySensorEntity):
    """On while the load may run. Always off in shadow mode."""

    @property
    def is_on(self) -> bool:
        return self.load.released


class Overload(LimitEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def is_on(self) -> bool | None:
        if self.hub.result is None or self.hub.result.headroom_w.get(self.limit_id) is None:
            return None
        return self.hub.result.overloaded[self.limit_id]
