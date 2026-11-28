"""
WorldState: the state of the ATC world at one tick (ontology 03).

The World owns the state; entities only have identity and static
configuration (03 §10: "Aircraft가 State를 가지고 있는 것이 아니라
WorldState 안에 AircraftState가 존재한다").

    WorldState
    ├── tick, time
    ├── entity_states     {entity id -> state}  (AircraftState)
    └── metadata          scenario / seed / position ...

History: frozen snapshots (StateSnapshot) are kept at a fixed
interval; a snapshot never changes after it is taken (03: Immutable
History). The complete history is reproducible from the session log
(replay.replay_session).
"""

from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Mapping
from uuid import UUID


@dataclass(frozen=True, slots=True)
class StateSnapshot:
    """Immutable copy of the world state at one tick."""

    tick: int
    time: float
    entity_states: Mapping[UUID, Any]
    metadata: Mapping[str, Any]

    def state_of(self, entity_id: UUID) -> Any | None:
        return self.entity_states.get(entity_id)


@dataclass(slots=True)
class WorldState:
    tick: int = 0
    time: float = 0.0
    entity_states: dict[UUID, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def state_of(self, entity_id: UUID) -> Any | None:
        return self.entity_states.get(entity_id)

    def snapshot(self) -> StateSnapshot:
        return StateSnapshot(
            tick=self.tick,
            time=self.time,
            entity_states=MappingProxyType(deepcopy(self.entity_states)),
            metadata=MappingProxyType(dict(self.metadata)),
        )

    def clear(self) -> None:
        self.entity_states.clear()
        self.tick = 0
        self.time = 0.0


@dataclass(slots=True)
class StateHistory:
    """
    Snapshots every `interval_s` of simulation time (bounded).
    """

    interval_s: float = 4.0
    max_snapshots: int = 1800          # 2 h at 4 s
    snapshots: deque = field(default_factory=deque)
    _next: float = 0.0

    def record(self, state: WorldState) -> None:
        """Snapshot at every multiple of interval_s."""
        if self._next == 0.0:
            self._next = self.interval_s
        if state.time + 1e-9 < self._next:
            return
        while self._next <= state.time + 1e-9:
            self._next += self.interval_s
        self.snapshots.append(state.snapshot())
        while len(self.snapshots) > self.max_snapshots:
            self.snapshots.popleft()

    def at(self, time: float) -> StateSnapshot | None:
        """Latest snapshot at or before `time`."""
        best = None
        for snapshot in self.snapshots:
            if snapshot.time <= time + 1e-9:
                best = snapshot
            else:
                break
        return best

    def clear(self) -> None:
        self.snapshots.clear()
        self._next = 0.0
