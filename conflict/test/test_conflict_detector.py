from conflict.conflict_detector import ConflictDetector
from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.flight_rules import FlightRules
from knowledge.location import Location
from runtime.world import World


def make_aircraft(
    *,
    longitude: float = 0.0,
    altitude: float = 10000.0,
    heading: float = 90.0,
    flight_rules: FlightRules = FlightRules.IFR,
) -> Aircraft:
    return Aircraft(
        flight_rules=flight_rules,
        state=AircraftState(
            location=Location(
                latitude=0.0,
                longitude=longitude,
                altitude=altitude,
            ),
            heading=heading,
        ),
    )


def test_no_conflict_with_no_aircraft() -> None:
    world = World()

    conflicts = ConflictDetector().detect(world)

    assert conflicts == []


def test_no_conflict_with_one_aircraft() -> None:
    world = World()

    aircraft = make_aircraft()

    world.add_entity(aircraft)

    conflicts = ConflictDetector().detect(world)

    assert conflicts == []


def test_no_conflict_when_aircraft_are_separated() -> None:
    world = World()

    first = make_aircraft(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )

    second = make_aircraft(
        longitude=0.1,
        altitude=12000.0,
        heading=270.0,
    )

    world.add_entity(first)
    world.add_entity(second)

    conflicts = ConflictDetector().detect(world)

    assert conflicts == []


def test_conflict_is_detected_when_aircraft_are_not_separated() -> None:
    world = World()

    first = make_aircraft(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )

    second = make_aircraft(
        longitude=0.05,
        altitude=10500.0,
        heading=270.0,
    )

    world.add_entity(first)
    world.add_entity(second)

    conflicts = ConflictDetector().detect(world)

    assert len(conflicts) == 1

    conflict = conflicts[0]

    assert conflict.first_aircraft_id == first.id
    assert conflict.second_aircraft_id == second.id
    assert conflict.separation.is_separated is False
    

def test_aircraft_pairs_are_checked_only_once() -> None:
    world = World()

    first = make_aircraft(
        longitude=0.0,
        altitude=10000.0,
    )

    second = make_aircraft(
        longitude=0.01,
        altitude=10500.0,
    )

    third = make_aircraft(
        longitude=0.02,
        altitude=11000.0,
    )

    world.add_entity(first)
    world.add_entity(second)
    world.add_entity(third)

    conflicts = ConflictDetector().detect(world)

    assert len(conflicts) == 2