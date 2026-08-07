from knowledge.location import Location
from knowledge.navigation_target import NavigationTarget
from knowledge.route import Route
from knowledge.route_leg import RouteLeg
from knowledge.route_navigation import RouteNavigation


def create_target(identifier: str) -> NavigationTarget:
    return NavigationTarget(
        identifier=identifier,
        location=Location(),
    )


def create_route() -> Route:
    route = Route()

    route.add_leg(
        RouteLeg(
            start=create_target("A"),
            end=create_target("B"),
        )
    )

    route.add_leg(
        RouteLeg(
            start=create_target("B"),
            end=create_target("C"),
        )
    )

    return route


def test_current_target() -> None:
    navigation = RouteNavigation(create_route())

    assert navigation.current_target().identifier == "B"


def test_advance_navigation() -> None:
    navigation = RouteNavigation(create_route())

    navigation.advance()

    assert navigation.current_target().identifier == "C"


def test_navigation_completed() -> None:
    navigation = RouteNavigation(create_route())

    navigation.advance()
    navigation.advance()

    assert navigation.completed()


def test_completed_target_is_none() -> None:
    navigation = RouteNavigation(create_route())

    navigation.advance()
    navigation.advance()

    assert navigation.current_target() is None