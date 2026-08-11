import pytest

from conflict.relative_motion import RelativeMotion
from conflict.separation import (
    IFR_SAME_DIRECTION_SEPARATION,
    STANDARD_SEPARATION,
    get_separation_standard,
)
from knowledge.flight_rules import FlightRules


def test_vfr_separation_standard() -> None:
    standard = get_separation_standard(
        FlightRules.VFR,
        FlightRules.VFR,
        RelativeMotion.SAME_DIRECTION,
    )

    assert standard == STANDARD_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_ifr_same_direction_separation_standard() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.SAME_DIRECTION,
    )

    assert standard == IFR_SAME_DIRECTION_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 1000.0


def test_ifr_different_direction_requires_2000_ft() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.DIFFERENT_DIRECTION,
    )

    assert standard == STANDARD_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_ifr_same_direction_requires_less_vertical_separation() -> None:
    same_direction = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.SAME_DIRECTION,
    )

    different_direction = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.DIFFERENT_DIRECTION,
    )

    assert same_direction.horizontal_nm == 5.0
    assert different_direction.horizontal_nm == 5.0

    assert same_direction.vertical_ft == 1000.0
    assert different_direction.vertical_ft == 2000.0


def test_separation_standard_is_immutable() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.SAME_DIRECTION,
    )

    with pytest.raises(AttributeError):
        standard.vertical_ft = 2000.0


def test_vfr_aircraft_require_2000_ft_vertical_separation() -> None:
    standard = get_separation_standard(
        FlightRules.VFR,
        FlightRules.VFR,
        RelativeMotion.SAME_DIRECTION,
    )

    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_mixed_ifr_and_vfr_requires_2000_ft_vertical_separation() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.VFR,
        RelativeMotion.SAME_DIRECTION,
    )

    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_mixed_vfr_and_ifr_is_symmetric() -> None:
    first = get_separation_standard(
        FlightRules.IFR,
        FlightRules.VFR,
        RelativeMotion.SAME_DIRECTION,
    )

    second = get_separation_standard(
        FlightRules.VFR,
        FlightRules.IFR,
        RelativeMotion.SAME_DIRECTION,
    )

    assert first == second