"""
Simplified aircraft performance model.

The values below are PLACEHOLDER figures chosen to give realistic
behaviour for transit control (climb rates, turn rates, transit
speeds, endurance). They are NOT official performance data and
must be calibrated with operator/SME data before training use.

Speeds are treated as ground speed (no wind model yet).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AircraftPerformance:
    type_code: str
    min_speed_kt: float
    cruise_speed_kt: float
    max_speed_kt: float
    climb_rate_fpm: float
    descent_rate_fpm: float
    turn_rate_dps: float
    acceleration_kt_s: float
    endurance_min: float
    service_ceiling_ft: float
    is_military: bool = False


PERFORMANCE_TABLE: dict[str, AircraftPerformance] = {
    "KF16": AircraftPerformance(
        "KF16", 200.0, 450.0, 600.0, 8000.0, 6000.0, 4.0, 5.0, 90.0, 50000.0, True,
    ),
    "F15K": AircraftPerformance(
        "F15K", 200.0, 460.0, 600.0, 8000.0, 6000.0, 4.0, 5.0, 120.0, 60000.0, True,
    ),
    "FA50": AircraftPerformance(
        "FA50", 180.0, 420.0, 550.0, 6000.0, 5000.0, 4.0, 4.0, 80.0, 48000.0, True,
    ),
    "F35A": AircraftPerformance(
        "F35A", 200.0, 450.0, 600.0, 7000.0, 6000.0, 4.0, 4.0, 100.0, 50000.0, True,
    ),
    "A320": AircraftPerformance(
        "A320", 210.0, 450.0, 490.0, 2000.0, 2500.0, 3.0, 1.0, 300.0, 39000.0,
    ),
    "B738": AircraftPerformance(
        "B738", 210.0, 450.0, 490.0, 2000.0, 2500.0, 3.0, 1.0, 300.0, 41000.0,
    ),
    "B77W": AircraftPerformance(
        "B77W", 220.0, 480.0, 510.0, 1800.0, 2500.0, 3.0, 1.0, 600.0, 43000.0,
    ),
}

DEFAULT_PERFORMANCE = PERFORMANCE_TABLE["A320"]


def get_performance(type_code: str | None) -> AircraftPerformance:
    """
    Return the performance entry for a type, falling back to the
    default airliner model.
    """

    if not type_code:
        return DEFAULT_PERFORMANCE

    return PERFORMANCE_TABLE.get(type_code.upper(), DEFAULT_PERFORMANCE)
