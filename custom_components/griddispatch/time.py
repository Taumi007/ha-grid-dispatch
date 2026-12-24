"""Deadline of a load, for those that have one configured."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridDispatchEntry
from .const import CONF_DEADLINE
from .entity import LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    for sub_id, load in hub.loads.items():
        if load.conf.get(CONF_DEADLINE):
            async_add_entities([Deadline(hub, load, "deadline")], config_subentry_id=sub_id)


class Deadline(LoadEntity, TimeEntity):
    _attr_entity_category = EntityCategory.CONFIG

    @property
    def native_value(self) -> time | None:
        return self.load.deadline

    async def async_set_value(self, value: time) -> None:
        self.load.set_deadline(value)
        self.hub.async_changed()
