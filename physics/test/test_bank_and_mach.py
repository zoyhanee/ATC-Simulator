"""
Fighters turn at 60 deg of bank and keep their cruise Mach unless a
speed is assigned; Mach assignments follow the altitude.
"""

from uuid import uuid4

import pytest

from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_performance import get_performance
from knowledge.aircraft_state import AircraftState
from knowledge.atmosphere import kt_to_mach, mach_to_kt, speed_of_sound_kt, turn_rate_dps
from knowledge.location import Location
from physics.aircraft_dynamics import AircraftDynamics
from runtime.world import World


def fighter(kind="KF16", speed=450.0, altitude=25000.0, cruise=False):
    return Aircraft(
        id=uuid4(), callsign="TEST A", aircraft_type=kind, category=AircraftCategory.MILITARY,
        state=AircraftState(location=Location(36.0, 127.0, altitude), heading=0.0,
                            ground_speed=speed, target_speed=speed, cruise_speed=cruise),
    )


def test_atmosphere() -> None:
    assert speed_of_sound_kt(0) == pytest.approx(661.5, abs=0.1)
    assert speed_of_sound_kt(40000) == pytest.approx(573.6, abs=0.5)
    assert kt_to_mach(mach_to_kt(0.87, 30000), 30000) == pytest.approx(0.87)


@pytest.mark.parametrize("speed,rate", [(450.0, 4.2), (600.0, 3.2)])
def test_fighters_turn_at_60_degrees_of_bank(speed, rate) -> None:
    assert turn_rate_dps(speed, 60.0) == pytest.approx(rate, abs=0.1)
    aircraft = fighter(speed=speed)
    aircraft.state.target_heading = 90.0
    AircraftDynamics.update(aircraft, 1.0)
    assert aircraft.state.heading == pytest.approx(rate, abs=0.1)


def test_kt1_banks_30_degrees_and_airliners_keep_their_rate() -> None:
    assert get_performance("KT1").turn_rate_at(200.0) == pytest.approx(3.15, abs=0.05)
    assert get_performance("A320").turn_rate_at(450.0) == 3.0


def test_cruise_mach_is_the_default_fighter_speed() -> None:
    aircraft = fighter(speed=350.0, altitude=30000.0, cruise=True)
    for _ in range(120):
        AircraftDynamics.update(aircraft, 1.0)
    expected = mach_to_kt(0.87, 30000.0)
    assert 500 < expected < 520
    assert aircraft.state.ground_speed == pytest.approx(expected, abs=1.0)
    # 0.85 - 0.9 Mach -> roughly 450 - 600 kt over the transit levels
    for kind in ("KF16", "F15K", "FA50", "F35A"):
        perf = get_performance(kind)
        assert 450 <= perf.cruise_speed_at(14000) <= 600
        assert 0.85 <= perf.cruise_mach <= 0.9


def test_assigned_mach_follows_altitude_and_cruise_resumes() -> None:
    world = World()
    aircraft = fighter(speed=500.0, altitude=20000.0, cruise=True)
    world.add_entity(aircraft)
    command = SpeedCommand(aircraft_id=aircraft.id, mach=0.80)
    command.validate(world)
    command.execute(world)
    AircraftDynamics.update(aircraft, 1.0)
    assert aircraft.state.target_speed == pytest.approx(mach_to_kt(0.80, 20000.0), abs=0.5)
    aircraft.state.location = Location(36.0, 127.0, 35000.0)
    AircraftDynamics.update(aircraft, 1.0)
    assert aircraft.state.target_speed == pytest.approx(mach_to_kt(0.80, 35000.0), abs=0.5)
    knots = SpeedCommand(aircraft_id=aircraft.id, ground_speed=400.0)
    knots.validate(world)
    knots.execute(world)
    AircraftDynamics.update(aircraft, 1.0)
    assert aircraft.state.target_speed == 400.0 and aircraft.state.target_mach is None
    ResumeCruiseCommand(aircraft_id=aircraft.id).execute(world)
    AircraftDynamics.update(aircraft, 1.0)
    assert aircraft.state.target_speed == pytest.approx(get_performance("KF16").cruise_speed_at(35000.0))


def test_speed_command_validation() -> None:
    world = World()
    aircraft = fighter()
    world.add_entity(aircraft)
    for bad in (SpeedCommand(aircraft_id=aircraft.id), SpeedCommand(aircraft_id=aircraft.id, ground_speed=400, mach=0.8),
                SpeedCommand(aircraft_id=aircraft.id, ground_speed=900), SpeedCommand(aircraft_id=aircraft.id, mach=1.6)):
        with pytest.raises(ValueError):
            bad.validate(world)
