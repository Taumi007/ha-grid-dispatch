"""The integration inside Home Assistant."""

import asyncio
import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from homeassistant.config_entries import ConfigSubentryData
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.griddispatch.const import DOMAIN
from custom_components.griddispatch.core.model import Mode

W = {"unit_of_measurement": "W"}
SWITCH = {
    "kind": "switch",
    "control": "input_boolean.boiler",
    "nominal_power": 2000,
    "phases": "1",
    "priority": 10,
    "surplus_share": 100,
    "min_on": 0,
    "min_off": 0,
    "min_runtime": 0,
}
VARIABLE = {
    **SWITCH,
    "kind": "variable",
    "control": "input_number.current",
    "enable": "input_boolean.charge",
    "minimum": 6,
    "maximum": 16,
    "step": 1,
    "phases": "3",
}
JOB = {
    "kind": "job",
    "control": "input_button.start",
    "nominal_power": 2000,
    "duration": 60,
    "phases": "1",
    "priority": 10,
    "surplus_share": 100,
}


def sub(kind, title, data):
    return ConfigSubentryData(
        subentry_id=title, subentry_type=kind, title=title, unique_id=None, data=data
    )


class Env:
    def __init__(self, hass, freezer):
        self.hass, self.freezer = hass, freezer

    async def setup(self, *subs, **options):
        hass = self.hass
        await async_setup_component(
            hass, "input_boolean", {"input_boolean": {"boiler": None, "charge": None}}
        )
        await async_setup_component(
            hass,
            "input_number",
            {"input_number": {"current": {"min": 0, "max": 16, "unit_of_measurement": "A"}}},
        )
        await async_setup_component(hass, "input_button", {"input_button": {"start": None}})
        await async_setup_component(hass, "homeassistant", {})
        self.entry = MockConfigEntry(
            domain=DOMAIN,
            title="GridDispatch",
            options={"grid_power": "sensor.grid", "on_delay": 30, "off_delay": 60, **options},
            subentries_data=list(subs),
        )
        self.entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(self.entry.entry_id)
        await hass.async_block_till_done()

    @property
    def hub(self):
        return self.entry.runtime_data

    def grid(self, watts):
        self.hass.states.async_set("sensor.grid", watts, W)

    async def run(self, seconds):
        for _ in range(seconds // 10):
            self.freezer.tick(timedelta(seconds=10))
            async_fire_time_changed(self.hass, dt_util.utcnow())
            await self.hass.async_block_till_done(wait_background_tasks=True)

    def id(self, platform, owner, key):
        return er.async_get(self.hass).async_get_entity_id(platform, DOMAIN, f"{owner}_{key}")

    def state(self, platform, owner, key):
        return self.hass.states.get(self.id(platform, owner, key)).state

    async def mode(self, owner, option):
        await self.hass.services.async_call(
            "select",
            "select_option",
            {"entity_id": self.id("select", owner, "mode"), "option": option},
            blocking=True,
        )
        await self.hass.async_block_till_done()

    def on(self, entity_id):
        return self.hass.states.get(entity_id).state == "on"


@pytest.fixture
def env(hass, freezer):
    freezer.move_to("2026-06-01 10:00:00+00:00")
    return Env(hass, freezer)


async def test_shadow_is_default_and_calls_nothing(hass, env):
    env.grid(-5000)
    await env.setup(
        sub("load", "boiler", SWITCH), sub("load", "car", VARIABLE), sub("load", "dish", JOB)
    )
    calls = []
    hass.bus.async_listen("call_service", calls.append)
    env.hub.loads["dish"].armed = True
    await env.run(200)
    assert calls == []
    assert env.state("select", "boiler", "mode") == "shadow"
    assert env.state("sensor", "boiler", "status") == "surplus"
    assert env.state("binary_sensor", "boiler", "released") == "off"


async def test_switches_on_and_off(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH))
    await env.mode("boiler", "auto")
    await env.run(60)
    assert env.on("input_boolean.boiler")
    env.grid(-500)  # the boiler takes its part now
    await env.run(200)
    assert env.on("input_boolean.boiler")
    assert env.state("sensor", "boiler", "status") == "surplus"
    env.grid(1800)
    await env.run(200)
    assert not env.on("input_boolean.boiler")


async def test_master_off_stops_commands(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH))
    await env.mode("boiler", "auto")
    await hass.services.async_call(
        "switch",
        "turn_off",
        {"entity_id": env.id("switch", env.entry.entry_id, "automatic")},
        blocking=True,
    )
    await env.run(200)
    assert not env.on("input_boolean.boiler")


async def test_variable_in_amps(hass, env):
    env.grid(-7000)
    await env.setup(sub("load", "car", VARIABLE))
    await env.mode("car", "auto")
    await env.run(40)
    assert env.on("input_boolean.charge")
    assert float(hass.states.get("input_number.current").state) == 10  # 10 A * 690 V
    env.grid(3000)
    await env.run(300)
    assert not env.on("input_boolean.charge")


async def test_manual_override(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH), override_minutes=10)
    await env.mode("boiler", "auto")
    await env.run(60)
    await hass.services.async_call(
        "input_boolean", "turn_off", {"entity_id": "input_boolean.boiler"}, blocking=True
    )
    await env.run(300)
    assert not env.on("input_boolean.boiler")
    assert env.state("sensor", "boiler", "status") == "manual"
    await env.run(600)
    assert env.on("input_boolean.boiler")


async def test_failing_device_is_retried_calmly(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH))
    calls = async_mock_service(hass, "homeassistant", "turn_on")
    await env.mode("boiler", "auto")
    await env.run(130)
    assert 2 <= len(calls) <= 5
    assert env.hub.loads["boiler"].override_until is None


async def test_hanging_device_does_not_block_the_others(hass, env, monkeypatch):
    async def brief_wait(_tasks, timeout):
        """The clock is frozen in tests, so the timeout is replaced by a few loop turns."""
        assert timeout
        for _ in range(20):
            await asyncio.sleep(0)

    monkeypatch.setattr(
        "custom_components.griddispatch.device.asyncio", SimpleNamespace(wait=brief_wait)
    )
    release = asyncio.Event()

    async def hang(_call):
        await release.wait()

    env.grid(-5000)
    hass.states.async_set("button.slow", "unknown")
    hass.services.async_register("button", "press", hang)
    await env.setup(
        sub("load", "slow", {**JOB, "control": "button.slow", "priority": 1}),
        sub("load", "boiler", SWITCH),
    )
    hub = env.hub
    hub.loads["slow"].armed = True
    for load in hub.loads.values():
        load.mode = Mode.AUTO
    for _ in range(6):
        env.freezer.tick(timedelta(seconds=10))
        await hub.async_update()
    release.set()
    assert hub.loads["slow"].job_started
    assert env.on("input_boolean.boiler")


async def test_job_with_arming_runs_once(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "dish", JOB))
    presses = async_mock_service(hass, "input_button", "press")
    await env.mode("dish", "auto")
    await env.run(120)
    assert not presses and env.state("sensor", "dish", "status") == "not_ready"
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": env.id("switch", "dish", "armed")}, blocking=True
    )
    await env.run(120)
    assert len(presses) == 1 and env.state("switch", "dish", "armed") == "off"
    assert env.state("sensor", "dish", "status") == "job_running"
    await env.run(3700)
    assert len(presses) == 1 and env.state("sensor", "dish", "status") == "not_ready"


async def test_job_deadline_with_grid_power(hass, env):
    """Now is 10:00 UTC; the test time zone is US/Pacific, 03:00."""
    env.grid(500)
    await env.setup(sub("load", "dish", {**JOB, "deadline": "05:00:00"}))
    presses = async_mock_service(hass, "input_button", "press")
    env.hub.loads["dish"].armed = True
    await env.mode("dish", "auto")
    await env.run(3000)
    assert not presses
    await env.run(720)
    assert len(presses) == 1


async def test_daily_runtime_is_made_up(hass, env):
    env.grid(500)
    await env.setup(sub("load", "boiler", {**SWITCH, "min_runtime": 1, "deadline": "05:00:00"}))
    await env.mode("boiler", "auto")
    await env.run(3000)
    assert not env.on("input_boolean.boiler")
    await env.run(720)
    assert env.on("input_boolean.boiler")
    await env.run(3600)
    assert not env.on("input_boolean.boiler")


async def test_limit(hass, env):
    env.grid(-9000)
    hass.states.async_set("sensor.fuse", 10, {"unit_of_measurement": "A"})
    limit = {"max_current": 16, "phases": "1", "margin": 0, "sensor": "sensor.fuse"}
    await env.setup(
        sub("limit", "fuse", limit), sub("load", "boiler", {**SWITCH, "limits": ["fuse"]})
    )
    await env.mode("boiler", "auto")
    await env.run(200)
    assert env.state("sensor", "boiler", "status") == "limit"
    assert float(env.state("sensor", "fuse", "headroom")) == 6 * 230
    assert not env.on("input_boolean.boiler")
    hass.states.async_set("sensor.fuse", 2, {"unit_of_measurement": "A"})
    await env.run(60)
    assert env.on("input_boolean.boiler")


async def test_release_signal(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "own", {**SWITCH, "kind": "release"}))
    await env.mode("own", "auto")
    await env.run(60)
    assert env.state("binary_sensor", "own", "released") == "on"


async def test_settings_survive_reload_and_nothing_is_switched(hass, env):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH))
    await env.mode("boiler", "auto")
    await env.run(60)
    env.grid(-500)
    assert await hass.config_entries.async_reload(env.entry.entry_id)
    await hass.async_block_till_done()
    await env.run(100)
    assert env.state("select", "boiler", "mode") == "auto"
    assert env.on("input_boolean.boiler")


async def test_missing_devices_do_not_break_the_cycle(hass, env):
    broken = {**SWITCH, "control": "switch.gone", "limits": ["deleted"]}
    gone = {**VARIABLE, "control": "number.gone", "enable": "switch.gone"}
    env.grid(-2500)
    await env.setup(
        sub("load", "broken", broken), sub("load", "gone", gone), sub("load", "boiler", SWITCH)
    )
    for name in ("broken", "gone", "boiler"):
        await env.mode(name, "auto")
    await env.run(60)
    assert env.state("sensor", "broken", "status") == "unavailable"
    assert env.state("sensor", "gone", "status") == "unavailable"
    assert env.on("input_boolean.boiler")


async def test_config_flow(hass, env):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    base = {
        "voltage": 230,
        "on_delay": 60,
        "off_delay": 180,
        "start_margin": 100,
        "import_tolerance": 100,
        "override_minutes": 120,
    }
    configure = hass.config_entries.flow.async_configure
    result = await configure(result["flow_id"], base)
    assert result["errors"] == {"base": "grid_missing"}
    hass.states.async_set("sensor.energy", 5, {"unit_of_measurement": "kWh"})
    result = await configure(result["flow_id"], {**base, "grid_power": "sensor.energy"})
    assert result["errors"] == {"grid_power": "unit"}
    fields = {str(key): value for key, value in result["data_schema"].schema.items()}
    assert "device_class" not in fields["grid_power"].config
    env.grid(0)  # a sensor without device class
    result = await configure(result["flow_id"], {**base, "grid_power": "sensor.grid"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]

    flows = hass.config_entries.subentries
    result = await flows.async_init((entry.entry_id, "load"), context={"source": "user"})
    assert result["type"] is FlowResultType.MENU
    result = await flows.async_configure(result["flow_id"], {"next_step_id": "switch"})
    data = {k: v for k, v in SWITCH.items() if k != "kind"}
    result = await flows.async_configure(
        result["flow_id"], {"name": "Boiler", **data, "plan_by_price": True}
    )
    assert result["errors"] == {"plan_by_price": "no_price"}
    result = await flows.async_configure(result["flow_id"], {"name": "Boiler", **data})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    (load,) = entry.subentries.values()
    assert load.data["kind"] == "switch"
    assert list(entry.runtime_data.loads) == [load.subentry_id]

    result = await flows.async_init(
        (entry.entry_id, "load"),
        context={"source": "reconfigure", "subentry_id": load.subentry_id},
    )
    assert result["step_id"] == "switch"
    result = await flows.async_configure(
        result["flow_id"], {"name": "Pump", **data, "nominal_power": 500}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    (load,) = entry.subentries.values()
    assert load.title == "Pump" and load.data["nominal_power"] == 500
    assert load.data["kind"] == "switch"


async def test_websocket(hass, env, hass_ws_client):
    env.grid(-2500)
    await env.setup(sub("load", "boiler", SWITCH), max_import=10000)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "griddispatch/subscribe"})
    assert (await client.receive_json())["success"]
    event = (await client.receive_json())["event"]
    assert event["surplus"] == 2500 and event["limits"][0]["id"] == "grid"
    assert event["loads"][0]["entities"]["mode"].startswith("select.")


def _keys(data):
    return {k: _keys(v) for k, v in data.items()} if isinstance(data, dict) else None


def test_translations_in_sync():
    root = Path(__file__).parent.parent / "custom_components" / DOMAIN
    strings, en, de = (
        json.loads((root / name).read_text("utf-8"))
        for name in ("strings.json", "translations/en.json", "translations/de.json")
    )
    assert strings == en and _keys(en) == _keys(de)
