from __future__ import annotations

from dataclasses import dataclass

from conflict.relative_motion import RelativeMotion
from knowledge.flight_rules import FlightRules


@dataclass(frozen=True)
class SeparationStandard:
    horizontal_nm: float
    vertical_ft: float


HORIZONTAL_SEPARATION_NM = 5.0

IFR_SAME_DIRECTION_VERTICAL_SEPARATION_FT = 1000.0
VFR_VERTICAL_SEPARATION_FT = 2000.0


IFR_SAME_DIRECTION_SEPARATION = SeparationStandard(
    horizontal_nm=HORIZONTAL_SEPARATION_NM,
    vertical_ft=IFR_SAME_DIRECTION_VERTICAL_SEPARATION_FT,
)

STANDARD_SEPARATION = SeparationStandard(
    horizontal_nm=HORIZONTAL_SEPARATION_NM,
    vertical_ft=VFR_VERTICAL_SEPARATION_FT,
)


def get_separation_standard(
    first_rules: FlightRules,
    second_rules: FlightRules,
    relative_motion: RelativeMotion,
) -> SeparationStandard:
    if (
        first_rules is FlightRules.IFR
        and second_rules is FlightRules.IFR
        and relative_motion is RelativeMotion.SAME_DIRECTION
    ):
        return IFR_SAME_DIRECTION_SEPARATION

    return STANDARD_SEPARATION