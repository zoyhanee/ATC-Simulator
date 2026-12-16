"""
The core's state as the simulator reads it, as a message (phase 0-6c3c2,
docs/architecture/21_phase0_engine_split.md section 16.3, 0-6c3c2).

`core_state` and `snapshot_of` put what the simulator's view of the core
(sim.core_view.CoreView) reads into one `CoreSnapshot`: hand-off
records, the MOA board, the sorties, the callsigns, the flights the
core holds, each base's runway in use, the core's flight list
(EntityCatalog.flight_refs) and, at the end of the tick, its STCA
predictions. The core sends one at each point of the tick where it
hands its state to the simulator (v1.CoreStatePoint, the lockstep's two
round trips, user's choice 2026-12-16), at the session start, and
between ticks when it took the simulator's messages (phase 0-6c5d); the simulator keeps nothing of
the core's but this copy. Aircraft go by their id as text (both sides
make it from the same seed and callsign, or the ADS-B address).

Most hand-offs find the state as it was at the last one, so
`CoreStateSender` sends a copy only when it changed and otherwise one
that says `unchanged` (the simulator takes its last copy again): the
message is long and encoding it at every hand-off took most of a tick.
The message names no session or sender, so one core talks to one
simulator on a bus, and the simulator's reader is there before the
session starts (CSP_START): a reader that joins later has no copy to
take again.
"""

from __future__ import annotations

from bus import v1
from operations.flight_data import STATUS


class CoreStateSender:
    """The core's copies for the simulator, `unchanged` when the state is the one sent last."""

    def __init__(self) -> None:
        self._last: tuple | None = None

    def message(self, operations, catalog, alerts, stamp: v1.Stamp, point: v1.CoreStatePoint) -> v1.CoreSnapshot:
        state = core_state(operations, catalog, alerts)
        if state == self._last:
            return snapshot_of(None, stamp, point)
        self._last = state
        return snapshot_of(state, stamp, point)

    def reset(self) -> None:
        """A new session: its first copy is sent whole."""
        self._last = None


def core_state(operations, catalog, alerts) -> tuple:
    """What the simulator reads of the core now, as plain values (`alerts`: its last STCA predictions)."""
    ops = operations
    refs = catalog.flight_refs()
    return (
        tuple((aircraft_id, r.owner, r.offered_to, r.offered_at) for aircraft_id, r in ops.handoff.records().items()),
        tuple((moa_id, m.active, m.occupant, m.expected_release_time, tuple(m.reserved_by))
              for moa_id, m in ops.board.snapshot().items()),
        tuple((callsign, s.status, s.assigned_moa, s.occupant_release_time, s.aircraft_id, s.airborne_time,
               s.cdcm_expected, s.cdcm_code) for callsign, s in ops.sorties.items()),
        tuple(ops.callsigns().items()),
        tuple(aircraft_id for aircraft_id in ops.flight_ids() if ops.flight_known(aircraft_id)),
        tuple((base_id, state.active.label if state.active is not None else "")
              for base_id, state in ops.runways.items()),
        tuple((alert.first_aircraft_id, alert.second_aircraft_id, alert.time_to_los_s) for alert in alerts),
        tuple(refs.flights),
        tuple(refs.by_aircraft.items()),
    )


def snapshot_of(state: tuple | None, stamp: v1.Stamp, point: v1.CoreStatePoint) -> v1.CoreSnapshot:
    """The message of `core_state` (None: unchanged since the last one)."""
    if state is None:
        return v1.CoreSnapshot(stamp=stamp, point=point, unchanged=True, handoff=[], moas=[], sorties=[],
                               callsigns=[], flights=[], runways=[], stca=[], catalog_flights=[], catalog_links=[])
    handoff, moas, sorties, callsigns, flights, runways, stca, catalog_flights, catalog_links = state
    return v1.CoreSnapshot(
        stamp=stamp,
        point=point,
        unchanged=False,
        handoff=[v1.HandoffRef(aircraft_id=str(aircraft_id), owner=owner, offered_to=offered_to, offered_at_s=at)
                 for aircraft_id, owner, offered_to, at in handoff],
        moas=[v1.MoaState(moa_id=moa_id, active=active, occupant=occupant, expected_release_s=release,
                          reserved_by=list(reserved_by))
              for moa_id, active, occupant, release, reserved_by in moas],
        sorties=[v1.SortieRef(callsign=callsign, status=STATUS[status], assigned_moa=moa, release_time_s=release,
                              aircraft_id=_id(aircraft_id), airborne_time_s=airborne, cdcm_expected=expected,
                              cdcm_code=code)
                 for callsign, status, moa, release, aircraft_id, airborne, expected, code in sorties],
        callsigns=[v1.CallsignRef(aircraft_id=str(aircraft_id), callsign=callsign)
                   for aircraft_id, callsign in callsigns],
        flights=[str(aircraft_id) for aircraft_id in flights],
        runways=[v1.RunwayRef(base_id=base_id, active_runway=label) for base_id, label in runways],
        stca=[v1.StcaPair(first=str(first), second=str(second), time_to_los_s=ttl) for first, second, ttl in stca],
        catalog_flights=[v1.CatalogFlight(entity_id=f.entity_id, callsign=f.callsign, kind=f.kind.value,
                                          phase=f.phase.value, aircraft_id=_id(f.aircraft_id))
                         for f in catalog_flights],
        catalog_links=[v1.CatalogLink(aircraft_id=str(aircraft_id), entity_id=entity_id)
                       for aircraft_id, entity_id in catalog_links],
    )


def _id(aircraft_id) -> str | None:
    return str(aircraft_id) if aircraft_id is not None else None
