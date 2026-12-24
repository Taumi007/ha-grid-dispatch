"""Live data for the panel. Changes go through the normal entity services."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er

from .const import CONF_MAX_IMPORT, DOMAIN, GRID_LIMIT
from .hub import Hub


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_subscribe)


def _hub(hass: HomeAssistant) -> Hub | None:
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED:
            return entry.runtime_data
    return None


@websocket_api.websocket_command({vol.Required("type"): "griddispatch/subscribe"})
@callback
def ws_subscribe(hass: HomeAssistant, connection, msg: dict[str, Any]) -> None:
    """Send the whole picture now and after every cycle."""
    hub = _hub(hass)
    if hub is None:
        connection.send_error(msg["id"], "not_loaded", "GridDispatch is not loaded")
        return

    @callback
    def push() -> None:
        connection.send_message(websocket_api.event_message(msg["id"], describe(hub)))

    connection.subscriptions[msg["id"]] = hub.async_add_listener(push)
    connection.send_result(msg["id"])
    push()


def describe(hub: Hub) -> dict[str, Any]:
    registry = er.async_get(hub.hass)
    entry_id = hub.entry.entry_id

    def entity(platform: str, owner: str, key: str) -> str | None:
        return registry.async_get_entity_id(platform, DOMAIN, f"{owner}_{key}")

    result = hub.result
    loads = []
    for load in hub.loads.values():
        decision = load.decision
        measured = load.power
        loads.append(
            {
                "id": load.id,
                "name": load.name,
                "kind": load.kind,
                "mode": load.mode,
                "priority": load.priority,
                "power": None if measured is None else round(measured),
                "nominal": round(load.config().nominal_w),
                "run": decision.run if decision else None,
                "active": decision.active if decision else False,
                "reason": decision.reason if decision else None,
                "target": round(decision.target_w) if decision else None,
                "next_start": decision.next_start if decision else None,
                "runtime": round(load.runtime),
                "min_runtime": load.min_runtime,
                "deadline": load.deadline.isoformat("minutes") if load.deadline else None,
                "override_until": load.override_until,
                "armed": load.armed if load.needs_arming else None,
                "limits": hub.limit_ids(load),
                "entities": {
                    "mode": entity("select", load.id, "mode"),
                    "priority": entity("number", load.id, "priority"),
                    "status": entity("sensor", load.id, "status"),
                    "armed": entity("switch", load.id, "armed"),
                    "deadline": entity("time", load.id, "deadline"),
                },
            }
        )
    limits = [
        {"id": key, "name": sub.title, "max": round(hub.limit_max(sub))}
        for key, sub in hub.limits.items()
    ]
    if cap := hub.conf.get(CONF_MAX_IMPORT):
        limits.append({"id": GRID_LIMIT, "name": None, "max": cap})
    for limit in limits:
        free = result.headroom_w.get(limit["id"]) if result else None
        limit["used"] = None if free is None else round(limit["max"] - free)
    return {
        "master": hub.master,
        "master_entity": entity("switch", entry_id, "automatic"),
        "grid": _round(hub.grid_w),
        "pv": _round(hub.pv_w),
        "surplus": _round(result.surplus_w) if result else None,
        "remaining": _round(result.remaining_w) if result else None,
        "managed": round(hub.managed_w),
        "loads": sorted(loads, key=lambda load: (load["priority"], load["name"])),
        "limits": limits,
        "log": list(hub.log),
    }


def _round(value: float | None) -> int | None:
    return None if value is None else round(value)
