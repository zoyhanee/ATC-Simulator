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
    # decision record (runtime.decision) - cause of its commands
    DECISION_MADE = "DECISION_MADE"
    # command lifecycle (COMMAND_EXECUTED = issued and applied)
    COMMAND_COMPLETED = "COMMAND_COMPLETED"      # target reached
    COMMAND_SUPERSEDED = "COMMAND_SUPERSEDED"    # replaced before completion
    # aircraft state changes (continuous motion, at its boundaries)
    TURN_STARTED = "TURN_STARTED"
    HEADING_CHANGED = "HEADING_CHANGED"          # turn completed on the new heading
    CLIMB_STARTED = "CLIMB_STARTED"
    DESCENT_STARTED = "DESCENT_STARTED"
    ALTITUDE_CHANGED = "ALTITUDE_CHANGED"        # levelled off
    SPEED_CHANGED = "SPEED_CHANGED"              # new speed reached
    # environment
    WIND_CHANGED = "WIND_CHANGED"
    CONTROLLER_STAFFED = "CONTROLLER_STAFFED"
    CDCM = "CDCM"
    CDCM_OVERDUE = "CDCM_OVERDUE"
    COMMIT_ASSIGNED = "COMMIT_ASSIGNED"
    COMMIT_CANCELLED = "COMMIT_CANCELLED"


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

    # entity the event is about (callsign / MOA / base)
    target: str | None = None

    # deterministic id "<tick>.<n>" assigned by World.emit
    id: str = ""

    # id of the event that caused this one (e.g. the command)
    cause: str | None = None

    # who produced it: "core" (operations, commands, decisions, STCA)
    # or "sim" (simulated truth: aircraft motion, separation evaluation,
    # the ADS-B feed). Not written to the log; the recording split
    # (recording.parts, phase 0-6a) files the event in that part.
    origin: str = "core"

    # a simulator event's place in the tick as the simulator sent it
    # (v1.SimOrder's step and seq): the core keeps it when it numbers the
    # event and sends it back on its Event message, so the simulator
    # learns the id it gave (phase 0-6c5h). Not written to the log.
    order: tuple[Any, int] | None = None

    def to_record(self) -> dict[str, Any]:
        record = {
            "type": "event",
            "id": self.id,
            "tick": self.tick,
            "time": round(self.sim_time, 3),
            "kind": self.kind,
            "source": self.source,
            "target": self.target if self.target is not None else self.data.get("callsign"),
            "data": self.data,
        }
        if self.cause:
            record["cause"] = self.cause
        if self.metadata:
            record["metadata"] = self.metadata
        return record
