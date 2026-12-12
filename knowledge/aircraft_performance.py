"""
Simplified aircraft performance model.

The values below are PLACEHOLDER figures chosen to give realistic
behaviour for transit control (climb rates, turn rates, transit
speeds, endurance). They are NOT official performance data and
must be calibrated with operator/SME data before training use.

Speeds are treated as ground speed (no wind model yet).

Military aircraft turn at a fixed bank angle (fighters 60 deg, KT-1
30 deg): turn rate = g tan(bank) / V (about 4.2 deg/s at 450 kt,
3.2 deg/s at 600 kt). Fighters keep their cruise Mach (0.85 - 0.9,
about 500 - 560 kt TAS at transit levels) unless a speed is assigned.
"""

from __future__ import annotations

from dataclasses import dataclass

# Fidelity of PERFORMANCE_TABLE, written to session log headers so that
# dataset tools do not mistake simulated tracks for real behaviour.
# Change to "CALIBRATED" only after SME / operator data review.
MODEL_STATUS = "PLACEHOLDER"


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
    # Turn at this bank angle (None: fixed turn_rate_dps)
    bank_angle_deg: float | None = None
    # Normal cruise Mach (None: cruise_speed_kt)
    cruise_mach: float | None = None

    def cruise_speed_at(self, altitude_ft: float) -> float:
        """Normal cruise speed (kt TAS) at an altitude."""
        if self.cruise_mach is None:
            return self.cruise_speed_kt
        from knowledge.atmosphere import mach_to_kt

        return min(self.max_speed_kt, max(self.min_speed_kt, mach_to_kt(self.cruise_mach, altitude_ft)))

    def turn_rate_at(self, speed_kt: float) -> float:
        if self.bank_angle_deg is None:
            return self.turn_rate_dps
        from knowledge.atmosphere import turn_rate_dps

        return min(self.turn_rate_dps, turn_rate_dps(speed_kt, self.bank_angle_deg))


PERFORMANCE_TABLE: dict[str, AircraftPerformance] = {
    # turn_rate_dps of military types: cap of the bank-angle turn
    "KF16": AircraftPerformance(
        "KF16", 200.0, 520.0, 700.0, 8000.0, 6000.0, 12.0, 5.0, 90.0, 50000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.87,
    ),
    "F15K": AircraftPerformance(
        "F15K", 200.0, 530.0, 720.0, 8000.0, 6000.0, 12.0, 5.0, 120.0, 60000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.88,
    ),
    "FA50": AircraftPerformance(
        "FA50", 180.0, 500.0, 650.0, 6000.0, 5000.0, 12.0, 4.0, 80.0, 48000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.85,
    ),
    # F-5E/F Tiger II (Suwon); cruise Mach ASSUMED 0.85
    "F5E": AircraftPerformance(
        "F5E", 180.0, 500.0, 620.0, 7000.0, 6000.0, 12.0, 4.0, 70.0, 50000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.85,
    ),
    "F5F": AircraftPerformance(
        "F5F", 180.0, 500.0, 620.0, 7000.0, 6000.0, 12.0, 4.0, 70.0, 50000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.85,
    ),
    # KT-1 basic trainer (VFR returns from deployments; placeholder values)
    "KT1": AircraftPerformance(
        "KT1", 90.0, 200.0, 280.0, 2500.0, 2000.0, 8.0, 2.0, 180.0, 25000.0, True,
        bank_angle_deg=30.0,
    ),
    "F35A": AircraftPerformance(
        "F35A", 200.0, 520.0, 690.0, 7000.0, 6000.0, 12.0, 4.0, 100.0, 50000.0, True,
        bank_angle_deg=60.0, cruise_mach=0.87,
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
