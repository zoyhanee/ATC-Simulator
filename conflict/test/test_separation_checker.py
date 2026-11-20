from conflict.relative_motion import RelativeMotion
from conflict.separation_checker import SeparationChecker
from knowledge.aircraft_state import AircraftState
from knowledge.flight_rules import FlightRules
from knowledge.location import Location


def make_aircraft_state(
    *,
    latitude: float = 0.0,
    longitude: float = 0.0,
    altitude: float = 10000.0,
    heading: float = 90.0,
) -> AircraftState:
    return AircraftState(
        location=Location(
            latitude=latitude,
            longitude=longitude,
            altitude=altitude,
        ),
        heading=heading,
    )


def check(first, second, first_rules=FlightRules.IFR, second_rules=FlightRules.IFR):
    return SeparationChecker().check(
        first=first,
        first_rules=first_rules,
        second=second,
        second_rules=second_rules,
    )


def test_separated_when_horizontal_and_vertical_are_safe() -> None:
    # 0.1 deg longitude at the equator ~ 6 NM
    result = check(
        make_aircraft_state(longitude=0.0, altitude=10000.0, heading=90.0),
        make_aircraft_state(longitude=0.1, altitude=12000.0, heading=270.0),
    )

    assert result.is_separated is True
    assert result.horizontal_distance_nm > 5.0
    assert result.vertical_distance_ft == 2000.0
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 1000.0
    assert result.relative_motion is RelativeMotion.DIFFERENT_DIRECTION


def test_separated_vertically_with_1000ft_regardless_of_direction() -> None:
    result = check(
        make_aircraft_state(longitude=0.0, altitude=10000.0, heading=90.0),
        make_aircraft_state(longitude=0.01, altitude=11000.0, heading=270.0),
    )

    assert result.horizontal_distance_nm < 5.0
    assert result.is_separated is True


def test_not_separated_when_both_minima_infringed() -> None:
    result = check(
        make_aircraft_state(longitude=0.0, altitude=10000.0, heading=90.0),
        make_aircraft_state(longitude=0.05, altitude=10500.0, heading=90.0),
    )

    assert result.is_separated is False
    assert result.relative_motion is RelativeMotion.SAME_DIRECTION


def test_separated_horizontally_at_same_level() -> None:
    result = check(
        make_aircraft_state(longitude=0.0, altitude=10000.0),
        make_aircraft_state(longitude=0.1, altitude=10000.0),
    )

    assert result.is_separated is True


def test_above_fl410_requires_2000ft() -> None:
    result = check(
        make_aircraft_state(longitude=0.0, altitude=42000.0),
        make_aircraft_state(longitude=0.01, altitude=43000.0),
    )

    assert result.required_vertical_ft == 2000.0
    assert result.is_separated is False


def test_vfr_and_ifr_use_same_radar_minima() -> None:
    result = check(
        make_aircraft_state(longitude=0.0, altitude=10000.0),
        make_aircraft_state(longitude=0.01, altitude=11000.0),
        FlightRules.IFR,
        FlightRules.VFR,
    )

    assert result.required_vertical_ft == 1000.0
    assert result.is_separated is True


def test_separation_check_is_symmetric() -> None:
    first = make_aircraft_state(longitude=0.0, altitude=10000.0, heading=90.0)
    second = make_aircraft_state(longitude=0.05, altitude=10500.0, heading=270.0)

    forward = check(first, second)
    backward = check(second, first)

    assert forward.is_separated == backward.is_separated
    assert forward.horizontal_distance_nm == backward.horizontal_distance_nm
    assert forward.vertical_distance_ft == backward.vertical_distance_ft
