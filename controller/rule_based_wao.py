from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from commands.altitude_command import AltitudeCommand
from commands.base_command import BaseCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand,
    OfferHandoffCommand,
    ReassignMOACommand,
)
from commands.navigation_commands import DirectToCommand, HoldCommand
from commands.speed_command import SpeedCommand
from controller.base_controller import BaseController
from knowledge.aircraft_performance import get_performance
from knowledge.geodesy import distance_nm, initial_bearing_deg
from operations.airspace import MOA, Airspace
from operations.data.korea_mcrc import transit_altitude
from runtime.observation import Observation


@dataclass
class _Memory:
    moa_id: str | None = None
    hold_started: float | None = None
    transit_altitude: float | None = None
    resolved_pairs: set = field(default_factory=set)


class RuleBasedWAO(BaseController):
    """
    Rule-based Weapons Assignment Officer (baseline agent).

    SOP encoded
    -----------
    1. Accept hand-offs offered by base departure controllers.
    2. Clear the sortie direct to its assigned MOA entry point,
       climb to transit altitude (MOA floor + 2 000 ft, min 14 000 ft) and
       cruise speed.
    3. Estimate the wait on arrival:
           wait = MOA free time - (now + ETA)
       (time already spent holding counts toward the wait)
       * wait > 10 min (configurable) -> reassign to the nearest
         available MOA (active, not reserved by another sortie,
         free on arrival). No approval needed.
       * 0 < wait <= 10 min -> hold at the MOA holding fix.
       * MOA free -> offer the hand-off to the MOA's weapons
         controller when within the hand-off radius.
    4. Predicted conflict (STCA) with a track not separated
       vertically -> climb/descend 2 000 ft away from it.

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
    ) -> None:
        super().__init__(enabled=enabled)
        self.airspace = airspace
        self.position = position
        self.wait_threshold_s = wait_threshold_s
        self.handoff_radius_nm = handoff_radius_nm
        self.hold_radius_nm = hold_radius_nm
        self.transit_above_floor_ft = transit_above_floor_ft
        self.holding_speed_kt = holding_speed_kt
        self._memory: dict[str, _Memory] = {}
        # Last decision rationale per callsign (shown in the UI / logs)
        self.rationale: dict[str, str] = {}

    def reset(self) -> None:
        self._memory.clear()
        self.rationale.clear()

    # ------------------------------------------------------------------

    def decide(self, observation: Observation) -> list[BaseCommand]:
        commands: list[BaseCommand] = []
        now = observation.time

        for aircraft_id, track in observation.tracks.items():
            if track.offered_to == self.position and track.owner != self.position:
                commands.append(
                    AcceptHandoffCommand(aircraft_id=aircraft_id, issuer=self.position)
                )
                self.rationale[track.callsign] = "accept hand-off"
                continue

            if track.owner != self.position or not track.assigned_moa:
                continue

            commands.extend(
                self._control(aircraft_id, track, observation, now)
            )

        return commands

    # ------------------------------------------------------------------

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
            self.rationale[track.callsign] = f"direct {moa.identifier}"
            return [
                DirectToCommand(aircraft_id=aircraft_id, fix=moa.entry, issuer=issuer),
                AltitudeCommand(
                    aircraft_id=aircraft_id,
                    altitude=memory.transit_altitude,
                    issuer=issuer,
                ),
                SpeedCommand(
                    aircraft_id=aircraft_id,
                    ground_speed=perf.cruise_speed_kt,
                    issuer=issuer,
                ),
            ]

        # Conflict resolution (vertical).
        resolution = self._resolve_conflict(aircraft_id, observation, memory, moa)
        if resolution is not None:
            return [resolution]

        if track.offered_to is not None:
            return []

        distance = distance_nm(state.location, moa.entry.location)
        speed = max(state.ground_speed, 1.0)
        eta_s = distance / speed * 3600.0
        status = observation.moa_status[moa.identifier]
        free_at = status.free_time_for(track.callsign, now)
        holding = track.nav_mode == "HOLD"

        held = now - memory.hold_started if memory.hold_started is not None else 0.0
        remaining = max(0.0, free_at - now) if holding else max(0.0, free_at - (now + eta_s))
        expected_wait = held + remaining

        if expected_wait > self.wait_threshold_s:
            alternative = self._nearest_available(
                track.callsign, state, observation, now, exclude=moa.identifier
            )
            if alternative is not None:
                memory.moa_id = alternative.identifier
                memory.hold_started = None
                memory.transit_altitude = transit_altitude(
                    alternative, self.transit_above_floor_ft
                )
                self.rationale[track.callsign] = (
                    f"wait {expected_wait / 60:.0f} min > "
                    f"{self.wait_threshold_s / 60:.0f} -> {alternative.identifier}"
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
                    SpeedCommand(
                        aircraft_id=aircraft_id,
                        ground_speed=perf.cruise_speed_kt,
                        issuer=issuer,
                    ),
                ]

        if free_at <= now:
            if distance <= self.handoff_radius_nm and moa.altitude_in_block(
                state.location.altitude, 3000.0
            ):
                self.rationale[track.callsign] = f"hand-off {moa.controller_position}"
                return [
                    OfferHandoffCommand(
                        aircraft_id=aircraft_id,
                        to_position=moa.controller_position,
                        issuer=issuer,
                    )
                ]
            if holding:
                memory.hold_started = None
                self.rationale[track.callsign] = f"{moa.identifier} free, leave hold"
                return [
                    DirectToCommand(aircraft_id=aircraft_id, fix=moa.entry, issuer=issuer),
                    SpeedCommand(
                        aircraft_id=aircraft_id,
                        ground_speed=perf.cruise_speed_kt,
                        issuer=issuer,
                    ),
                ]
            return []

        self.rationale[track.callsign] = (
            f"{moa.identifier} busy, wait {expected_wait / 60:.1f} min"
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
            if other is None:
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
            self.rationale[callsign] = (
                f"STCA {other_callsign}: FL{new_level / 100:.0f}"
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
            if moa.identifier == exclude:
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
