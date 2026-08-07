from knowledge.location import Location
from knowledge.navigation_target import NavigationTarget
from knowledge.route import Route
from knowledge.route_leg import RouteLeg


def create_leg(start_id: str, end_id: str) -> RouteLeg:
    start = NavigationTarget(
        identifier=start_id,
        location=Location(),
    )

    end = NavigationTarget(
        identifier=end_id,
        location=Location(),
    )

    return RouteLeg(
        start=start,
        end=end,
    )


def test_create_route() -> None:
    route = Route()

    assert len(route) == 0


def test_add_leg() -> None:
    route = Route()

    leg = create_leg("A", "B")

    route.add_leg(leg)

    assert len(route) == 1


def test_iterate_route() -> None:
    route = Route()

    leg1 = create_leg("A", "B")
    leg2 = create_leg("B", "C")

    route.add_leg(leg1)
    route.add_leg(leg2)

    assert list(route) == [leg1, leg2]


def test_clear_route() -> None:
    route = Route()

    route.add_leg(create_leg("A", "B"))
    route.add_leg(create_leg("B", "C"))

    route.clear()

    assert len(route) == 0