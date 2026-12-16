"""
Separation evaluation on the ground truth - simulator side of the
safety boundary (phase 0-2 slice D, docs/architecture/21_phase0_engine_split.md).

A loss of separation is the training outcome: measured on the true
positions, it raises LOSS_OF_SEPARATION / SEPARATION_RESTORED and feeds
the score. The operational core only numbers these events (phase
0-6c3b2) and doesn't act on them; it has its STCA on the system tracks
(core/stca.py). Where the engine still passes these
losses on (the STCA's exclusions, the agent observation, the console's
LOS display) is listed as truth bridges T16-T17 (docs/architecture/21
section 5).
"""

from __future__ import annotations

from runtime.sim_event import EventKind, SimEvent


def pair_callsigns(world, pair: frozenset) -> list[str]:
    names = []
    for aircraft_id in pair:
        entity = world.get_entity(aircraft_id)
        names.append(getattr(entity, "callsign", str(aircraft_id)[:8]))
    return sorted(names)


class SeparationEvaluation:
    def __init__(self) -> None:
        self.losses: list = []

    def update(self, world, detector, excluded: set[frozenset], tick: int, time: float, emit) -> list:
        """This tick's losses of separation (pairs in `excluded` are not monitored); `emit`s their events."""
        conflicts = detector.detect(world)
        if excluded:
            conflicts = [
                conflict
                for conflict in conflicts
                if frozenset((conflict.first_aircraft_id, conflict.second_aircraft_id)) not in excluded
            ]
        self._emit_events(world, conflicts, tick, time, emit)
        self.losses = conflicts
        return conflicts

    def _emit_events(self, world, conflicts: list, tick: int, time: float, emit) -> None:
        previous = {
            frozenset((c.first_aircraft_id, c.second_aircraft_id))
            for c in self.losses
        }
        current = {
            frozenset((c.first_aircraft_id, c.second_aircraft_id)): c
            for c in conflicts
        }

        for pair, conflict in current.items():
            if pair in previous:
                continue
            emit(
                SimEvent(
                    tick=tick,
                    kind=EventKind.LOSS_OF_SEPARATION,
                    sim_time=time,
                    origin="sim",
                    data={
                        "callsigns": pair_callsigns(world, pair),
                        "horizontal_nm": round(
                            conflict.separation.horizontal_distance_nm, 2
                        ),
                        "vertical_ft": round(
                            conflict.separation.vertical_distance_ft, 0
                        ),
                    },
                )
            )

        for pair in previous - set(current):
            emit(
                SimEvent(
                    tick=tick,
                    kind=EventKind.SEPARATION_RESTORED,
                    sim_time=time,
                    origin="sim",
                    data={"callsigns": pair_callsigns(world, pair)},
                )
            )

    def reset(self) -> None:
        self.losses = []
