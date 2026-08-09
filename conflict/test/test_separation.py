import pytest

from conflict.separation import (
    IFR_SEPARATION,
    VFR_SEPARATION,
    SeparationStandard,
    get_separation_standard,
)
from knowledge.flight_rules import FlightRules


def test_vfr_separation_standard() -> None:
    standard = get_separation_standard(
        FlightRules.VFR,
        FlightRules.VFR,
    )

    assert standard == VFR_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_ifr_separation_standard() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
    )

    assert standard == IFR_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 1000.0


def test_vfr_and_ifr_have_different_vertical_separation() -> None:
    vfr = get_separation_standard(
        FlightRules.VFR,
        FlightRules.VFR,
    )

    ifr = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
    )

    assert vfr.horizontal_nm == ifr.horizontal_nm
    assert vfr.vertical_ft > ifr.vertical_ft


def test_separation_standard_is_immutable() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
    )

    with pytest.raises(AttributeError):
        standard.vertical_ft = 2000.0


def test_ifr_aircraft_require_1000_ft_vertical_separation() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
    )

    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 1000.0


def test_vfr_aircraft_require_2000_ft_vertical_separation() -> None:
    standard = get_separation_standard(
        FlightRules.VFR,
        FlightRules.VFR,
    )

    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_mixed_ifr_and_vfr_requires_2000_ft_vertical_separation() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.VFR,
    )

    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 2000.0


def test_mixed_vfr_and_ifr_is_symmetric() -> None:
    first = get_separation_standard(
        FlightRules.IFR,
        FlightRules.VFR,
    )

    second = get_separation_standard(
        FlightRules.VFR,
        FlightRules.IFR,
    )

    assert first == second