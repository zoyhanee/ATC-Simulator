"""
CDCM (Create / Delete Command Mission): mission symbol of a sortie.

When a sortie gets airborne, the WAO responsible for its base changes
its symbol from F (friend) to

    I   divert-capable: enough endurance to be diverted to a real
        situation; a Commit (tasking against a target track) can be
        put on it
    A   returns to base on endurance after its mission (no divert)

so the divert-capable assets are seen at a glance.

Assessment (ASSUMPTION - planning values, adjust to unit practice):

    margin = endurance remaining
             - (to the MOA entry at cruise + remaining mission
                + MOA -> home base at cruise + reserve)
    I if margin >= DIVERT_MARGIN_MIN, otherwise A.

Transit sorties (KT-1 VFR returns: RTB) and test flights are A.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.aircraft_performance import get_performance
from knowledge.geodesy import distance_nm
from knowledge.location import Location

CDCM_CODES = ("I", "A")
RESERVE_MIN = 15.0          # landing reserve (ASSUMPTION)
DIVERT_MARGIN_MIN = 15.0    # margin needed to be divert-capable (ASSUMPTION)
CDCM_DUE_S = 180.0          # trainee CDCM due after airborne
CDCM_GRACE_S = 90.0         # no late penalty within this time
SIM_CDCM_DELAY_S = 60.0     # simulated WAOs do their CDCM after this


@dataclass(frozen=True, slots=True)
class DivertAssessment:
    code: str
    margin_min: float | None
    reason: str
    breakdown: dict = field(default_factory=dict)


def assess(
    *,
    kind: str,
    aircraft_type: str,
    fuel_min: float | None,
    location: Location,
    moa_entry: Location | None,
    mission_remaining_s: float,
    home: Location | None,
) -> DivertAssessment:
    if kind == "TRANSIT":
        return DivertAssessment("A", None, "RTB (VFR return)")
    if kind == "TEST":
        return DivertAssessment("A", None, "test flight")
    if fuel_min is None or moa_entry is None or home is None:
        return DivertAssessment("A", None, "no endurance data")
    speed = max(get_performance(aircraft_type).cruise_speed_kt, 150.0)
    to_moa = distance_nm(location, moa_entry) / speed * 60.0
    mission = max(0.0, mission_remaining_s) / 60.0
    rtb = distance_nm(moa_entry, home) / speed * 60.0
    needed = to_moa + mission + rtb + RESERVE_MIN
    margin = fuel_min - needed
    code = "I" if margin >= DIVERT_MARGIN_MIN else "A"
    breakdown = {
        "fuel_min": round(fuel_min, 1), "to_moa_min": round(to_moa, 1), "mission_min": round(mission, 1),
        "rtb_min": round(rtb, 1), "reserve_min": RESERVE_MIN,
    }
    reason = (f"margin {margin:.0f} min (fuel {fuel_min:.0f} - MOA {to_moa:.0f} - mission {mission:.0f}"
              f" - RTB {rtb:.0f} - reserve {RESERVE_MIN:.0f})")
    return DivertAssessment(code, round(margin, 1), reason, breakdown)


def assess_sortie(operations, sortie, aircraft, now: float) -> DivertAssessment:
    """Assessment of an airborne sortie from a simulated aircraft's state (truth bridge T13, no report)."""
    return assess_reported(operations, sortie, aircraft.state.fuel_minutes, aircraft.state.location, now)


def assess_reported(operations, sortie, fuel_min: float | None, location: Location, now: float) -> DivertAssessment:
    """
    Assessment from what the core was told when the flight started: the
    pilot's fuel report and the position the activating position reported.
    """
    airspace = operations.airspace
    moa = airspace.moas.get(sortie.assigned_moa)
    base = airspace.bases.get(sortie.base_id)
    if sortie.initial_moa_occupant and sortie.occupant_release_time is not None:
        remaining = sortie.occupant_release_time - now
    else:
        remaining = sortie.mission_duration_s
    return assess(
        kind=sortie.kind, aircraft_type=sortie.aircraft_type, fuel_min=fuel_min,
        location=location, moa_entry=moa.entry.location if moa else None,
        mission_remaining_s=remaining, home=base.location if base else None,
    )
