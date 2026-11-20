from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from runtime.event import BaseEvent


class EventKind:
    """
    Domain event kinds recorded in the session log / dataset.
    """

    AIRCRAFT_SPAWNED = "AIRCRAFT_SPAWNED"
    AIRCRAFT_REMOVED = "AIRCRAFT_REMOVED"
    HANDOFF_OFFERED = "HANDOFF_OFFERED"
    HANDOFF_ACCEPTED = "HANDOFF_ACCEPTED"
    COMMAND_EXECUTED = "COMMAND_EXECUTED"
    COMMAND_REJECTED = "COMMAND_REJECTED"
    MOA_DELAY_REPORTED = "MOA_DELAY_REPORTED"
    MOA_RELEASED = "MOA_RELEASED"
    MOA_REASSIGNED = "MOA_REASSIGNED"
    MISSION_STARTED = "MISSION_STARTED"
    MISSION_COMPLETED = "MISSION_COMPLETED"
    HOLDING_STARTED = "HOLDING_STARTED"
    LOSS_OF_SEPARATION = "LOSS_OF_SEPARATION"
    SEPARATION_RESTORED = "SEPARATION_RESTORED"
    CONFLICT_PREDICTED = "CONFLICT_PREDICTED"
    ACTIVE_RUNWAY_CHANGED = "ACTIVE_RUNWAY_CHANGED"
    LIVE_TRAFFIC_SNAPSHOT = "LIVE_TRAFFIC_SNAPSHOT"
    TRACK_IDENTITY_CHANGED = "TRACK_IDENTITY_CHANGED"


@dataclass(slots=True)
class SimEvent(BaseEvent):
    """
    Generic, serialisable domain event.

    `sim_time` (seconds) is the authoritative timestamp; the
    inherited wall-clock `created_at` is informational only and
    is excluded from recorded datasets for determinism.
    """

    kind: str = ""

    sim_time: float = 0.0

    data: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        return {
            "type": "event",
            "tick": self.tick,
            "time": round(self.sim_time, 3),
            "kind": self.kind,
            "source": self.source,
            "data": self.data,
        }
