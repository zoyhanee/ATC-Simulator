from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from uuid import UUID

from commands.altitude_command import AltitudeCommand
from commands.base_command import BaseCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand,
    OfferHandoffCommand,
    ReassignMOACommand,
)
from commands.identity_command import SetIdentityCommand
from commands.navigation_commands import DirectToCommand, HoldCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from controller.base_controller import BaseController
from knowledge.aircraft_performance import get_performance
from knowledge.geodesy import distance_nm, initial_bearing_deg
from operations.airspace import MOA, Airspace
from operations.cdcm import DIVERT_MARGIN_MIN, assess
from knowledge.waypoint import Waypoint
from operations.data.korea_mcrc import sector_margin_nm, transit_altitude, vfr_altitude
from runtime.decision import Candidate, Decision, summarize
from runtime.observation import Observation


@dataclass
class _Memory:
    moa_id: str | None = None
    hold_started: float | None = None
    transit_altitude: float | None = None
    resolved_pairs: set = field(default_factory=set)
    closest_nm: float | None = None


class RuleBasedWAO(BaseController):
    """
    Rule-based Weapons Assignment Officer (baseline agent).

    SOP encoded
    -----------
    1. Accept hand-offs offered by base departure controllers.
    2. Clear the sortie direct to its assigned MOA entry point,
       climb to transit altitude (MOA floor + 2 000 ft, min 14 000 ft) and
       normal cruise speed (cruise Mach).
    3. Estimate the wait on arrival:
           wait = MOA free time - (now + ETA)
       (time already spent holding counts toward the wait)
       * wait > 10 min (configurable) -> reassign to the nearest
         available MOA (active, not reserved by another sortie,
         free on arrival). No approval needed.
       * 0 < wait <= 10 min -> hold at the MOA holding fix.
       * MOA free -> offer the hand-off to the MOA's weapons
         controller when within the hand-off radius.
       The wait and the re-assignment wait until the radar track has a
       speed estimate (a new track reports 0 kt until then).
    4. Predicted conflict (STCA) with a track not separated
       vertically -> climb/descend 2 000 ft away from it.
    5. Test flights (52nd test group): as 2./3. to the test area, never
       reassigned (one test area); the area takes them at the entry.
    6. Transit flights (KT-1 VFR returns): direct to the destination
       base at the VFR level, then hand off along the chain - to the
       next WAO when entering its sector, to the approach within
       25 NM of the destination.

    Distances in NM, times in seconds, altitudes in feet.
    """

    def __init__(
        self,
        airspace: Airspace,
        position: str = "WAO1",
        *,
        wait_threshold_s: float = 600.0,
        handoff_radius_nm: float = 15.0,
        hold_radius_nm: float = 20.0,
        transit_above_floor_ft: float = 2000.0,
        holding_speed_kt: float = 300.0,
        enabled: bool = True,
        resolve_conflicts: bool = True,
    ) -> None:
        super().__init__(enabled=enabled)
        self.airspace = airspace
        self.position = position
        self.wait_threshold_s = wait_threshold_s
        self.handoff_radius_nm = handoff_radius_nm
        self.hold_radius_nm = hold_radius_nm
        self.transit_above_floor_ft = transit_above_floor_ft
        self.holding_speed_kt = holding_speed_kt
        # False: no SEPARATION decisions (open-loop runs, in which
        # predicted conflicts play out and can label conflict probes)
        self.resolve_conflicts = resolve_conflicts
        self._memory: dict[str, _Memory] = {}
        self._pending = None
        # Last decision rationale per callsign (shown in the UI / logs)
        self.rationale: dict[str, str] = {}

    def reset(self) -> None:
        self._memory.clear()
        self.rationale.clear()
        self.decisions.clear()

    def remember(self, callsigns) -> dict:
        """What the agent keeps of these flights, to put back with restore (0-5b: a decision not sent)."""
        return {callsign: (deepcopy(self._memory.get(callsign)), self.rationale.get(callsign))
                for callsign in callsigns}

    def restore(self, saved: dict) -> None:
        """Put back what remember kept: as if the agent had not decided on these flights."""
        for callsign, (memory, rationale) in saved.items():
            for store, value in ((self._memory, memory), (self.rationale, rationale)):
                if value is None:
                    store.pop(callsign, None)
                else:
                    store[callsign] = value

    # -- decision records -------------------------------------------------

    def _note(self, callsign, objective, rationale, candidates=None, confidence=1.0, **situation) -> None:
        """Objective / rationale / candidates of the decision being made."""
        self.rationale[callsign] = rationale
        self._pending = (objective, rationale, candidates or [], confidence, situation)

    def _record(self, observation: Observation, track, commands) -> list:
        if not commands:
            self._pending = None
            return commands
        objective, rationale, candidates, confidence, situation = self._pending or (
            "VECTOR", self.rationale.get(track.callsign, ""), [], 1.0, {})
        self._pending = None
        self._seq = self._seq + 1 if getattr(self, "_seq_tick", None) == observation.tick else 1
        self._seq_tick = observation.tick
        decision = Decision(
            decision_id=f"{self.position}-AI-{observation.tick}-{self._seq}",
            decision_maker=f"{type(self).__name__}@{self.position}",
            target=track.callsign,
            objective=objective,
            rationale=rationale,
            observation_id=getattr(observation, "observation_id", None),
            candidates=candidates,
            selected=[summarize(c) for c in commands],
            confidence=confidence,
            situation=situation,
            tick=observation.tick,
            time=observation.time,
        )
        for command in commands:
            command.decision_id = decision.decision_id
        self.decisions.append(decision)
        return commands

    # ------------------------------------------------------------------

    def decide(self, observation: Observation) -> list[BaseCommand]:
        commands: list[BaseCommand] = []
        now = observation.time

        for aircraft_id, track in observation.tracks.items():
            self._pending = None
            if track.cdcm_responsible == self.position and track.identity == "F" and track.sortie_status:
                commands.extend(self._record(observation, track, self._cdcm(aircraft_id, track, observation)))
            if track.offered_to == self.position and track.owner != self.position:
                self._note(track.callsign, "ACCEPT_HANDOFF", f"hand-off offered by {track.owner}", offered_by=track.owner)
                commands.extend(self._record(observation, track, [
                    AcceptHandoffCommand(aircraft_id=aircraft_id, issuer=self.position)
                ]))
                continue

            if track.owner != self.position:
                continue
            if track.sortie_kind == "TRANSIT":
                commands.extend(self._record(observation, track, self._control_transit(aircraft_id, track, observation)))
                continue
            if not track.assigned_moa:
                continue

            commands.extend(self._record(
                observation, track, self._control(aircraft_id, track, observation, now)
            ))

        return commands

    # ------------------------------------------------------------------

    def _cdcm(self, aircraft_id: UUID, track, observation: Observation):
        """
        CDCM right after airborne: I (divert-capable) or A (RTB on
        endurance) from the endurance left over after the mission.
        """

        state = observation.aircraft_states.get(aircraft_id)
        if state is None:
            return []
        moa = self.airspace.moas.get(track.assigned_moa or "")
        base = self.airspace.bases.get(track.base_id or "")
        result = assess(
            kind=track.sortie_kind or "MOA", aircraft_type=track.aircraft_type,
            fuel_min=state.fuel_minutes if state.fuel_minutes is not None else track.fuel_minutes,
            location=state.location, moa_entry=moa.entry.location if moa else None,
            mission_remaining_s=track.mission_duration_s or 0.0, home=base.location if base else None,
        )
        other = "A" if result.code == "I" else "I"
        confidence = 1.0
        if result.margin_min is not None:
            confidence = min(1.0, 0.5 + abs(result.margin_min - DIVERT_MARGIN_MIN) / 30.0)
        self._note(
            track.callsign, "CDCM", f"CDCM {result.code}: {result.reason}",
            candidates=[
                Candidate(f"CDCM {result.code}", True, result.margin_min, result.reason),
                Candidate(f"CDCM {other}", result.margin_min is not None, result.margin_min,
                          f"divert needs margin >= {DIVERT_MARGIN_MIN:.0f} min"),
            ],
            confidence=round(confidence, 2), margin_min=result.margin_min, **result.breakdown,
        )
        return [SetIdentityCommand(aircraft_id=aircraft_id, code=result.code, issuer=self.position)]

    def _control(self, aircraft_id: UUID, track, observation: Observation, now: float):
        state = observation.aircraft_states[aircraft_id]
        memory = self._memory.setdefault(track.callsign, _Memory())
        moa = self.airspace.moas[track.assigned_moa]
        perf = get_performance(track.aircraft_type)
        issuer = self.position

        # New sortie or new MOA: initial transit clearance.
        if memory.moa_id != moa.identifier:
            memory.moa_id = moa.identifier
            memory.hold_started = None
            memory.transit_altitude = transit_altitude(moa, self.transit_above_floor_ft)
            self._note(track.callsign, "TRANSIT",
                       f"direct {moa.identifier} entry, transit FL{memory.transit_altitude / 100:.0f}, cruise",
                       moa=moa.identifier, transit_altitude=memory.transit_altitude)
            return [
                DirectToCommand(aircraft_id=aircraft_id, fix=moa.entry, issuer=issuer),
                AltitudeCommand(
                    aircraft_id=aircraft_id,
                    altitude=memory.transit_altitude,
                    issuer=issuer,
                ),
                ResumeCruiseCommand(aircraft_id=aircraft_id, issuer=issuer),
            ]

        # Conflict resolution (vertical).
        resolution = self._resolve_conflict(aircraft_id, observation, memory, moa) if self.resolve_conflicts else None
        if resolution is not None:
            return [resolution]

        if track.offered_to is not None:
            return []

        distance = distance_nm(state.location, moa.entry.location)
        holding = track.nav_mode == "HOLD"
        # Overflew the entry (direct-to done, MOA still busy) or drifted
        # off: clear it direct to the entry again.
        if holding:
            memory.closest_nm = None
        elif memory.closest_nm is None or distance < memory.closest_nm:
            memory.closest_nm = distance
        elif distance > memory.closest_nm + 3.0:
            memory.closest_nm = distance
            self._note(track.callsign, "TRANSIT", f"off course ({distance:.0f} NM from the entry), re-clear direct {moa.entry.identifier}",
                       distance_nm=round(distance, 1))
            return [DirectToCommand(aircraft_id=aircraft_id, fix=moa.entry, issuer=issuer)]
        # The expected wait and the re-assignment need the ground speed (arrival
        # times): a new radar track reports 0 kt until its speed is estimated,
        # so they wait for it; the hand-off of a free MOA does not.
        speed_known = getattr((observation.quality or {}).get(aircraft_id), "velocity_known", True)
        speed = max(state.ground_speed, 1.0)
        eta_s = distance / speed * 3600.0
        status = observation.moa_status[moa.identifier]
        free_at = status.free_time_for(track.callsign, now)

        held = now - memory.hold_started if memory.hold_started is not None else 0.0
        remaining = max(0.0, free_at - now) if holding else max(0.0, free_at - (now + eta_s))
        expected_wait = held + remaining

        if speed_known and expected_wait > self.wait_threshold_s and moa.kind == "MOA":
            alternative = self._nearest_available(
                track.callsign, state, observation, now, exclude=moa.identifier
            )
            if alternative is not None:
                memory.moa_id = alternative.identifier
                memory.hold_started = None
                memory.transit_altitude = transit_altitude(
                    alternative, self.transit_above_floor_ft
                )
                alt_distance = distance_nm(state.location, alternative.entry.location)
                self._note(
                    track.callsign, "MOA_REASSIGNMENT",
                    f"{moa.identifier}: expected wait {expected_wait / 60:.0f} min > "
                    f"{self.wait_threshold_s / 60:.0f} min -> nearest available {alternative.identifier}",
                    candidates=[
                        Candidate(f"HOLD for {moa.identifier}", True, expected_wait, f"wait {expected_wait / 60:.1f} min"),
                        Candidate(f"REASSIGN {alternative.identifier}", True, alt_distance / speed * 3600.0,
                                  f"{alt_distance:.0f} NM, free on arrival"),
                    ],
                    confidence=min(1.0, 0.5 + (expected_wait - self.wait_threshold_s) / self.wait_threshold_s),
                    moa=moa.identifier, expected_wait_s=round(expected_wait, 1),
                    threshold_s=self.wait_threshold_s, alternative=alternative.identifier,
                )
                return [
                    ReassignMOACommand(
                        aircraft_id=aircraft_id,
                        moa_id=alternative.identifier,
                        reason=(
                            f"expected wait {expected_wait:.0f}s exceeds "
                            f"{self.wait_threshold_s:.0f}s"
                        ),
                        expected_wait_s=round(expected_wait, 1),
                        issuer=issuer,
                    ),
                    DirectToCommand(
                        aircraft_id=aircraft_id, fix=alternative.entry, issuer=issuer
                    ),
                    AltitudeCommand(
                        aircraft_id=aircraft_id,
                        altitude=memory.transit_altitude,
                        issuer=issuer,
                    ),
                    ResumeCruiseCommand(aircraft_id=aircraft_id, issuer=issuer),
                ]

        if free_at <= now:
            if distance <= self.handoff_radius_nm and moa.altitude_in_block(
                state.location.altitude, 3000.0
            ):
                self._note(track.callsign, "HANDOFF",
                           f"{moa.identifier} free, {distance:.0f} NM from the entry, in block -> {moa.controller_position}",
                           distance_nm=round(distance, 1), altitude_ft=round(state.location.altitude))
                return [
                    OfferHandoffCommand(
                        aircraft_id=aircraft_id,
                        to_position=moa.controller_position,
                        issuer=issuer,
                    )
                ]
            if holding:
                memory.hold_started = None
                self._note(track.callsign, "TRANSIT", f"{moa.identifier} free, leave the hold", held_s=round(held))
                return [
                    DirectToCommand(aircraft_id=aircraft_id, fix=moa.entry, issuer=issuer),
                    ResumeCruiseCommand(aircraft_id=aircraft_id, issuer=issuer),
                ]
            return []
        if not speed_known:
            return []

        reassign_option = (
            Candidate("REASSIGN", False, None, "wait below 10 min")
            if expected_wait <= self.wait_threshold_s else Candidate("REASSIGN", False, None, "no MOA available")
        )
        self._note(
            track.callsign, "HOLD_FOR_MOA",
            f"{moa.identifier} busy, wait {expected_wait / 60:.1f} min -> hold at {moa.holding_fix.identifier}",
            candidates=[Candidate(f"HOLD {moa.holding_fix.identifier}", True, expected_wait), reassign_option],
            confidence=1.0 if expected_wait <= self.wait_threshold_s else 0.6,
            moa=moa.identifier, expected_wait_s=round(expected_wait, 1),
        )

        if not holding and distance_nm(
            state.location, moa.holding_fix.location
        ) <= self.hold_radius_nm:
            memory.hold_started = now
            return [
                HoldCommand(
                    aircraft_id=aircraft_id,
                    fix=moa.holding_fix,
                    inbound_course=initial_bearing_deg(
                        moa.holding_fix.location, moa.entry.location
                    ),
                    speed=self.holding_speed_kt,
                    issuer=issuer,
                )
            ]

        return []

    def _control_transit(self, aircraft_id: UUID, track, observation: Observation):
        state = observation.aircraft_states[aircraft_id]
        memory = self._memory.setdefault(track.callsign, _Memory())
        destination = self.airspace.bases.get(track.destination_base or "")
        if destination is None:
            return []
        issuer = self.position
        if memory.moa_id != destination.identifier:
            memory.moa_id = destination.identifier
            fix = Waypoint(identifier=destination.icao or destination.identifier, location=destination.location)
            altitude = vfr_altitude(initial_bearing_deg(state.location, destination.location))
            self._note(track.callsign, "TRANSIT", f"VFR return: direct {fix.identifier}, {altitude:.0f} ft",
                       destination=fix.identifier, altitude_ft=altitude)
            return [
                DirectToCommand(aircraft_id=aircraft_id, fix=fix, issuer=issuer),
                AltitudeCommand(aircraft_id=aircraft_id, altitude=altitude, issuer=issuer),
                ResumeCruiseCommand(aircraft_id=aircraft_id, issuer=issuer),
            ]
        next_position = track.next_position
        if track.offered_to is not None or next_position is None:
            return []
        if next_position.startswith("APP-"):
            ready = distance_nm(state.location, destination.location) <= 25.0
        else:
            ready = sector_margin_nm(self.airspace, state.location, next_position) <= 0.0
        if ready:
            self._note(track.callsign, "HANDOFF", f"transit ready for {next_position}", next_position=next_position)
            return [OfferHandoffCommand(aircraft_id=aircraft_id, to_position=next_position, issuer=issuer)]
        return []

    def _resolve_conflict(self, aircraft_id, observation, memory, moa):
        for alert in observation.alerts:
            if aircraft_id not in (alert.first_aircraft_id, alert.second_aircraft_id):
                continue
            other_id = (
                alert.second_aircraft_id
                if alert.first_aircraft_id == aircraft_id
                else alert.first_aircraft_id
            )
            pair = frozenset((aircraft_id, other_id))
            if pair in memory.resolved_pairs:
                continue
            own = observation.aircraft_states[aircraft_id]
            other = observation.aircraft_states.get(other_id)
            if other is None or other_id not in observation.tracks:
                # no track info: a coasting track whose aircraft is gone (phase 0-3d) or a flight the core does not know
                continue
            other_level = (
                other.target_altitude
                if other.target_altitude is not None
                else other.location.altitude
            )
            up = other_level + 2000.0
            down = other_level - 2000.0
            if up <= moa.ceiling_ft or down < 10000.0:
                new_level = up
            else:
                new_level = down
            memory.resolved_pairs.add(pair)
            memory.transit_altitude = new_level
            callsign = observation.tracks[aircraft_id].callsign
            other_callsign = observation.tracks[other_id].callsign
            self._note(
                callsign, "SEPARATION", f"STCA with {other_callsign}: 2 000 ft away -> FL{new_level / 100:.0f}",
                candidates=[Candidate(f"CLIMB FL{up / 100:.0f}", up <= moa.ceiling_ft),
                            Candidate(f"DESCEND FL{down / 100:.0f}", down >= 10000.0)],
                other=other_callsign, other_level_ft=other_level, time_to_los_s=round(alert.time_to_los_s, 1),
            )
            return AltitudeCommand(
                aircraft_id=aircraft_id,
                altitude=new_level,
                issuer=self.position,
            )
        return None

    def _nearest_available(self, callsign, state, observation, now, exclude):
        best: MOA | None = None
        best_distance = float("inf")
        speed = max(state.ground_speed, 1.0)

        for moa in self.airspace.moas.values():
            if moa.identifier == exclude or moa.kind != "MOA":
                continue
            status = observation.moa_status.get(moa.identifier)
            if status is None or not status.active:
                continue
            if status.reserved_by_other(callsign):
                continue
            distance = distance_nm(state.location, moa.entry.location)
            arrival = now + distance / speed * 3600.0
            if status.free_time_for(callsign, now) > arrival:
                continue
            if distance < best_distance:
                best = moa
                best_distance = distance

        return best
