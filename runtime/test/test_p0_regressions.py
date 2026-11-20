"""
Regression tests for the P0 issues found in the first review.
"""

import pytest

from commands.heading_command import HeadingCommand
from commands.navigation_commands import DirectToCommand, HoldCommand
from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from knowledge.waypoint import Waypoint
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.conflict_scenario import ConflictScenario
from scenario.simple_arrival_scenario import SimpleArrivalScenario


def test_heading_vector_overrides_route_following() -> None:
    engine = SimulationEngine(world=World(), scenario=SimpleArrivalScenario())
    engine.tick()
    aircraft = next(engine.world.aircraft())

    engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=180.0))
    for _ in range(120):
        engine.tick()

    assert aircraft.nav_mode is NavMode.HEADING
    assert aircraft.state.heading == pytest.approx(180.0)


def test_direct_to_resumes_lateral_navigation() -> None:
    engine = SimulationEngine(world=World(), scenario=ConflictScenario())
    aircraft = next(engine.world.aircraft())
    fix = Waypoint(identifier="FIX", location=Location(38.0, 126.5))

    engine.submit_command(DirectToCommand(aircraft_id=aircraft.id, fix=fix))
    for _ in range(90):
        engine.tick()

    assert aircraft.nav_mode is NavMode.LNAV
    expected = initial_bearing_deg(aircraft.state.location, fix.location)
    assert aircraft.state.heading == pytest.approx(expected, abs=1.0)


def test_reset_restores_conflict_scenario_aircraft() -> None:
    engine = SimulationEngine(world=World(), scenario=ConflictScenario())
    for _ in range(10):
        engine.tick()

    engine.reset()

    assert len(list(engine.world.aircraft())) == 2
    assert engine.clock.tick == 0


def test_bearing_uses_great_circle() -> None:
    bearing = initial_bearing_deg(Location(37.5, 126.5), Location(38.0, 127.0))
    assert bearing == pytest.approx(38.2, abs=0.1)


def test_one_degree_latitude_is_60_nm() -> None:
    assert distance_nm(Location(37.0, 127.0), Location(38.0, 127.0)) == pytest.approx(
        60.0, abs=0.1
    )


def test_conflict_scenario_starts_about_16nm_apart() -> None:
    engine = SimulationEngine(world=World(), scenario=ConflictScenario())
    first, second = list(engine.world.aircraft())
    assert distance_nm(first.state.location, second.state.location) == pytest.approx(
        15.96, abs=0.05
    )


def test_holding_keeps_aircraft_near_fix() -> None:
    engine = SimulationEngine(world=World(), scenario=ConflictScenario())
    aircraft = next(engine.world.aircraft())
    fix = Waypoint(identifier="HOLD", location=Location(37.5, 126.6))
    engine.submit_command(
        HoldCommand(aircraft_id=aircraft.id, fix=fix, inbound_course=90.0)
    )

    max_distance = 0.0
    for tick in range(900):
        engine.tick()
        if tick > 120:
            max_distance = max(
                max_distance, distance_nm(aircraft.state.location, fix.location)
            )

    assert aircraft.nav_mode is NavMode.HOLD
    # 250 kt, 60 s legs, standard rate turns: stays within ~9 NM
    assert max_distance < 10.0
