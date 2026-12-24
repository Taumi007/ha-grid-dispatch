"""Operating mode of a load."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GridDispatchEntry
from .core.model import Mode
from .entity import LoadEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GridDispatchEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    hub = entry.runtime_data
    for sub_id, load in hub.loads.items():
        async_add_entities([ModeSelect(hub, load, "mode")], config_subentry_id=sub_id)


class ModeSelect(LoadEntity, SelectEntity):
    _attr_options = [mode.value for mode in Mode]

    @property
    def current_option(self) -> str:
        return self.load.mode.value

    async def async_select_option(self, option: str) -> None:
        self.load.set_mode(Mode(option))
        self.hub.async_changed()
