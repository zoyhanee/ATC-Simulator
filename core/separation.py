"""
Separation minima (operational core: STCA; the simulator's loss-of-separation
evaluation uses the same rules through conflict.separation).

Radar separation applied by MCRC/ACC in the en-route environment:

* horizontal : 5 NM
* vertical   : 1 000 ft up to and including FL410 (RVSM stratum
               FL290-FL410 within the Incheon FIR),
               2 000 ft above FL410.

Direction of flight does NOT change the vertical minimum; direction
only determines the cruising level (semicircular rule), which is an
altitude assignment rule, not a separation rule.

All values are configurable through SeparationRules so that unit or
airspace specific rule sets (e.g. military rules) can be loaded.
"""

from __future__ import annotations

from dataclasses import dataclass

from knowledge.flight_rules import FlightRules


@dataclass(frozen=True)
class SeparationStandard:
    horizontal_nm: float
    vertical_ft: float


@dataclass(frozen=True)
class SeparationRules:
    horizontal_nm: float = 5.0
    vertical_ft: float = 1000.0
    vertical_above_ceiling_ft: float = 2000.0
    rvsm_ceiling_ft: float = 41000.0


DEFAULT_RULES = SeparationRules()

HORIZONTAL_SEPARATION_NM = DEFAULT_RULES.horizontal_nm

STANDARD_SEPARATION = SeparationStandard(
    horizontal_nm=DEFAULT_RULES.horizontal_nm,
    vertical_ft=DEFAULT_RULES.vertical_ft,
)

HIGH_LEVEL_SEPARATION = SeparationStandard(
    horizontal_nm=DEFAULT_RULES.horizontal_nm,
    vertical_ft=DEFAULT_RULES.vertical_above_ceiling_ft,
)


def get_separation_standard(
    first_rules: FlightRules,
    second_rules: FlightRules,
    relative_motion: object | None = None,
    *,
    first_altitude_ft: float = 0.0,
    second_altitude_ft: float = 0.0,
    rules: SeparationRules = DEFAULT_RULES,
) -> SeparationStandard:
    """
    Return the applicable separation minima for a pair.

    `first_rules`, `second_rules` and `relative_motion` are accepted
    for future rule sets but do not change the radar minima.
    """

    if max(first_altitude_ft, second_altitude_ft) > rules.rvsm_ceiling_ft:
        return SeparationStandard(
            horizontal_nm=rules.horizontal_nm,
            vertical_ft=rules.vertical_above_ceiling_ft,
        )

    return SeparationStandard(
        horizontal_nm=rules.horizontal_nm,
        vertical_ft=rules.vertical_ft,
    )
