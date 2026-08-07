from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation
from knowledge.waypoint import Waypoint

from runtime.world import World

from navigation.navigation_follower import NavigationFollower


def test_navigation_updates_heading() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
        ),
    )

    waypoint = Waypoint(
        identifier="DOGOS",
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
            ),
        ],
    )

    aircraft.navigation = RouteNavigation(
        route=route,
    )

    NavigationFollower.update(aircraft)

    assert aircraft.state.heading == 0.0
    

def test_navigation_updates_world() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0,
                longitude=126.0,
            ),
        ),
    )

    waypoint = Waypoint(
        identifier="DOGOS",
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
            ),
        ],
    )

    aircraft.navigation = RouteNavigation(route)

    world = World()
    world.add_entity(aircraft)

    NavigationFollower.update_world(world)

    assert aircraft.state.heading == 0.0