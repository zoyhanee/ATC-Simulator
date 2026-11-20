import pytest

from knowledge.location import Location
from navigation.navigation_math import NavigationMath


def test_bearing_north() -> None:
    origin = Location(37.0, 126.0)
    destination = Location(38.0, 126.0)

    bearing = NavigationMath.bearing(
        origin,
        destination,
    )

    assert bearing == 0.0


def test_bearing_east() -> None:
    origin = Location(37.0, 126.0)
    destination = Location(37.0, 127.0)

    bearing = NavigationMath.bearing(
        origin,
        destination,
    )

    # Great-circle initial bearing along a parallel is slightly
    # less than 090 in the northern hemisphere.
    assert bearing == pytest.approx(89.70, abs=0.01)
    

def test_distance_same_point() -> None:
    location = Location(
        latitude=37.0,
        longitude=126.0,
    )

    assert (
        NavigationMath.distance(
            location,
            location,
        )
        == 0.0
    )


def test_distance_positive() -> None:
    origin = Location(
        latitude=37.0,
        longitude=126.0,
    )

    destination = Location(
        latitude=38.0,
        longitude=126.0,
    )

    assert (
        NavigationMath.distance(
            origin,
            destination,
        )
        > 0
    )