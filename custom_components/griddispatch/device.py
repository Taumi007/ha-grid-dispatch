"""Read and command the real devices behind a load."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_UNIT_OF_MEASUREMENT,
    STATE_OFF,
    STATE_ON,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError

from .const import CONF_CONTROL, CONF_ENABLE

_LOGGER = logging.getLogger(__name__)

_WATTS = {"W": 1.0, "kW": 1000.0, "MW": 1e6}
_AMPS = {"A": 1.0, "mA": 0.001}
CALL_TIMEOUT = 5  # seconds to wait before the cycle goes on
_NO_VALUE = (STATE_UNAVAILABLE, STATE_UNKNOWN, "", None)


def usable(hass: HomeAssistant, entity_id: str | None) -> State | None:
    state = hass.states.get(entity_id) if entity_id else None
    return None if state is None or state.state in _NO_VALUE else state


def number(hass: HomeAssistant, entity_id: str | None) -> float | None:
    state = usable(hass, entity_id)
    if state is None:
        return None
    try:
        value = float(state.state)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def unit_factor(unit: str | None, volts: float) -> float:
    """Watts per unit; ``volts`` is voltage times phases, used for currents."""
    if unit in _AMPS:
        return _AMPS[unit] * volts
    return _WATTS.get(unit or "W", 1.0)


def watts(hass: HomeAssistant, entity_id: str | None, volts: float = 230) -> float | None:
    value = number(hass, entity_id)
    if value is None:
        return None
    unit = hass.states.get(entity_id).attributes.get(ATTR_UNIT_OF_MEASUREMENT)
    return value * unit_factor(unit, volts)


def is_on(hass: HomeAssistant, entity_id: str | None) -> bool:
    state = usable(hass, entity_id)
    if state is None:
        return False
    if entity_id.split(".")[0] in ("climate", "water_heater", "vacuum", "media_player"):
        return state.state != STATE_OFF
    return state.state.lower() in (STATE_ON, "true", "ready", "running", "run")


def exists(hass: HomeAssistant, entity_id: str | None) -> bool:
    """Available to be commanded; buttons and scenes may never have had a value."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state == STATE_UNAVAILABLE:
        return False
    if entity_id.split(".")[0] in ("button", "input_button", "scene", "script"):
        return True
    return state.state != STATE_UNKNOWN


async def _call(hass: HomeAssistant, domain: str, service: str, data: dict[str, Any]) -> None:
    """Call a service without letting a slow device hold up all the others."""

    async def run() -> None:
        try:
            await hass.services.async_call(domain, service, data, blocking=True)
        except (HomeAssistantError, vol.Invalid, ValueError, TimeoutError) as err:
            _LOGGER.warning("%s.%s for %s failed: %s", domain, service, data[ATTR_ENTITY_ID], err)

    task = hass.async_create_task(run(), f"griddispatch {domain}.{service}")
    await asyncio.wait({task}, timeout=CALL_TIMEOUT)


async def switch(hass: HomeAssistant, entity_id: str, on: bool) -> None:
    service = "turn_on" if on else "turn_off"
    await _call(hass, "homeassistant", service, {ATTR_ENTITY_ID: entity_id})


async def start_job(hass: HomeAssistant, entity_id: str) -> None:
    domain = entity_id.split(".")[0]
    if domain in ("button", "input_button"):
        await _call(hass, domain, "press", {ATTR_ENTITY_ID: entity_id})
    else:  # turning on a script does not wait for it to finish
        await switch(hass, entity_id, True)


class Setpoint:
    """A number entity in W, kW or A that sets the power of a load."""

    def __init__(self, hass: HomeAssistant, conf: Mapping[str, Any], volts: float) -> None:
        self.hass = hass
        self.entity_id: str = conf[CONF_CONTROL]
        self.enable: str | None = conf.get(CONF_ENABLE)
        self.volts = volts

    @property
    def factor(self) -> float:
        state = self.hass.states.get(self.entity_id)
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) if state else None
        return unit_factor(unit, self.volts)

    @property
    def power(self) -> float | None:
        value = number(self.hass, self.entity_id)
        return None if value is None else value * self.factor

    @property
    def available(self) -> bool:
        return exists(self.hass, self.entity_id) and (
            self.enable is None or exists(self.hass, self.enable)
        )

    @property
    def on(self) -> bool:
        if self.enable is not None:
            return is_on(self.hass, self.enable)
        return (self.power or 0) > self._floor * self.factor

    @property
    def _floor(self) -> float:
        """Lowest value the entity accepts, but never below zero."""
        state = self.hass.states.get(self.entity_id)
        return max(float(state.attributes.get("min", 0)), 0.0) if state else 0.0

    def _native(self, power: float) -> float:
        attributes = self.hass.states.get(self.entity_id).attributes
        low = float(attributes.get("min", 0))
        high = float(attributes.get("max", math.inf))
        step = float(attributes.get("step", 1) or 1)
        value = math.floor((power / self.factor - low) / step + 1e-6) * step + low
        return round(min(max(value, low), high), 6)

    async def set(self, on: bool, power: float) -> None:
        """Bring the device to the wanted state; only sends what differs."""
        if on:
            value = self._native(power)
            current = number(self.hass, self.entity_id)
            if current is None or abs(current - value) > 1e-6:
                await self._write(value)
            if self.enable and not is_on(self.hass, self.enable):
                await switch(self.hass, self.enable, True)
        elif self.enable:
            if is_on(self.hass, self.enable):
                await switch(self.hass, self.enable, False)
        elif self.on:
            await self._write(self._floor)

    async def _write(self, value: float) -> None:
        domain = self.entity_id.split(".")[0]
        await _call(
            self.hass, domain, "set_value", {ATTR_ENTITY_ID: self.entity_id, "value": value}
        )
