from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.waypoint import Waypoint

from navigation.waypoint_arrival import WaypointArrival


def test_reached_waypoint() -> None:
    aircraft = Aircraft(
        state=AircraftState(
            location=Location(
                latitude=37.0000,
                longitude=126.0000,
            ),
        ),
    )

    waypoint = Waypoint(
        identifier="DOGOS",
        location=Location(
            latitude=37.0001,
            longitude=126.0001,
        ),
    )

    # 0.0001 deg ~ 0.008 NM
    assert WaypointArrival.reached(
        aircraft,
        waypoint,
        tolerance=0.01,
    )


def test_not_reached_waypoint() -> None:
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
            longitude=127.0,
        ),
    )

    assert not WaypointArrival.reached(
        aircraft,
        waypoint,
        tolerance=0.001,
    )