"""Setup: one entry for the house, subentries for loads, limits and batteries."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, CONF_NAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector as sel

from . import const as c
from .core.model import Kind


def _entity(domains: list[str]) -> sel.EntitySelector:
    return sel.EntitySelector(sel.EntitySelectorConfig(domain=domains))


def wrong_units(
    hass: HomeAssistant, data: Mapping[str, Any], fields: Mapping[str, tuple[str, ...]]
) -> dict[str, str]:
    """Check the unit instead of the device class, which many template sensors do not set."""
    errors = {}
    for field, units in fields.items():
        state = hass.states.get(data[field]) if data.get(field) else None
        if state and state.attributes.get(ATTR_UNIT_OF_MEASUREMENT) not in units:
            errors[field] = "unit"
    return errors


def _number(low: float, high: float, unit: str | None = None, step: Any = 1) -> sel.NumberSelector:
    config: dict[str, Any] = {
        "min": low,
        "max": high,
        "step": step,
        "mode": sel.NumberSelectorMode.BOX,
    }
    if unit:
        config["unit_of_measurement"] = unit
    return sel.NumberSelector(sel.NumberSelectorConfig(**config))


SENSOR = _entity(["sensor"])
POWER_UNITS = ("W", "kW", "MW")
CURRENT_UNITS = ("A", "mA")
WATT = _number(0, 100000, "W")
MINUTES = _number(0, 1440, "min")
PHASES = sel.SelectSelector(
    sel.SelectSelectorConfig(options=["1", "2", "3"], mode=sel.SelectSelectorMode.DROPDOWN)
)

HOUSE = vol.Schema(
    {
        vol.Optional(c.CONF_GRID_POWER): SENSOR,
        vol.Optional(c.CONF_GRID_INVERT, default=False): bool,
        vol.Optional(c.CONF_GRID_IMPORT): SENSOR,
        vol.Optional(c.CONF_GRID_EXPORT): SENSOR,
        vol.Optional(c.CONF_PV_POWER): SENSOR,
        vol.Optional(c.CONF_PRICE): _entity(["sensor", "input_number", "number"]),
        vol.Optional(c.CONF_MAX_IMPORT): WATT,
        vol.Required(c.CONF_VOLTAGE, default=230): _number(100, 260, "V"),
        vol.Required(c.CONF_ON_DELAY, default=60): _number(0, 1800, "s"),
        vol.Required(c.CONF_OFF_DELAY, default=180): _number(0, 1800, "s"),
        vol.Required(c.CONF_START_MARGIN, default=100): _number(0, 5000, "W"),
        vol.Required(c.CONF_TOLERANCE, default=100): _number(0, 5000, "W"),
        vol.Required(c.CONF_OVERRIDE, default=120): _number(0, 1440, "min"),
    }
)


def check_house(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    single = bool(data.get(c.CONF_GRID_POWER))
    pair = bool(data.get(c.CONF_GRID_IMPORT)), bool(data.get(c.CONF_GRID_EXPORT))
    if single and any(pair):
        return {"base": "grid_both"}
    if not single and not all(pair):
        return {"base": "grid_missing"}
    fields = (c.CONF_GRID_POWER, c.CONF_GRID_IMPORT, c.CONF_GRID_EXPORT, c.CONF_PV_POWER)
    return wrong_units(hass, data, dict.fromkeys(fields, POWER_UNITS))


class GridDispatchConfigFlow(ConfigFlow, domain=c.DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {} if user_input is None else check_house(self.hass, user_input)
        if user_input is not None and not errors:
            return self.async_create_entry(title=c.NAME, data={}, options=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(HOUSE, user_input),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HouseOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {
            c.SUBENTRY_LOAD: LoadFlow,
            c.SUBENTRY_LIMIT: LimitFlow,
            c.SUBENTRY_BATTERY: BatteryFlow,
        }


class HouseOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors = {} if user_input is None else check_house(self.hass, user_input)
        if user_input is not None and not errors:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                HOUSE, user_input or self.config_entry.options
            ),
            errors=errors,
        )


class _Flow(ConfigSubentryFlow):
    """Same form for adding and changing a subentry."""

    def _schema(self) -> vol.Schema:
        raise NotImplementedError

    def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        return {}

    def _extra(self) -> dict[str, Any]:
        return {}

    def _form(self, step_id: str, user_input: dict[str, Any] | None) -> SubentryFlowResult:
        errors = {} if user_input is None else self._check(user_input)
        if user_input is not None and not errors:
            data = {**user_input, **self._extra()}
            title = data.pop(CONF_NAME).strip()
            if self.source == "reconfigure":
                return self.async_update_and_abort(
                    self._get_entry(), self._get_reconfigure_subentry(), title=title, data=data
                )
            return self.async_create_entry(title=title, data=data)
        values = user_input
        if values is None and self.source == "reconfigure":
            sub = self._get_reconfigure_subentry()
            values = {CONF_NAME: sub.title, **sub.data}
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(self._schema(), values),
            errors=errors,
        )


class LimitFlow(_Flow):
    def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        return wrong_units(self.hass, data, {c.CONF_SENSOR: POWER_UNITS + CURRENT_UNITS})

    def _schema(self) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(c.CONF_CURRENT, default=16): _number(1, 250, "A", 0.5),
                vol.Required(c.CONF_PHASES, default="1"): PHASES,
                vol.Required(c.CONF_MARGIN, default=10): _number(0, 50, "%"),
                vol.Optional(c.CONF_SENSOR): SENSOR,
            }
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._form("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return self._form("reconfigure", user_input)


class BatteryFlow(_Flow):
    def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        units = {c.CONF_BATTERY_POWER: POWER_UNITS, c.CONF_SOC: ("%",)}
        return wrong_units(self.hass, data, units)

    def _schema(self) -> vol.Schema:
        return vol.Schema(
            {
                vol.Required(CONF_NAME): str,
                vol.Required(c.CONF_BATTERY_POWER): SENSOR,
                vol.Optional(c.CONF_BATTERY_INVERT, default=False): bool,
                vol.Required(c.CONF_SOC): SENSOR,
                vol.Required(c.CONF_PRIORITY_SOC, default=80): _number(0, 100, "%"),
                vol.Required(c.CONF_MAX_CHARGE): WATT,
            }
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self._form("user", user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        return self._form("reconfigure", user_input)


class LoadFlow(_Flow):
    kind: Kind

    def _extra(self) -> dict[str, Any]:
        return {c.CONF_KIND: self.kind.value}

    def _check(self, data: Mapping[str, Any]) -> dict[str, str]:
        if self.kind is Kind.VARIABLE and not 0 < data[c.CONF_MIN] <= data[c.CONF_MAX]:
            return {c.CONF_MIN: "range"}
        if data.get(c.CONF_BY_PRICE):
            if not self._get_entry().options.get(c.CONF_PRICE):
                return {c.CONF_BY_PRICE: "no_price"}
            if self.kind is Kind.JOB and not data.get(c.CONF_DEADLINE):
                return {c.CONF_DEADLINE: "deadline_needed"}
        return wrong_units(self.hass, data, {c.CONF_POWER: POWER_UNITS})

    def _schema(self) -> vol.Schema:
        kind = self.kind
        fields: dict[Any, Any] = {vol.Required(CONF_NAME): str}
        if kind is Kind.SWITCH:
            fields[vol.Required(c.CONF_CONTROL)] = _entity(
                ["switch", "input_boolean", "light", "fan", "climate", "water_heater", "humidifier"]
            )
        elif kind is Kind.VARIABLE:
            fields[vol.Required(c.CONF_CONTROL)] = _entity(["number", "input_number"])
            fields[vol.Optional(c.CONF_ENABLE)] = _entity(["switch", "input_boolean"])
            fields[vol.Required(c.CONF_MIN)] = _number(0, 100000, step="any")
            fields[vol.Required(c.CONF_MAX)] = _number(0, 100000, step="any")
            fields[vol.Required(c.CONF_STEP, default=1)] = _number(0.01, 10000, step="any")
        elif kind is Kind.JOB:
            fields[vol.Required(c.CONF_CONTROL)] = _entity(
                ["button", "input_button", "script", "switch", "input_boolean", "scene"]
            )
            state = _entity(["binary_sensor", "switch", "input_boolean", "sensor"])
            fields[vol.Optional(c.CONF_READY)] = state
            fields[vol.Optional(c.CONF_RUNNING)] = state
            fields[vol.Required(c.CONF_DURATION, default=120)] = _number(1, 1440, "min")
        if kind is not Kind.VARIABLE:
            fields[vol.Required(c.CONF_NOMINAL)] = _number(1, 100000, "W")
        fields[vol.Optional(c.CONF_POWER)] = SENSOR
        fields[vol.Required(c.CONF_PHASES, default="1")] = PHASES
        fields[vol.Required(c.CONF_PRIORITY, default=50)] = _number(1, 100)
        fields[vol.Required(c.CONF_SHARE, default=100)] = _number(5, 100, "%")
        fields[vol.Optional(c.CONF_MAX_PRICE)] = _number(-10, 1000, step="any")
        if kind is not Kind.JOB:
            fields[vol.Required(c.CONF_MIN_ON, default=10)] = MINUTES
            fields[vol.Required(c.CONF_MIN_OFF, default=5)] = MINUTES
            fields[vol.Required(c.CONF_MIN_RUNTIME, default=0)] = _number(0, 24, "h", 0.25)
        fields[vol.Optional(c.CONF_DEADLINE)] = sel.TimeSelector()
        fields[vol.Optional(c.CONF_BY_PRICE, default=False)] = bool
        limits = [
            sel.SelectOptionDict(value=sub.subentry_id, label=sub.title)
            for sub in self._get_entry().subentries.values()
            if sub.subentry_type == c.SUBENTRY_LIMIT
        ]
        if limits:
            fields[vol.Optional(c.CONF_LIMITS, default=[])] = sel.SelectSelector(
                sel.SelectSelectorConfig(options=limits, multiple=True)
            )
        return vol.Schema(fields)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_show_menu(step_id="user", menu_options=[kind.value for kind in Kind])

    async def _step(self, kind: Kind, user_input: dict[str, Any] | None) -> SubentryFlowResult:
        self.kind = kind
        return self._form(kind.value, user_input)

    async def async_step_switch(self, user_input=None) -> SubentryFlowResult:
        return await self._step(Kind.SWITCH, user_input)

    async def async_step_variable(self, user_input=None) -> SubentryFlowResult:
        return await self._step(Kind.VARIABLE, user_input)

    async def async_step_job(self, user_input=None) -> SubentryFlowResult:
        return await self._step(Kind.JOB, user_input)

    async def async_step_release(self, user_input=None) -> SubentryFlowResult:
        return await self._step(Kind.RELEASE, user_input)

    async def async_step_reconfigure(self, user_input=None) -> SubentryFlowResult:
        return await self._step(Kind(self._get_reconfigure_subentry().data[c.CONF_KIND]), None)
