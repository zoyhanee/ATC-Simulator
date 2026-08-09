import pytest

from conflict.vertical_distance import vertical_distance_ft
from knowledge.location import Location


def test_vertical_distance_is_zero_for_same_altitude() -> None:
    first = Location(
        altitude=10000.0,
    )

    second = Location(
        altitude=10000.0,
    )

    assert vertical_distance_ft(
        first,
        second,
    ) == pytest.approx(0.0)


def test_vertical_distance_returns_absolute_difference() -> None:
    first = Location(
        altitude=10000.0,
    )

    second = Location(
        altitude=12000.0,
    )

    assert vertical_distance_ft(
        first,
        second,
    ) == pytest.approx(2000.0)


def test_vertical_distance_is_symmetric() -> None:
    first = Location(
        altitude=10000.0,
    )

    second = Location(
        altitude=12000.0,
    )

    assert vertical_distance_ft(
        first,
        second,
    ) == pytest.approx(
        vertical_distance_ft(
            second,
            first,
        )
    )


def test_vertical_distance_handles_aircraft_below_first_aircraft() -> None:
    first = Location(
        altitude=15000.0,
    )

    second = Location(
        altitude=10000.0,
    )

    assert vertical_distance_ft(
        first,
        second,
    ) == pytest.approx(5000.0)