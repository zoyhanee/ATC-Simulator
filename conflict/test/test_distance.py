import pytest

from conflict.distance import horizontal_distance_nm
from knowledge.location import Location


def test_horizontal_distance_is_zero_for_same_location() -> None:
    location = Location(
        latitude=37.0,
        longitude=127.0,
    )

    distance = horizontal_distance_nm(
        location,
        location,
    )

    assert distance == pytest.approx(0.0)


def test_horizontal_distance_is_symmetric() -> None:
    first = Location(
        latitude=37.0,
        longitude=127.0,
    )

    second = Location(
        latitude=37.1,
        longitude=127.0,
    )

    first_to_second = horizontal_distance_nm(
        first,
        second,
    )

    second_to_first = horizontal_distance_nm(
        second,
        first,
    )

    assert first_to_second == pytest.approx(
        second_to_first,
    )


def test_horizontal_distance_increases_with_latitude_difference() -> None:
    nearby = Location(
        latitude=37.01,
        longitude=127.0,
    )

    far = Location(
        latitude=37.10,
        longitude=127.0,
    )

    origin = Location(
        latitude=37.0,
        longitude=127.0,
    )

    nearby_distance = horizontal_distance_nm(
        origin,
        nearby,
    )

    far_distance = horizontal_distance_nm(
        origin,
        far,
    )

    assert nearby_distance > 0.0
    assert far_distance > nearby_distance


def test_horizontal_distance_increases_with_longitude_difference() -> None:
    nearby = Location(
        latitude=37.0,
        longitude=127.01,
    )

    far = Location(
        latitude=37.0,
        longitude=127.10,
    )

    origin = Location(
        latitude=37.0,
        longitude=127.0,
    )

    nearby_distance = horizontal_distance_nm(
        origin,
        nearby,
    )

    far_distance = horizontal_distance_nm(
        origin,
        far,
    )

    assert nearby_distance > 0.0
    assert far_distance > nearby_distance


def test_horizontal_distance_is_independent_of_altitude() -> None:
    first = Location(
        latitude=37.0,
        longitude=127.0,
        altitude=10000.0,
    )

    second_low = Location(
        latitude=37.05,
        longitude=127.0,
        altitude=10000.0,
    )

    second_high = Location(
        latitude=37.05,
        longitude=127.0,
        altitude=30000.0,
    )

    low_distance = horizontal_distance_nm(
        first,
        second_low,
    )

    high_distance = horizontal_distance_nm(
        first,
        second_high,
    )

    assert low_distance == pytest.approx(
        high_distance,
    )