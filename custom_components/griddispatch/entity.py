"""Base entities."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN, NAME
from .hub import Hub
from .load import Load


def hub_device_fields(entry_id: str) -> dict:
    return {
        "identifiers": {(DOMAIN, entry_id)},
        "name": NAME,
        "manufacturer": NAME,
        "model": "Hub",
        "entry_type": DeviceEntryType.SERVICE,
    }


class HubEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, hub: Hub, key: str, owner: str | None = None) -> None:
        self.hub = hub
        self._attr_translation_key = key
        self._attr_unique_id = f"{owner or hub.entry.entry_id}_{key}"
        if owner is None:
            self._attr_device_info = DeviceInfo(**hub_device_fields(hub.entry.entry_id))

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self.hub.async_add_listener(self.async_write_ha_state))


class LoadEntity(HubEntity):
    def __init__(self, hub: Hub, load: Load, key: str) -> None:
        super().__init__(hub, key, load.id)
        self.load = load
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, load.id)},
            name=load.name,
            manufacturer=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )


class LimitEntity(HubEntity):
    def __init__(self, hub: Hub, sub: ConfigSubentry, key: str) -> None:
        super().__init__(hub, key, sub.subentry_id)
        self.limit_id = sub.subentry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, sub.subentry_id)},
            name=sub.title,
            manufacturer=NAME,
            entry_type=DeviceEntryType.SERVICE,
        )
