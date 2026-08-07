from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint

from runtime.world import World

from navigation.route_tracker import RouteTracker


def test_tracker_advances_route() -> None:
    waypoint1 = Waypoint(
        identifier="A",
        location=Location(
            latitude=37.0,
            longitude=126.0,
        ),
    )

    waypoint2 = Waypoint(
        identifier="B",
        location=Location(
            latitude=38.0,
            longitude=126.0,
        ),
    )

    route = Route(
        legs=[
            RouteLeg(start=None, end=waypoint1),
            RouteLeg(start=waypoint1, end=waypoint2),
        ],
    )

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
        ),
    )

    aircraft.navigation = RouteNavigation(route)

    RouteTracker.update(aircraft)

    assert aircraft.navigation.current_leg_index == 1
    
    
def test_tracker_does_not_advance_when_not_reached() -> None:
    waypoint = Waypoint(
        identifier="A",
        location=Location(
            latitude=38.0,
            longitude=126.0,
        ),
    )

    route = Route(
        legs=[
            RouteLeg(
                start=None,
                end=waypoint,
            )
        ],
    )

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
        ),
    )

    aircraft.navigation = RouteNavigation(route)

    RouteTracker.update(aircraft)

    assert aircraft.navigation.current_leg_index == 0
    

def test_tracker_updates_world() -> None:
    waypoint1 = Waypoint(
        identifier="A",
        location=Location(
            latitude=37.0,
            longitude=126.0,
        ),
    )

    waypoint2 = Waypoint(
        identifier="B",
        location=Location(
            latitude=38.0,
            longitude=126.0,
        ),
    )

    route = Route(
        legs=[
            RouteLeg(
                start=None,
                end=waypoint1,
            ),
            RouteLeg(
                start=waypoint1,
                end=waypoint2,
            ),
        ],
    )

    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
        ),
    )

    aircraft.navigation = RouteNavigation(route)

    world = World()
    world.add_entity(aircraft)

    RouteTracker.update_world(world)

    assert aircraft.navigation.current_leg_index == 1