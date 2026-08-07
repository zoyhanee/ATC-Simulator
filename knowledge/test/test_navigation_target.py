from knowledge.location import Location
from knowledge.navigation_target import NavigationTarget


def test_create_navigation_target() -> None:
    target = NavigationTarget(
        identifier="DOGOS",
        location=Location(
            latitude=37.52,
            longitude=126.80,
        ),
    )

    assert target.identifier == "DOGOS"
    assert target.location.latitude == 37.52
    assert target.location.longitude == 126.80


def test_navigation_targets_are_independent() -> None:
    target1 = NavigationTarget(
        identifier="A",
        location=Location(
            latitude=1.0,
            longitude=2.0,
        ),
    )

    target2 = NavigationTarget(
        identifier="B",
        location=Location(
            latitude=3.0,
            longitude=4.0,
        ),
    )

    assert target1.identifier != target2.identifier
    assert target1.location != target2.location