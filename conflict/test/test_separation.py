import pytest

from conflict.relative_motion import RelativeMotion
from conflict.separation import (
    HIGH_LEVEL_SEPARATION,
    STANDARD_SEPARATION,
    SeparationRules,
    get_separation_standard,
)
from knowledge.flight_rules import FlightRules


def test_radar_standard_is_5nm_1000ft() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        RelativeMotion.SAME_DIRECTION,
        first_altitude_ft=31000.0,
        second_altitude_ft=32000.0,
    )

    assert standard == STANDARD_SEPARATION
    assert standard.horizontal_nm == 5.0
    assert standard.vertical_ft == 1000.0


def test_direction_does_not_change_vertical_minimum() -> None:
    same = get_separation_standard(
        FlightRules.IFR, FlightRules.IFR, RelativeMotion.SAME_DIRECTION,
    )
    different = get_separation_standard(
        FlightRules.IFR, FlightRules.IFR, RelativeMotion.DIFFERENT_DIRECTION,
    )

    assert same == different
    assert different.vertical_ft == 1000.0


def test_above_fl410_requires_2000ft() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        first_altitude_ft=43000.0,
        second_altitude_ft=41000.0,
    )

    assert standard == HIGH_LEVEL_SEPARATION
    assert standard.vertical_ft == 2000.0


def test_fl410_is_still_rvsm() -> None:
    standard = get_separation_standard(
        FlightRules.IFR,
        FlightRules.IFR,
        first_altitude_ft=41000.0,
        second_altitude_ft=40000.0,
    )

    assert standard.vertical_ft == 1000.0


def test_custom_rule_set() -> None:
    rules = SeparationRules(horizontal_nm=3.0, vertical_ft=1000.0)
    standard = get_separation_standard(
        FlightRules.IFR, FlightRules.VFR, rules=rules,
    )

    assert standard.horizontal_nm == 3.0


def test_separation_standard_is_immutable() -> None:
    standard = get_separation_standard(
        FlightRules.IFR, FlightRules.IFR,
    )

    with pytest.raises(Exception):
        standard.vertical_ft = 2000.0


def test_mixed_rules_are_symmetric() -> None:
    first = get_separation_standard(FlightRules.IFR, FlightRules.VFR)
    second = get_separation_standard(FlightRules.VFR, FlightRules.IFR)

    assert first == second
