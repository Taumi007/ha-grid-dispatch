"""Main switch, and arming of programs that have no ready signal."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridDispatchEntry
from .entity import HubEntity, LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    async_add_entities([Master(hub, "automatic")])
    for sub_id, load in hub.loads.items():
        if load.needs_arming:
            async_add_entities([Armed(hub, load, "armed")], config_subentry_id=sub_id)


class Master(HubEntity, SwitchEntity):
    """Off: every load behaves as in shadow mode."""

    @property
    def is_on(self) -> bool:
        return self.hub.master

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.hub.set_master(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.hub.set_master(False)


class Armed(LoadEntity, SwitchEntity):
    @property
    def is_on(self) -> bool:
        return self.load.armed

    async def async_turn_on(self, **kwargs: Any) -> None:
        self.load.armed = True
        self.hub.async_changed()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self.load.armed = False
        self.hub.async_changed()
