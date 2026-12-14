"""
A flight as the console shows it: its system track and its flight strip
(phase 0-4b2, docs/architecture/21_phase0_engine_split.md section 14.3).

The right-hand panels (selected track, command window, MOA reassign
menu) and the clearance composer read a `ConsoleFlight`, not the
simulated aircraft. Everything comes from the core's messages kept in
`console.picture`: position, level, heading and speed from the system
track; owner, hand-off, sortie, cleared values and fuel from the strip;
the type's performance from the static performance table (the strip's
type). `id` is the core's flight id, used only to send commands until
they go as ControlInput by callsign (0-4c).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bus import v1
from knowledge.aircraft_performance import AircraftPerformance, get_performance
from knowledge.location import Location

NAV = {v1.NavMode.NAV_LNAV: "LNAV", v1.NavMode.NAV_HEADING: "HEADING", v1.NavMode.NAV_HOLD: "HOLD"}
TURN = {v1.TurnDirection.TURN_LEFT: "L", v1.TurnDirection.TURN_RIGHT: "R"}
SORTIE_KIND = {v1.FlightKind.KIND_MOA: "MOA", v1.FlightKind.KIND_TEST: "TEST", v1.FlightKind.KIND_TRANSIT: "TRANSIT"}
SORTIE_STATUS = {
    v1.FlightStatus.FS_SCHEDULED: "SCHEDULED",
    v1.FlightStatus.FS_DEPARTURE: "DEPARTURE",
    v1.FlightStatus.FS_WAO: "WAO",
    v1.FlightStatus.FS_WEAPONS_CONTROL: "WEAPONS_CONTROL",
    v1.FlightStatus.FS_HANDED_OFF: "HANDED_OFF",
    v1.FlightStatus.FS_COMPLETE: "COMPLETE",
}


@dataclass(frozen=True, slots=True)
class FlightState:
    """
    What the console sees of a flight: its system track (position,
    level, heading, speed) with the cleared values of its strip.
    """

    location: Location
    heading: float
    ground_speed: float
    vertical_speed: float
    velocity_known: bool              # False: heading / speed not estimated yet (0 kt means "not known")
    target_heading: float | None      # cleared heading
    turn_direction: str | None        # "L" / "R" / None
    target_altitude: float | None     # cleared level
    target_speed: float | None        # cleared speed (kt)
    target_mach: float | None         # cleared Mach
    cruise_speed: bool                # cleared to resume normal speed
    fuel_minutes: float | None        # pilot's report (strip)


@dataclass(frozen=True, slots=True)
class FlightInfo:
    """The strip's flight data, under the names the panels use (operations.TrackInfo's)."""

    owner: str | None
    offered_to: str | None
    identity: str
    sortie_kind: str | None           # MOA / TEST / TRANSIT, None for a civil flight
    sortie_status: str | None
    planned_moa: str | None
    assigned_moa: str | None
    destination_base: str | None
    next_position: str | None
    mission_duration_s: float | None
    cdcm_responsible: str | None
    commit_target: str | None
    origin: str | None
    destination: str | None


@dataclass(frozen=True, slots=True)
class Cleared:
    """The strip's cleared values (core flight data, not the aircraft's own targets)."""

    heading: float | None
    turn_direction: str | None        # "L" / "R" / None
    altitude: float | None
    speed_kt: float | None
    mach: float | None
    cruise_speed: bool


def cleared_of(strip: v1.FlightStrip) -> Cleared:
    cleared = strip.cleared
    return Cleared(
        heading=cleared.heading_deg, turn_direction=TURN.get(cleared.turn_direction), altitude=cleared.altitude_ft,
        speed_kt=cleared.speed_kt, mach=cleared.mach, cruise_speed=bool(cleared.cruise_speed),
    )


def info_of(strip: v1.FlightStrip) -> FlightInfo:
    sortie = strip.kind != v1.FlightKind.KIND_CIVIL
    return FlightInfo(
        owner=strip.owner or None,
        offered_to=strip.offered_to,
        identity=strip.identity,
        sortie_kind=SORTIE_KIND.get(strip.kind) if sortie else None,
        sortie_status=SORTIE_STATUS.get(strip.status) if sortie else None,
        planned_moa=(strip.planned_moa or None) if sortie else None,
        assigned_moa=(strip.assigned_moa or None) if sortie else None,
        destination_base=strip.destination_base if sortie else None,
        next_position=strip.next_position if sortie else None,
        mission_duration_s=strip.mission_duration_s if sortie else None,
        cdcm_responsible=strip.cdcm_responsible if sortie else None,
        commit_target=strip.commit_target,
        origin=strip.origin or None,
        destination=strip.destination or None,
    )


def state_of(track, strip: v1.FlightStrip) -> FlightState:
    cleared = cleared_of(strip)
    return FlightState(
        location=Location(track.latitude, track.longitude, track.altitude_ft),
        heading=track.heading_deg,
        ground_speed=track.ground_speed_kt,
        vertical_speed=track.vertical_speed_fpm,
        velocity_known=track.velocity_known,
        target_heading=cleared.heading,
        turn_direction=cleared.turn_direction,
        target_altitude=cleared.altitude,
        target_speed=cleared.speed_kt,
        target_mach=cleared.mach,
        cruise_speed=cleared.cruise_speed,
        fuel_minutes=strip.fuel_minutes,
    )


@dataclass(frozen=True, slots=True)
class ConsoleFlight:
    """A flight of the picture: its strip and, while it has one, its system track."""

    id: Any                           # the core's flight id (commands, until 0-4c)
    strip: v1.FlightStrip
    track: Any                        # console.picture.ConsoleTrack, None: no radar contact
    performance: AircraftPerformance
    info: FlightInfo
    cleared: Cleared
    state: FlightState | None         # None: no system track

    @property
    def callsign(self) -> str:
        return self.strip.callsign

    @property
    def formation_size(self) -> int:
        return self.strip.formation_size

    @property
    def aircraft_type(self) -> str:
        return self.strip.aircraft_type

    @property
    def category(self) -> str:
        return "MILITARY" if self.strip.category == v1.Category.CAT_MILITARY else "CIVIL"

    @property
    def nav_mode(self) -> str:
        return NAV.get(self.strip.nav_mode, "LNAV")

    @property
    def name(self) -> str:
        return self.callsign + (f" x{self.formation_size}" if self.formation_size > 1 else "")

    @property
    def can_resume(self) -> bool:
        """Off its route (vectored or holding): a resume own navigation makes sense."""
        return self.strip.nav_mode != v1.NavMode.NAV_LNAV


def console_flight(picture, callsign: str | None, flight_id) -> ConsoleFlight | None:
    """The flight of a callsign in the picture (None without a strip or a flight id)."""

    if not callsign or flight_id is None:
        return None
    strip = picture.strip_of(callsign)
    if strip is None:
        return None
    track = picture.track_of(callsign)
    return ConsoleFlight(
        id=flight_id,
        strip=strip,
        track=track,
        performance=get_performance(strip.aircraft_type or None),
        info=info_of(strip),
        cleared=cleared_of(strip),
        state=state_of(track, strip) if track is not None else None,
    )


def moa_free_at(state: v1.MoaState, callsign: str, now: float) -> float:
    """Earliest time `callsign` can enter a MOA of the board (MoaState)."""
    if state.occupant is None or state.occupant == callsign:
        return now
    if state.expected_release_s is None:
        return float("inf")
    return max(now, state.expected_release_s)


def moa_reserved_by_other(state: v1.MoaState, callsign: str) -> bool:
    return any(other != callsign for other in state.reserved_by)
