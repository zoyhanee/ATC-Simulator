from knowledge.location import Location
from knowledge.navigation_target import NavigationTarget
from knowledge.route_leg import RouteLeg


def test_create_route_leg() -> None:
    start = NavigationTarget(
        identifier="DOGOS",
        location=Location(
            latitude=37.5,
            longitude=126.8,
        ),
    )

    end = NavigationTarget(
        identifier="GUKDO",
        location=Location(
            latitude=36.8,
            longitude=127.5,
        ),
    )

    leg = RouteLeg(
        start=start,
        end=end,
    )

    assert leg.start is start
    assert leg.end is end