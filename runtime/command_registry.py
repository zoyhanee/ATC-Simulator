"""
Command records and lifecycle (ontology 07).

Every processed command gets a CommandRecord:

    command_id  "<tick>.c<n>" (deterministic)
    command_type, issuer, receiver, target (callsign), objective
    (from its decision), priority, parameters, status, created tick

Lifecycle

    VALIDATED -> ISSUED -> ACKNOWLEDGED -> EXECUTING -> COMPLETED
    VALIDATED -> REJECTED                      (validation failed)
    ISSUED / EXECUTING -> CANCELLED            (superseded)

Read-back is not modelled: a valid command is issued and acknowledged
in the tick it is processed (COMMAND_EXECUTED). EXECUTING starts with
the first motion it causes (turn / climb / descent / speed change);
COMPLETED when its target is reached (COMMAND_COMPLETED). Hand-off,
reassignment, identification and other instant commands complete in
the same tick. The draft stage is the console's pending clearance.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

FLIGHT_COMMANDS = {
    "HeadingCommand", "AltitudeCommand", "SpeedCommand", "ResumeCruiseCommand", "DirectToCommand",
    "HoldCommand", "ResumeNavigationCommand", "VerticalSpeedCommand", "ReassignMOACommand",
    "CommitCommand", "CancelCommitCommand",
}
CONTINUOUS = {
    "HeadingCommand", "AltitudeCommand", "SpeedCommand", "ResumeCruiseCommand", "DirectToCommand",
}
PRIORITY_BY_OBJECTIVE = {"SEPARATION": "HIGH", "COMMIT": "HIGH"}


@dataclass
class CommandRecord:
    command_id: str
    command_type: str
    issuer: str | None
    receiver: str | None
    target: str | None
    objective: str | None
    priority: str
    parameters: dict[str, Any]
    created_tick: int
    created_time: float
    decision_id: str | None = None
    event_id: str | None = None
    status: str = "VALIDATED"
    history: list = field(default_factory=list)      # (status, tick)

    def set_status(self, status: str, tick: int) -> None:
        self.status = status
        self.history.append((status, tick))

    def to_data(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "receiver": self.receiver,
            "objective": self.objective,
            "priority": self.priority,
            "status": self.status,
        }


@dataclass
class CommandRegistry:
    records: dict[str, CommandRecord] = field(default_factory=dict)
    by_event: dict[str, str] = field(default_factory=dict)
    _tick: int = -1
    _seq: int = 0

    def reset(self) -> None:
        self.records.clear()
        self.by_event.clear()
        self._tick, self._seq = -1, 0

    def new_id(self, tick: int) -> str:
        if tick != self._tick:
            self._tick, self._seq = tick, 0
        self._seq += 1
        return f"{tick}.c{self._seq}"

    def peek_id(self, tick: int) -> str:
        """The id new_id(tick) will give next (ClearanceIssued carries it)."""
        seq = self._seq + 1 if tick == self._tick else 1
        return f"{tick}.c{seq}"

    def create(self, command, tick: int, time: float, callsign: str | None, receiver: str | None,
               objective: str | None, parameters: dict) -> CommandRecord:
        record = CommandRecord(
            command_id=self.new_id(tick),
            command_type=type(command).__name__,
            issuer=getattr(command, "issuer", None),
            receiver=receiver,
            target=callsign,
            objective=objective,
            priority=PRIORITY_BY_OBJECTIVE.get(objective or "", "NORMAL"),
            parameters=parameters,
            created_tick=tick,
            created_time=time,
            decision_id=getattr(command, "decision_id", None),
        )
        record.history.append(("VALIDATED", tick))
        self.records[record.command_id] = record
        command.command_id = record.command_id
        return record

    def link_event(self, record: CommandRecord, event_id: str) -> None:
        record.event_id = event_id
        self.by_event[event_id] = record.command_id

    def for_event(self, event_id: str | None) -> CommandRecord | None:
        command_id = self.by_event.get(event_id or "")
        return self.records.get(command_id) if command_id else None

    def counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for record in self.records.values():
            counts[record.status] = counts.get(record.status, 0) + 1
        return counts
