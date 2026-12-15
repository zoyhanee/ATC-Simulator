"""
The agent's observation built from the core's messages only (phase 0-5a).

`RuleBasedWAO.decide` reads a `runtime.observation.Observation`: the
perceived states, data blocks, MOA board and STCA alerts, keyed by
flight id. The core keys them by its own flight ids; an agent outside
the core has none, so `observe` keys every flight by an id made from its
callsign (`flight_id`) and keeps the way back (`AgentObservation.callsigns`):

* a flight is a system track with a callsign that has a flight strip
  (the core's observation takes a track of a flight the core knows; a
  strip is a flight the core manages, an owner's: the same flights for
  the agents, which act on owned flights only);
* its perceived state: position, level, heading and speeds from the
  system track, the cleared values and fuel from the strip (what the
  core's RADAR_NET observation takes from its flight data);
* its data block: the strip's fields under operations.TrackInfo's names;
* the MOA board: `operations.moa_board.MOAStatus` from each `MoaState`;
* the alerts: each STCA alert's pair (held ones too, as the core's
  `last_predictions`), in the order the core raised them.

What differs from the core's own observation: the strip's fuel is in
whole minutes (the strip changes once a minute), the core's is exact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from uuid import NAMESPACE_URL, UUID, uuid5

from bus import v1
from console.flight import NAV, cleared_of, info_of
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from operations.moa_board import MOAStatus
from runtime.observation import Observation

MODEL = "RADAR_NET"              # a session that names none


def flight_id(callsign: str) -> UUID:
    """The id the agent gives the flight of a callsign (the same in every session and process)."""
    return uuid5(NAMESPACE_URL, f"atc-flight:{callsign}")


@dataclass(frozen=True, slots=True)
class AgentTrack:
    """A flight's data block from its strip, under operations.TrackInfo's names (those the agents read)."""

    callsign: str
    category: str
    aircraft_type: str
    formation_size: int
    nav_mode: str
    fuel_minutes: float | None
    owner: str | None
    offered_to: str | None
    identity: str
    sortie_kind: str | None
    sortie_status: str | None
    planned_moa: str | None
    assigned_moa: str | None
    base_id: str | None
    destination_base: str | None
    next_position: str | None
    mission_duration_s: float | None
    cdcm_responsible: str | None
    commit_target: str | None


@dataclass(frozen=True, slots=True)
class AgentAlert:
    """An STCA alert as the agents read conflict.prediction.PredictedConflict."""

    first_aircraft_id: UUID
    second_aircraft_id: UUID
    time_to_los_s: float
    cpa_distance_nm: float
    vertical_at_cpa_ft: float


@dataclass(slots=True)
class AgentObservation:
    observation: Observation
    callsigns: dict[UUID, str] = field(default_factory=dict)

    def callsign_of(self, aircraft_id: UUID) -> str:
        return self.callsigns[aircraft_id]


def track_of(strip: v1.FlightStrip) -> AgentTrack:
    info = info_of(strip)
    sortie = strip.kind != v1.FlightKind.KIND_CIVIL
    return AgentTrack(
        callsign=strip.callsign,
        category="MILITARY" if strip.category == v1.Category.CAT_MILITARY else "CIVIL",
        aircraft_type=strip.aircraft_type,
        formation_size=strip.formation_size,
        nav_mode=NAV.get(strip.nav_mode, "LNAV"),
        fuel_minutes=strip.fuel_minutes,
        owner=info.owner,
        offered_to=info.offered_to,
        identity=info.identity,
        sortie_kind=info.sortie_kind,
        sortie_status=info.sortie_status,
        planned_moa=info.planned_moa,
        assigned_moa=info.assigned_moa,
        base_id=strip.base_id if sortie else None,
        destination_base=info.destination_base,
        next_position=info.next_position,
        mission_duration_s=info.mission_duration_s,
        cdcm_responsible=info.cdcm_responsible,
        commit_target=info.commit_target,
    )


def state_of(track, strip: v1.FlightStrip) -> AircraftState:
    cleared = cleared_of(strip)
    return AircraftState(
        location=Location(track.latitude, track.longitude, track.altitude_ft),
        heading=track.heading_deg,
        ground_speed=track.ground_speed_kt,
        vertical_speed=track.vertical_speed_fpm,
        target_heading=cleared.heading,
        target_altitude=cleared.altitude,
        target_speed=cleared.speed_kt,
        target_mach=cleared.mach,
        cruise_speed=cleared.cruise_speed,
        turn_direction=cleared.turn_direction,
        fuel_minutes=strip.fuel_minutes,
    )


def moa_status(state: v1.MoaState) -> MOAStatus:
    return MOAStatus(
        moa_id=state.moa_id, active=bool(state.active), occupant=state.occupant,
        expected_release_time=state.expected_release_s, reserved_by=list(state.reserved_by),
    )


def observe(picture, position: str | None) -> AgentObservation:
    """The observation of `position` from the picture's latest messages (console.picture.ConsolePicture)."""

    states: dict[UUID, AircraftState] = {}
    tracks: dict[UUID, AgentTrack] = {}
    quality: dict[UUID, SimpleNamespace] = {}
    callsigns: dict[UUID, str] = {}
    for track in picture.tracks.values():           # the core's order (its tracker's)
        callsign = track.callsign
        if not callsign:
            continue                                  # no flight the core knows
        strip = picture.strip_of(callsign)
        aircraft_id = flight_id(callsign)
        callsigns[aircraft_id] = callsign
        if strip is None:
            continue
        states[aircraft_id] = state_of(track, strip)
        tracks[aircraft_id] = track_of(strip)
        quality[aircraft_id] = SimpleNamespace(velocity_known=track.velocity_known)
    alerts = [
        AgentAlert(flight_id(alert.first), flight_id(alert.second), alert.time_to_los_s,
                   alert.cpa_distance_nm, alert.vertical_at_cpa_ft)
        for alert in picture.alerts.values()
    ]
    observation = Observation(
        tick=picture.tick,
        aircraft_states=states,
        time=picture.time_s,
        position=position,
        tracks=tracks,
        moa_status={moa_id: moa_status(state) for moa_id, state in picture.moas.items()},
        alerts=alerts,
        observer=position,
        quality=quality,
        model=(picture.session.observation_model if picture.session is not None else "") or MODEL,
    )
    return AgentObservation(observation, callsigns)
