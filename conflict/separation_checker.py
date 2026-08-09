from __future__ import annotations

from dataclasses import dataclass

from conflict.distance import horizontal_distance_nm
from conflict.relative_motion import (
    RelativeMotion,
    classify_relative_motion,
)
from conflict.separation import get_separation_standard
from conflict.vertical_distance import vertical_distance_ft
from knowledge.aircraft_state import AircraftState
from knowledge.flight_rules import FlightRules


@dataclass(frozen=True)
class SeparationResult:
    is_separated: bool
    horizontal_distance_nm: float
    vertical_distance_ft: float
    required_horizontal_nm: float
    required_vertical_ft: float
    relative_motion: RelativeMotion
    

class SeparationChecker:
    """
    Checks whether two aircraft satisfy the required
    separation standard.
    """

    def check(
        self,
        *,
        first: AircraftState,
        first_rules: FlightRules,
        second: AircraftState,
        second_rules: FlightRules,
    ) -> SeparationResult:
        standard = get_separation_standard(
            first_rules,
            second_rules,
        )

        horizontal_distance = horizontal_distance_nm(
            first.location,
            second.location,
        )

        vertical_distance = vertical_distance_ft(
            first.location,
            second.location,
        )

        relative_motion = classify_relative_motion(
            first_heading=first.heading,
            second_heading=second.heading,
        )

        vertical_separated = (
            vertical_distance >= standard.vertical_ft
        )

        if relative_motion is RelativeMotion.SAME_DIRECTION:
            is_separated = vertical_separated
        else:
            horizontal_separated = (
                horizontal_distance >= standard.horizontal_nm
            )

            is_separated = (
                horizontal_separated
                and vertical_separated
            )

        return SeparationResult(
            is_separated=is_separated,
            horizontal_distance_nm=horizontal_distance,
            vertical_distance_ft=vertical_distance,
            required_horizontal_nm=standard.horizontal_nm,
            required_vertical_ft=standard.vertical_ft,
            relative_motion=relative_motion,
        )