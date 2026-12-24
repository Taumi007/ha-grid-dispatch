"""GridDispatch: share PV surplus between loads by priority and within fuse limits."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.storage import Store
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .entity import hub_device_fields
from .hub import Hub
from .panel import async_register_panel, async_remove_panel
from .websocket import async_register_commands

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TIME,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GridDispatchEntry = ConfigEntry[Hub]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_register_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GridDispatchEntry) -> bool:
    hub = Hub(hass, entry)
    await hub.async_load()
    entry.runtime_data = hub
    # The hub device has to exist before the load devices link to it.
    dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, **hub_device_fields(entry.entry_id)
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    await async_register_panel(hass)
    hub.async_start()
    return True


async def _async_reload(hass: HomeAssistant, entry: GridDispatchEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: GridDispatchEntry) -> bool:
    """Devices stay as they are; nothing is switched on unload."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.async_stop()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: GridDispatchEntry) -> None:
    async_remove_panel(hass)
    await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_remove()
