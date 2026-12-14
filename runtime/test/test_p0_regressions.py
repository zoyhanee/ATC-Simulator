"""
Regression tests for the P0 issues found in the first review.
"""

import pytest

from commands.heading_command import HeadingCommand
from commands.navigation_commands import DirectToCommand, HoldCommand
from knowledge.aircraft import Aircraft
from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from knowledge.waypoint import Waypoint
from runtime.simulation_engine import SimulationEngine
from runtime.world import World


def _flying(route: bool = False):
    """An aircraft at 10 000 ft, 250 kt, eastbound (optionally on a direct to a fix)."""
    world = World()
    aircraft = Aircraft()
    world.add_entity(aircraft)
    engine = SimulationEngine(world)
    engine.command_processor.authority.grant(aircraft.id)
    aircraft.state.location = Location(37.5, 126.5, 10000.0)
    aircraft.state.heading = aircraft.state.target_heading = 90.0
    aircraft.state.ground_speed = aircraft.state.target_speed = 250.0
    if route:
        engine.submit_command(DirectToCommand(aircraft_id=aircraft.id,
                                              fix=Waypoint(identifier="EAST", location=Location(37.5, 127.5))))
        engine.tick()
    return engine, aircraft


def test_heading_vector_overrides_route_following() -> None:
    engine, aircraft = _flying(route=True)
    assert aircraft.nav_mode is NavMode.LNAV

    engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=180.0))
    for _ in range(120):
        engine.tick()

    assert aircraft.nav_mode is NavMode.HEADING
    assert aircraft.state.heading == pytest.approx(180.0)


def test_direct_to_resumes_lateral_navigation() -> None:
    engine, aircraft = _flying()
    fix = Waypoint(identifier="FIX", location=Location(38.0, 126.5))

    engine.submit_command(DirectToCommand(aircraft_id=aircraft.id, fix=fix))
    for _ in range(90):
        engine.tick()

    assert aircraft.nav_mode is NavMode.LNAV
    expected = initial_bearing_deg(aircraft.state.location, fix.location)
    assert aircraft.state.heading == pytest.approx(expected, abs=1.0)


def test_bearing_uses_great_circle() -> None:
    bearing = initial_bearing_deg(Location(37.5, 126.5), Location(38.0, 127.0))
    assert bearing == pytest.approx(38.2, abs=0.1)


def test_one_degree_latitude_is_60_nm() -> None:
    assert distance_nm(Location(37.0, 127.0), Location(38.0, 127.0)) == pytest.approx(
        60.0, abs=0.1
    )


def test_holding_keeps_aircraft_near_fix() -> None:
    engine, aircraft = _flying()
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
