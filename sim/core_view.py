"""
The simulator's view of the core (phase 0-6b3b, truth bridge T20,
docs/architecture/21_phase0_engine_split.md 16.2).

The simulated positions and traffic (sim.positions, sim.traffic,
sim.encounters), the training score and the loss of separation
evaluation (sim.engine), the pseudo-pilot (sim.pilot), the
instructor's picture (sim.host) and the simulated world's relationships
(runtime.relationships.TruthRelationships, phase 0-6b4a) read the core's
operational state only through this object. Each read names the bus
message that carries the same fact, so that the list here is the list
of what the simulator needs from the core once the two run apart:

    owner / offered_to / offered_at      FlightStrip (hand-off state)
    moa_ids / moa_status / can_enter      MoaState (MOA board)
    sortie_status / assigned_moa          FlightStrip (phase, MOA)
    release_time                          FlightStrip (end of the MOA work)
    flight_id / sortie_callsign           FlightStrip (flight id)
    callsign                              FlightStrip (callsign of a flight id)
    flight_refs                           the core's flight list (EntityCatalog.flight_refs)
    cdcm_expected / cdcm_reported         FlightStrip (CDCM assessment, reported code)
    airborne_time / flight_known          FlightStrip (take-off time, flight held by the core)
    ssr_code_for                          PlannedFlight / FlightStrip (SSR code)
    departure_geometry_to                 AerodromeState (active runway; the geometry is worked out here)
    stca_alerts                           the core's STCA predictions (by aircraft id)

Since phase 0-6c2 the reads come from a copy of the core's state
(`CoreState`) taken where the lockstep hands the core's state to the
simulator (user's choice 2026-12-16: two round trips per tick). Since
phase 0-6c3c2 the copy is a message: the core sends a `CoreSnapshot`
(runtime.core_state, topics.CORE_STATE) at each of these points and the
simulator builds its copy from it alone (`take`):

    session start             before the simulator puts the sorties already in
                              a MOA in place (Operations.initialize)
    operations step start     the state as the tick's operations step starts
                              (over the bus: the end of the last tick, TICK_DONE):
                              the simulated positions and traffic of this tick
    after the core's commands the clearances and hand-offs of this tick: the
                              pseudo-pilot (sim.engine.fly_clearances), the motion's
                              state events, the loss of separation
    after the core's          the state at the end of this tick: the simulated
    relationships             world's relationships, the score
                              (and again at a recorder checkpoint, after the
                              core's relationship graph: recording.parts)

so a simulated position no longer sees what the core did earlier in
the same tick (it sees it one tick later, as it would over the bus).
What the simulator itself did since the copy it keeps on its own side:
a MOA it filled (`note_moa_filled`, an occupant placed or a mission
started by a weapons controller) reads as taken and a release time it
reported (`note_release`, a delay or an extension) as reported until
the next copy; the sorties it launched are in
`sim.traffic.SimulatedTraffic.launched`. The instructor's picture while
the session is paused reads the last copy.
`CoreView.of(operations)` gives the one view of a session, so that
`reads` counts every read per kind. `ssr_code_for` is still a call
into the core, not a read: the core allocates the code on first use (a
flight the core has no plan for yet, an encounter; phase 0-6c3c3).
The departure geometry comes from the base's runway in use in the copy
and the static airspace (operations.runway.departure_geometry), as the
core works it out.

Not here: the plan data of the sorties and civil flights (takeoff
time, mission duration, route, scripted delays: the simulator's own
copy, sim.exercise_script, T12 phase 0-6b3c), the
clock (`operations.now`, TimeSync), the session settings
(`trainee_position`, the aircraft id scheme `aircraft_id_for`), the
static airspace and the simulator's own settings (operations.config).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import Any, NamedTuple
from uuid import UUID
from weakref import WeakKeyDictionary

from bus import v1
from knowledge.flight import FlightKind, FlightPhase
from operations.moa_board import MOAStatus
from operations.runway import aerodrome_for, departure_geometry, find_direction
from operations.sortie import SortieStatus
from runtime.entity_catalog import FlightRef, FlightRefs

_VIEWS: WeakKeyDictionary = WeakKeyDictionary()
# a sortie's phase as the message carries it (operations.flight_data.STATUS, which brings in more of the core)
SORTIE_STATUS = {getattr(v1.FlightStatus, f"FS_{status.value}"): status for status in SortieStatus}


@dataclass(frozen=True, slots=True)
class SortieState:
    """One sortie as the core holds it (FlightStrip)."""

    status: Any
    assigned_moa: str
    release_time: float | None
    aircraft_id: UUID | None
    airborne_time: float | None
    cdcm_expected: str | None
    cdcm_code: str | None


class Predicted(NamedTuple):
    """One of the core's STCA predictions, as the simulated world's relationships name it."""

    first_aircraft_id: UUID
    second_aircraft_id: UUID
    time_to_los_s: float


@dataclass(slots=True)
class CoreState:
    """
    The core's state as the simulator gets it at one hand-off point of
    the tick (phase 0-6c2; from the core's message since 0-6c3c2):
    hand-off records, MOA board, sorties, callsigns, the flights the
    core holds, runways in use, the core's flight list and STCA alerts.
    """

    handoff: dict[UUID, tuple[str, str | None, float | None]]
    moas: dict[str, MOAStatus]
    sorties: dict[str, SortieState]
    sortie_by_aircraft: dict[UUID, str]
    callsigns: dict[UUID, str]
    flights: frozenset[UUID]
    runways: dict[str, str]                 # base -> runway in use ("": none)
    stca_alerts: list[Predicted]
    flight_refs: FlightRefs

    @classmethod
    def of(cls, message: v1.CoreSnapshot) -> CoreState:
        sorties = {
            s.callsign: SortieState(
                status=SORTIE_STATUS[s.status], assigned_moa=s.assigned_moa, release_time=s.release_time_s,
                aircraft_id=_uuid(s.aircraft_id), airborne_time=s.airborne_time_s, cdcm_expected=s.cdcm_expected,
                cdcm_code=s.cdcm_code,
            )
            for s in message.sorties
        }
        return cls(
            handoff={UUID(r.aircraft_id): (r.owner, r.offered_to, r.offered_at_s) for r in message.handoff},
            moas={m.moa_id: MOAStatus(moa_id=m.moa_id, active=m.active, occupant=m.occupant,
                                      expected_release_time=m.expected_release_s, reserved_by=list(m.reserved_by))
                  for m in message.moas},
            sorties=sorties,
            sortie_by_aircraft={s.aircraft_id: callsign for callsign, s in sorties.items()
                                if s.aircraft_id is not None},
            callsigns={UUID(c.aircraft_id): c.callsign for c in message.callsigns},
            flights=frozenset(UUID(aircraft_id) for aircraft_id in message.flights),
            runways={r.base_id: r.active_runway for r in message.runways},
            stca_alerts=[Predicted(UUID(p.first), UUID(p.second), p.time_to_los_s) for p in message.stca],
            flight_refs=FlightRefs(
                flights=[FlightRef(f.entity_id, f.callsign, FlightKind(f.kind), FlightPhase(f.phase),
                                   _uuid(f.aircraft_id)) for f in message.catalog_flights],
                by_aircraft={UUID(link.aircraft_id): link.entity_id for link in message.catalog_links},
            ),
        )


def _uuid(text: str | None) -> UUID | None:
    return UUID(text) if text is not None else None


class CoreView:
    def __init__(self, operations) -> None:
        self._ops = operations
        # static: the airspace and settings the departure geometry is worked out from
        self._airspace = operations.airspace
        self._config = operations.config
        self._runways: dict[tuple[str, str], Any] = {}
        self._state: CoreState | None = None
        self.reads: Counter[str] = Counter()
        # what the simulator changed on the MOA board since the copy was taken:
        # MOA -> {"occupant" / "expected_release_time": value}, and sortie -> release time
        self._moa_notes: dict[str, dict[str, Any]] = {}
        self._release_notes: dict[str, float] = {}

    @classmethod
    def of(cls, operations) -> CoreView:
        """The session's view of this core (one per Operations, so that `reads` counts all of them)."""
        view = _VIEWS.get(operations)
        if view is None:
            view = _VIEWS[operations] = cls(operations)
        return view

    def take(self, message: v1.CoreSnapshot) -> None:
        """
        The core's state as it sent it at a hand-off point of the tick
        (runtime.core_state); `unchanged`: the last copy again.
        """
        if not message.unchanged:
            self._state = CoreState.of(message)
        elif self._state is None:
            raise RuntimeError("the core sent an unchanged state before any copy")
        self._moa_notes.clear()
        self._release_notes.clear()

    def note_moa_filled(self, moa_id: str, callsign: str, release: float | None = None) -> None:
        """
        The simulator put `callsign` in the MOA (its own message to the
        core, shown by the next copy); `release` if it said when it ends.
        """
        self._moa_notes.setdefault(moa_id, {})["occupant"] = callsign
        if release is not None:
            self.note_release(moa_id, callsign, release)

    def note_release(self, moa_id: str, callsign: str, release: float) -> None:
        """The simulator reported the MOA's occupant `callsign` releases it at `release`."""
        self._moa_notes.setdefault(moa_id, {})["expected_release_time"] = release
        self._release_notes[callsign] = release

    @property
    def state(self) -> CoreState:
        if self._state is None:
            raise RuntimeError("the simulator has no copy of the core's state yet (CoreSnapshot)")
        return self._state

    # -- hand-off state (FlightStrip) --------------------------------------

    def owner(self, aircraft_id: UUID) -> str | None:
        self.reads["owner"] += 1
        record = self.state.handoff.get(aircraft_id)
        return record[0] if record else None

    def offered_to(self, aircraft_id: UUID) -> str | None:
        self.reads["offered_to"] += 1
        record = self.state.handoff.get(aircraft_id)
        return record[1] if record else None

    def offered_at(self, aircraft_id: UUID) -> float | None:
        self.reads["offered_at"] += 1
        record = self.state.handoff.get(aircraft_id)
        return record[2] if record else None

    # -- MOA board (MoaState) ----------------------------------------------

    def moa_ids(self) -> list[str]:
        self.reads["moa_ids"] += 1
        return list(self.state.moas)

    def moa_status(self, moa_id: str) -> Any:
        self.reads["moa_status"] += 1
        return self._moa(moa_id)

    def can_enter(self, moa_id: str, callsign: str) -> bool:
        """The MOA board's rule (operations.moa_board.MOABoard.can_enter) on the copy."""
        self.reads["can_enter"] += 1
        status = self._moa(moa_id)
        return status.active and (status.occupant is None or status.occupant == callsign)

    def _moa(self, moa_id: str) -> Any:
        status = self.state.moas[moa_id]
        notes = self._moa_notes.get(moa_id)
        return status if notes is None else replace(status, **notes)

    # -- sorties (FlightStrip) ---------------------------------------------

    def sortie_status(self, callsign: str) -> Any:
        self.reads["sortie_status"] += 1
        return self.state.sorties[callsign].status

    def assigned_moa(self, callsign: str) -> str:
        self.reads["assigned_moa"] += 1
        return self.state.sorties[callsign].assigned_moa

    def release_time(self, callsign: str) -> float | None:
        """When the sortie is expected to release its MOA (mission start, reported extensions)."""
        self.reads["release_time"] += 1
        noted = self._release_notes.get(callsign)
        return noted if noted is not None else self.state.sorties[callsign].release_time

    def flight_id(self, callsign: str) -> UUID | None:
        """The aircraft the core activated for the sortie (None until then, or not a sortie)."""
        self.reads["flight_id"] += 1
        sortie = self.state.sorties.get(callsign)
        return sortie.aircraft_id if sortie is not None else None

    def sortie_callsign(self, aircraft_id: UUID) -> str | None:
        """The sortie the core flies as this aircraft (None: not a sortie)."""
        self.reads["sortie_callsign"] += 1
        return self.state.sortie_by_aircraft.get(aircraft_id)

    def callsign(self, aircraft_id: UUID) -> str | None:
        """The callsign the core gives the flight (flight plan, live ADS-B); None: the core has none."""
        self.reads["callsign"] += 1
        return self.state.callsigns.get(aircraft_id)

    def cdcm_expected(self, callsign: str) -> str | None:
        self.reads["cdcm_expected"] += 1
        return self.state.sorties[callsign].cdcm_expected

    def cdcm_reported(self, callsign: str) -> str | None:
        """The CDCM code the core has recorded for the sortie (None: not reported yet)."""
        self.reads["cdcm_reported"] += 1
        return self.state.sorties[callsign].cdcm_code

    def airborne_time(self, callsign: str) -> float | None:
        """When the core took the sortie as airborne (its CDCM assessment)."""
        self.reads["airborne_time"] += 1
        return self.state.sorties[callsign].airborne_time

    def flight_known(self, aircraft_id: UUID) -> bool:
        """The core holds the flight as flying (operations.Operations.flight_known)."""
        self.reads["flight_known"] += 1
        return aircraft_id in self.state.flights

    # -- the core's flight list (EntityCatalog.flight_refs) -------------------

    def flight_refs(self) -> FlightRefs:
        """The flights as the core lists them (id, callsign, kind, phase, aircraft)."""
        self.reads["flight_refs"] += 1
        return self.state.flight_refs

    # -- STCA (the core's predictions) -------------------------------------

    def stca_alerts(self) -> list:
        """The core's predicted conflicts at the hand-off (CoreEngine.predict_conflicts)."""
        self.reads["stca_alerts"] += 1
        return list(self.state.stca_alerts)

    # -- flight plan and aerodrome -----------------------------------------

    def ssr_code_for(self, callsign: str) -> int:
        """The flight plan's SSR code (a call into the core: it allocates the code on first use)."""
        self.reads["ssr_code_for"] += 1
        return self._ops.ssr_code_for(callsign)

    def departure_geometry_to(self, base_id: str, target) -> tuple:
        """Where a departure from the base's active runway is handed over (location, heading, climb, runway)."""
        self.reads["departure_geometry_to"] += 1
        label = self.state.runways.get(base_id, "")
        key = (base_id, label)
        if key not in self._runways:
            aerodrome = aerodrome_for(self._airspace, base_id) if label else None
            self._runways[key] = find_direction(aerodrome, label) if aerodrome is not None else None
        return departure_geometry(self._airspace, self._config, base_id, target, self._runways[key])
