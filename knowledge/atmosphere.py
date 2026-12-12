"""
ISA atmosphere helpers for Mach / true airspeed conversion.

No wind model yet: true airspeed = ground speed.
"""

from __future__ import annotations

import math

# Wind aloft model used by the dynamics (written to session log headers).
WIND_MODEL = "NONE"

SEA_LEVEL_SOUND_KT = 661.47
SEA_LEVEL_TEMP_K = 288.15
LAPSE_K_PER_FT = 0.0019812
TROPOPAUSE_FT = 36089.0
TROPOPAUSE_TEMP_K = 216.65
G = 9.80665
KT_TO_MS = 0.514444


def temperature_k(altitude_ft: float) -> float:
    altitude_ft = max(0.0, altitude_ft)
    if altitude_ft >= TROPOPAUSE_FT:
        return TROPOPAUSE_TEMP_K
    return SEA_LEVEL_TEMP_K - LAPSE_K_PER_FT * altitude_ft


def speed_of_sound_kt(altitude_ft: float) -> float:
    return SEA_LEVEL_SOUND_KT * math.sqrt(temperature_k(altitude_ft) / SEA_LEVEL_TEMP_K)


def mach_to_kt(mach: float, altitude_ft: float) -> float:
    return mach * speed_of_sound_kt(altitude_ft)


def kt_to_mach(speed_kt: float, altitude_ft: float) -> float:
    return speed_kt / speed_of_sound_kt(altitude_ft)


def turn_rate_dps(speed_kt: float, bank_deg: float) -> float:
    """
    Rate of a level coordinated turn: omega = g tan(bank) / V.
    """

    v = max(speed_kt, 60.0) * KT_TO_MS
    return math.degrees(G * math.tan(math.radians(bank_deg)) / v)
