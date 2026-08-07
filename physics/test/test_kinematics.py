from knowledge.location import Location
from physics.kinematics import Kinematics


def test_move_north() -> None:
    location = Location(
        latitude=37.0,
        longitude=126.0,
    )

    new_location = Kinematics.move(
        location=location,
        heading=0,
        ground_speed=250,
        dt=10,
    )

    assert new_location.latitude > location.latitude
    assert new_location.longitude == location.longitude


def test_move_east() -> None:
    location = Location(
        latitude=37.0,
        longitude=126.0,
    )

    new_location = Kinematics.move(
        location=location,
        heading=90,
        ground_speed=250,
        dt=10,
    )

    assert new_location.longitude > location.longitude


def test_move_south() -> None:
    location = Location(
        latitude=37.0,
        longitude=126.0,
    )

    new_location = Kinematics.move(
        location=location,
        heading=180,
        ground_speed=250,
        dt=10,
    )

    assert new_location.latitude < location.latitude


def test_move_west() -> None:
    location = Location(
        latitude=37.0,
        longitude=126.0,
    )

    new_location = Kinematics.move(
        location=location,
        heading=270,
        ground_speed=250,
        dt=10,
    )

    assert new_location.longitude < location.longitude