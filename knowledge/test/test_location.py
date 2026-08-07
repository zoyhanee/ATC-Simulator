from dataclasses import FrozenInstanceError

import pytest

from knowledge.location import Location


def test_create_location() -> None:
    location = Location(
        latitude=37.460,
        longitude=126.440,
    )

    assert location.latitude == 37.460
    assert location.longitude == 126.440
    assert location.altitude == 0.0


def test_location_with_altitude() -> None:
    location = Location(
        latitude=37.460,
        longitude=126.440,
        altitude=12000,
    )

    assert location.altitude == 12000


def test_location_is_immutable() -> None:
    location = Location(
        latitude=37.460,
        longitude=126.440,
    )

    with pytest.raises(FrozenInstanceError):
        location.latitude = 38.0