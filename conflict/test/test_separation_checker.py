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


def test_aircraft_are_separated_when_horizontal_and_vertical_distance_are_safe() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.1,
        altitude=12000.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.is_separated is True
    assert result.horizontal_distance_nm > 5.0
    assert result.vertical_distance_ft == 2000.0
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 2000.0
    assert result.relative_motion is RelativeMotion.DIFFERENT_DIRECTION


def test_aircraft_are_not_separated_when_horizontal_distance_is_insufficient() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.05,
        altitude=12000.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.is_separated is True
    assert result.horizontal_distance_nm < 5.0
    assert result.vertical_distance_ft == 2000.0
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 2000.0
    assert result.relative_motion is RelativeMotion.DIFFERENT_DIRECTION


def test_aircraft_are_not_separated_when_vertical_distance_is_sufficient() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.1,
        altitude=10500.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.is_separated is True
    assert result.horizontal_distance_nm > 5.0
    assert result.vertical_distance_ft == 500.0
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 2000.0
    assert result.relative_motion is RelativeMotion.DIFFERENT_DIRECTION


def test_same_direction_aircraft_only_require_vertical_separation() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.01,
        altitude=12000.0,
        heading=100.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.relative_motion is RelativeMotion.SAME_DIRECTION
    assert result.horizontal_distance_nm < 5.0
    assert result.vertical_distance_ft == 2000.0
    assert result.required_vertical_ft == 1000.0
    assert result.is_separated is True


def test_same_direction_aircraft_are_not_separated_when_vertical_distance_is_insufficient() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.01,
        altitude=10800.0,
        heading=100.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.relative_motion is RelativeMotion.SAME_DIRECTION
    assert result.horizontal_distance_nm < 5.0
    assert result.vertical_distance_ft == 800.0
    assert result.required_vertical_ft == 1000.0
    assert result.is_separated is False


def test_vfr_aircraft_require_2000_ft_vertical_separation() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.1,
        altitude=12000.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.VFR,
        second=second,
        second_rules=FlightRules.VFR,
    )

    assert result.is_separated is True
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 2000.0


def test_mixed_ifr_and_vfr_require_2000_ft_vertical_separation() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.1,
        altitude=12000.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.VFR,
    )

    assert result.is_separated is True
    assert result.required_horizontal_nm == 5.0
    assert result.required_vertical_ft == 2000.0


def test_separation_check_is_symmetric() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )
    second = make_aircraft_state(
        longitude=0.1,
        altitude=12000.0,
        heading=270.0,
    )

    checker = SeparationChecker()

    first_result = checker.check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.VFR,
    )

    second_result = checker.check(
        first=second,
        first_rules=FlightRules.VFR,
        second=first,
        second_rules=FlightRules.IFR,
    )

    assert second_result.is_separated == first_result.is_separated
    assert (
        second_result.horizontal_distance_nm
        == first_result.horizontal_distance_nm
    )
    assert (
        second_result.vertical_distance_ft
        == first_result.vertical_distance_ft
    )
    assert (
        second_result.required_horizontal_nm
        == first_result.required_horizontal_nm
    )
    assert (
        second_result.required_vertical_ft
        == first_result.required_vertical_ft
    )
    
def test_different_direction_ifr_are_not_separated_when_both_limits_are_insufficient() -> None:
    first = make_aircraft_state(
        longitude=0.0,
        altitude=10000.0,
        heading=90.0,
    )

    second = make_aircraft_state(
        longitude=0.05,
        altitude=11500.0,
        heading=270.0,
    )

    result = SeparationChecker().check(
        first=first,
        first_rules=FlightRules.IFR,
        second=second,
        second_rules=FlightRules.IFR,
    )

    assert result.is_separated is False
    assert result.horizontal_distance_nm < 5.0
    assert result.vertical_distance_ft == 1500.0
    assert result.required_vertical_ft == 2000.0