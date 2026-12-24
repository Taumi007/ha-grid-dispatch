"""Priority of a load."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridDispatchEntry
from .entity import LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    for sub_id, load in hub.loads.items():
        async_add_entities([Priority(hub, load, "priority")], config_subentry_id=sub_id)


class Priority(LoadEntity, NumberEntity):
    """1 is served first."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 1
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return self.load.priority

    async def async_set_native_value(self, value: float) -> None:
        self.load.priority = value
        self.hub.async_changed()
