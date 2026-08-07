from knowledge.location import Location
from knowledge.waypoint import Waypoint


def test_create_waypoint() -> None:
    waypoint = Waypoint(
        identifier="DOGOS",
    )

    assert waypoint.identifier == "DOGOS"


def test_waypoint_location() -> None:
    waypoint = Waypoint(
        identifier="DOGOS",
        location=Location(
            latitude=37.5,
            longitude=126.8,
        ),
    )

    assert waypoint.location.latitude == 37.5
    assert waypoint.location.longitude == 126.8