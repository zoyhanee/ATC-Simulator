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
    next_position                         FlightStrip (hand-off chain)
    moa_ids / moa_status / can_enter      MoaState (MOA board)
    sortie_status / assigned_moa          FlightStrip (phase, MOA)
    release_time                          FlightStrip (end of the MOA work)
    flight_id / sortie_callsign           FlightStrip (flight id)
    callsign                              FlightStrip (callsign of a flight id)
    flight_refs                           FlightStrip / PlannedFlight (+ the flight's aircraft id)
    cdcm_expected                         FlightStrip (CDCM assessment)
    ssr_code_for                          PlannedFlight / FlightStrip (SSR code)
    departure_geometry_to                 RunwayState (active runway)
    stca_alerts                           StcaAlert (by callsign / track; the graph needs aircraft ids)

For now it reads the core's objects in the same process, at the moment
the simulator asks (the in-tick order of 0-6c: "keep the current
order"). `CoreView.of(operations)` gives the one view of a session, so
that `reads` counts every read per kind - what a lockstep over messages
has to serve. `ssr_code_for` is not a pure read: the core allocates the
code on first use (a flight the core has no plan for yet, an encounter).

Not here: the plan data of the sorties and civil flights (takeoff
time, mission duration, route, scripted delays: the simulator's own
copy, sim.exercise_script, T12 phase 0-6b3c), the
clock (`operations.now`, TimeSync), the session settings
(`trainee_position`, the aircraft id scheme `aircraft_id_for`), the
static airspace and the simulator's own settings (operations.config).
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Any
from uuid import UUID
from weakref import WeakKeyDictionary

if TYPE_CHECKING:
    from runtime.entity_catalog import EntityCatalog, FlightRefs

_VIEWS: WeakKeyDictionary = WeakKeyDictionary()


class CoreView:
    def __init__(self, operations) -> None:
        self._ops = operations
        self.reads: Counter[str] = Counter()

    @classmethod
    def of(cls, operations) -> CoreView:
        """The session's view of this core (one per Operations, so that `reads` counts all of them)."""
        view = _VIEWS.get(operations)
        if view is None:
            view = _VIEWS[operations] = cls(operations)
        return view

    # -- hand-off state (FlightStrip) --------------------------------------

    def owner(self, aircraft_id: UUID) -> str | None:
        self.reads["owner"] += 1
        return self._ops.handoff.owner(aircraft_id)

    def offered_to(self, aircraft_id: UUID) -> str | None:
        self.reads["offered_to"] += 1
        return self._ops.handoff.offered_to(aircraft_id)

    def offered_at(self, aircraft_id: UUID) -> float | None:
        self.reads["offered_at"] += 1
        return self._ops.handoff.offered_at(aircraft_id)

    def next_position(self, aircraft_id: UUID) -> str | None:
        self.reads["next_position"] += 1
        return self._ops.next_position(aircraft_id)

    # -- MOA board (MoaState) ----------------------------------------------

    def moa_ids(self) -> list[str]:
        self.reads["moa_ids"] += 1
        return self._ops.board.moa_ids()

    def moa_status(self, moa_id: str) -> Any:
        self.reads["moa_status"] += 1
        return self._ops.board.status(moa_id)

    def can_enter(self, moa_id: str, callsign: str) -> bool:
        self.reads["can_enter"] += 1
        return self._ops.board.can_enter(moa_id, callsign)

    # -- sorties (FlightStrip) ---------------------------------------------

    def sortie_status(self, callsign: str) -> Any:
        self.reads["sortie_status"] += 1
        return self._ops.sorties[callsign].status

    def assigned_moa(self, callsign: str) -> str:
        self.reads["assigned_moa"] += 1
        return self._ops.sorties[callsign].assigned_moa

    def release_time(self, callsign: str) -> float | None:
        """When the sortie is expected to release its MOA (mission start, reported extensions)."""
        self.reads["release_time"] += 1
        return self._ops.sorties[callsign].occupant_release_time

    def flight_id(self, callsign: str) -> UUID | None:
        """The aircraft the core activated for the sortie (None until then, or not a sortie)."""
        self.reads["flight_id"] += 1
        sortie = self._ops.sorties.get(callsign)
        return sortie.aircraft_id if sortie is not None else None

    def sortie_callsign(self, aircraft_id: UUID) -> str | None:
        """The sortie the core flies as this aircraft (None: not a sortie)."""
        self.reads["sortie_callsign"] += 1
        sortie = self._ops.sortie_for(aircraft_id)
        return sortie.callsign if sortie is not None else None

    def callsign(self, aircraft_id: UUID) -> str | None:
        """The callsign the core gives the flight (flight plan, live ADS-B); None: the core has none."""
        self.reads["callsign"] += 1
        ops = self._ops
        return ops.callsign_for(aircraft_id) if ops.knows_callsign(aircraft_id) else None

    def cdcm_expected(self, callsign: str) -> str | None:
        self.reads["cdcm_expected"] += 1
        return self._ops.sorties[callsign].cdcm_expected

    # -- the core's flight list (FlightStrip / PlannedFlight) ----------------

    def flight_refs(self, catalog: EntityCatalog) -> FlightRefs:
        """The flights as the core lists them (id, callsign, kind, phase, aircraft)."""
        self.reads["flight_refs"] += 1
        return catalog.flight_refs()

    # -- STCA (StcaAlert) --------------------------------------------------

    def stca_alerts(self, engine) -> list:
        """The core's predicted conflicts of this tick (CoreEngine.predict_conflicts)."""
        self.reads["stca_alerts"] += 1
        return list(getattr(engine, "last_predictions", []) or [])

    # -- flight plan and aerodrome -----------------------------------------

    def ssr_code_for(self, callsign: str) -> int:
        """The flight plan's SSR code (the core allocates it on first use)."""
        self.reads["ssr_code_for"] += 1
        return self._ops.ssr_code_for(callsign)

    def departure_geometry_to(self, base_id: str, target) -> tuple:
        """Where a departure from the base's active runway is handed over (location, heading, climb, runway)."""
        self.reads["departure_geometry_to"] += 1
        return self._ops.departure_geometry_to(base_id, target)
