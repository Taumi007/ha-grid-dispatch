import random

import pytest

from custom_components.griddispatch.core.model import Kind, LoadConfig, Mode, Plan, Reason

from .house import Device, House, job, switch, variable


def test_starts_on_surplus_after_delay_and_stops_after_delay():
    boiler = Device(switch("boiler", 2000))
    house = House([boiler], pv=2500)
    house.step()
    assert not boiler.on and house.reason("boiler") == Reason.CONFIRMING
    house.run(70)
    assert boiler.on and house.reason("boiler") == Reason.SURPLUS
    house.pv = 500
    house.run(120)
    assert boiler.on  # a cloud does not switch it off
    house.run(240)
    assert not boiler.on and house.reason("boiler") == Reason.WAITING_SURPLUS


def test_short_cloud_is_ridden_out():
    boiler = Device(switch("boiler", 2000))
    house = House([boiler], pv=2600)
    house.run(200)
    house.pv = 0
    house.run(90)
    house.pv = 2600
    house.run(600)
    assert boiler.on and boiler.switches == 1


def test_priority_decides_and_preempts():
    first = Device(switch("first", 2000), priority=1)
    second = Device(switch("second", 1000), priority=2)
    house = House([first, second], pv=1500)
    house.run(200)
    assert second.on and not first.on
    house.pv = 2500
    house.run(300)
    assert first.on and not second.on
    house.pv = 3600
    house.run(300)
    assert first.on and second.on


def test_min_on_protects_from_preemption():
    first = Device(switch("first", 2000), priority=1)
    second = Device(switch("second", 1000, min_on=1800), priority=2)
    house = House([first, second], pv=1500)
    house.run(200)
    house.pv = 2500
    house.run(600)
    assert second.on and not first.on
    house.run(1800)
    assert first.on and not second.on


def test_min_off():
    boiler = Device(switch("boiler", 1000, min_off=1800))
    house = House([boiler], pv=1500)
    house.run(200)
    house.pv = 0
    house.run(400)
    assert not boiler.on
    house.pv = 1500
    house.run(300)
    assert not boiler.on and house.reason("boiler") == Reason.MIN_OFF
    house.run(1800)
    assert boiler.on


def test_partial_surplus_share():
    pump = Device(switch("pump", 2000, surplus_share=0.5))
    house = House([pump], pv=1450)
    house.run(300)
    assert pump.on and house.net > 0


def test_variable_follows_surplus():
    car = Device(variable("car", 1400, 11000, 230, phases=3))
    house = House([car], pv=4300)
    house.run(300)
    assert car.on and 3700 <= car.setpoint <= 4000
    house.pv = 8300
    house.run(300)
    assert 7700 <= car.setpoint <= 8000
    house.pv = 1000
    house.run(600)
    assert not car.on


def test_variable_that_takes_less_leaves_the_rest():
    car = Device(variable("car", 1400, 11000, 230), priority=1, takes=2000)
    boiler = Device(switch("boiler", 2000), priority=2)
    house = House([car, boiler], pv=5000)
    house.run(600)
    assert car.on and boiler.on


def test_satisfied_thermostat_frees_surplus():
    boiler = Device(switch("boiler", 2000), priority=1, takes=0)
    heater = Device(switch("heater", 2000), priority=2)
    house = House([boiler, heater], pv=2600)
    house.run(400)
    assert boiler.on and heater.on


def test_job_is_never_interrupted():
    dishwasher = Device(job("dishwasher", 2000))
    house = House([dishwasher], pv=2600)
    house.run(200)
    assert dishwasher.on
    house.pv = 0
    house.fuses = {}
    house.run(3600)
    assert dishwasher.on and house.reason("dishwasher") == Reason.JOB_RUNNING


def test_job_waits_for_ready():
    dishwasher = Device(job("dishwasher", 2000), ready=False)
    house = House([dishwasher], pv=5000)
    house.run(200)
    assert not dishwasher.on and house.reason("dishwasher") == Reason.NOT_READY
    dishwasher.ready = True
    house.run(100)
    assert dishwasher.on


def test_plan_runs_without_surplus():
    pump = Device(switch("pump", 1000), plan=Plan(True, Reason.CATCH_UP))
    house = House([pump])
    house.step()
    assert pump.on and house.reason("pump") == Reason.CATCH_UP


def test_price():
    pump = Device(switch("pump", 1000, max_price=0.1))
    house = House([pump], price=0.2)
    house.run(100)
    assert not pump.on
    house.price = 0.05
    house.step()
    assert pump.on and house.reason("pump") == Reason.PRICE


@pytest.mark.parametrize("mode", [Mode.AUTO, Mode.ON])
def test_limit_blocks_start(mode):
    heater = Device(switch("heater", 3000, limits=("f1",)), mode=mode)
    house = House([heater], pv=9000, fuses={"f1": 3600}, other_on_fuse=1000)
    house.run(300)
    assert not heater.on and house.reason("heater") == Reason.LIMIT


def test_limit_sheds_lowest_priority_even_within_min_on():
    a = Device(switch("a", 2000, limits=("f1",)), priority=1)
    b = Device(switch("b", 1000, limits=("f1",), min_on=3600), priority=2)
    house = House([a, b], pv=9000, fuses={"f1": 3600})
    house.run(300)
    assert a.on and b.on
    house.other_on_fuse = 1000
    house.run(40)
    assert a.on and not b.on


def test_short_peak_does_not_shed():
    a = Device(switch("a", 2000, limits=("f1",)))
    house = House([a], pv=9000, fuses={"f1": 3600})
    house.run(300)
    house.other_on_fuse = 3000
    house.step()
    house.other_on_fuse = 0
    house.run(100)
    assert a.on and a.switches == 1


def test_running_job_reserves_its_peak():
    washer = Device(job("washer", 2200, limits=("f1",)), priority=1, takes=100)
    heater = Device(switch("heater", 2000, limits=("f1",)), priority=2)
    house = House([washer, heater], pv=9000, fuses={"f1": 3600})
    house.run(600)
    assert washer.on and not heater.on


def test_variable_stays_inside_limit():
    car = Device(variable("car", 1400, 11000, 230, limits=("f1",)))
    house = House([car], pv=20000, fuses={"f1": 6000})
    house.run(200)
    assert car.on and 5700 <= car.setpoint <= 6000
    house.other_on_fuse = 3000
    house.run(20)
    assert car.on and car.setpoint <= 3000


def test_three_phase_load_on_single_phase_limit():
    car = Device(variable("car", 4140, 11040, 690, phases=3, limits=("l1",)))
    house = House([car], pv=30000, fuses={"l1": 2500}, fuse_phases=1)
    house.run(200)
    assert car.on and 6800 <= car.setpoint <= 7500


def test_unknown_limit_blocks_start_but_does_not_shed():
    a = Device(switch("a", 1000, limits=("f1",)))
    house = House([a], pv=9000, fuses={"f1": 3600}, fuse_known=False)
    house.run(200)
    assert not a.on
    house.fuse_known = True
    house.run(200)
    house.fuse_known = False
    house.run(200)
    assert a.on


def test_lost_meter_stops_surplus_loads_only():
    a = Device(switch("a", 1000))
    b = Device(switch("b", 1000), mode=Mode.ON)
    house = House([a, b], pv=9000)
    house.run(200)
    house.grid_known = False
    house.run(200)
    assert a.on
    house.run(200)
    assert not a.on and b.on and house.reason("a") == Reason.NO_DATA


def test_battery_first_until_priority_soc():
    boiler = Device(switch("boiler", 1500))
    house = House([boiler], pv=3000, battery=(40, 80, 2500))
    house.run(300)
    assert not boiler.on
    house.battery = (85, 80, 2500)
    house.run(300)
    assert boiler.on


def test_battery_discharge_is_no_surplus():
    boiler = Device(switch("boiler", 500))
    house = House([boiler], pv=0, base=300, battery=(90, 20, 2500))
    house.run(300)
    assert not boiler.on


def test_shadow_never_active_and_does_not_influence_others():
    shadow = Device(switch("shadow", 2000), mode=Mode.SHADOW, priority=1)
    real = Device(switch("real", 2000), priority=2)
    house = House([shadow, real], pv=2600)
    house.run(300)
    assert real.on and not shadow.on
    assert not house.result.decisions["shadow"].active
    house.pv = 5000
    house.run(300)
    assert house.result.decisions["shadow"].run and not shadow.on


def test_shadow_with_running_device_sees_own_power():
    boiler = Device(switch("boiler", 2000), mode=Mode.SHADOW, on=True)
    house = House([boiler], pv=2600)
    house.run(600)
    decision = house.result.decisions["boiler"]
    assert decision.run and decision.reason == Reason.SURPLUS and boiler.on


def test_override_and_unavailable_are_left_alone():
    a = Device(switch("a", 1000), override=True, on=True)
    b = Device(switch("b", 1000), available=False)
    house = House([a, b], pv=0)
    house.run(1000)
    assert a.on and house.reason("a") == Reason.MANUAL
    assert house.reason("b") == Reason.UNAVAILABLE


def test_device_that_ignores_commands_does_not_block_measurement():
    dead = Device(switch("dead", 1000), priority=1, follows=False, metered=True)
    other = Device(switch("other", 1000), priority=2)
    house = House([dead, other], pv=5000)
    house.run(400)
    assert other.on
    house.pv = 0
    house.run(900)
    assert not other.on


def test_forced_off():
    a = Device(switch("a", 1000, min_on=3600))
    house = House([a], pv=9000)
    house.run(200)
    assert a.on
    a.mode = Mode.OFF
    house.step()
    assert not a.on


def test_unmetered_load():
    a = Device(switch("a", 1000), metered=False)
    house = House([a], pv=1500)
    house.run(1200)
    assert a.on and a.switches == 1


def test_release_kind():
    a = Device(LoadConfig("a", Kind.RELEASE, 1000))
    house = House([a], pv=1500)
    house.run(200)
    assert house.result.decisions["a"].run


@pytest.mark.parametrize("seed", range(15))
def test_random_days_respect_limits_and_stay_calm(seed):
    """Whatever the sun does: no sustained overload, no flapping."""
    rng = random.Random(seed)
    devices = [
        Device(switch("a", 2000, limits=("f1", "grid"), min_on=300), priority=1),
        Device(switch("b", 1000, limits=("f1",)), priority=2, metered=False),
        Device(variable("c", 1400, 7000, 230, limits=("grid",)), priority=3),
        Device(job("d", 2000, limits=("f1",)), priority=4),
    ]
    house = House(devices, fuses={"f1": 3700, "grid": 11000})
    over = longest = 0
    for i in range(4000):
        if i % 30 == 0:
            house.pv = max(0, rng.gauss(4000, 3000))
        if i % 50 == 0:
            house.other_on_fuse = rng.choice([0, 0, 500, 1200])
        house.step()
        job_w = devices[3].power
        free = 3700 - house.other_on_fuse - job_w
        load = sum(d.power for d in devices[:2])
        over = over + 1 if load > max(free, 0) else 0
        longest = max(longest, over)
    assert longest <= 3
    hours = 4000 * 10 / 3600
    assert all(d.switches / hours < 12 for d in devices)
