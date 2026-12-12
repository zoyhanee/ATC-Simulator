"""
Decision record (ontology 06).

A Decision is the agent's judgement: from an observation, toward an
objective, choosing among candidate commands, with a rationale and a
confidence. It is recorded as a DECISION_MADE event; the commands it
produced carry its id, and their COMMAND_EXECUTED events name the
decision event as their cause:

    DECISION_MADE (FALCON A: MOA_REASSIGNMENT, wait 12 min > 10)
        -> COMMAND_EXECUTED ReassignMOA      cause = decision
        -> COMMAND_EXECUTED DirectTo         cause = decision
        -> TURN_STARTED ...                  cause = command

Objectives (WAO): ACCEPT_HANDOFF, TRANSIT, SEPARATION, HOLD_FOR_MOA,
MOA_REASSIGNMENT, HANDOFF, IDENTIFICATION, VECTOR (other).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

OBJECTIVES = (
    "ACCEPT_HANDOFF", "TRANSIT", "SEPARATION", "HOLD_FOR_MOA",
    "MOA_REASSIGNMENT", "HANDOFF", "IDENTIFICATION", "VECTOR",
    "CDCM", "COMMIT",
)


@dataclass(slots=True)
class Candidate:
    option: str                    # e.g. "HOLD M1-HL", "REASSIGN MOA 19H"
    feasible: bool = True
    score: float | None = None     # lower is better (e.g. delay s)
    note: str = ""

    def to_data(self) -> dict[str, Any]:
        data = {"option": self.option, "feasible": self.feasible}
        if self.score is not None:
            data["score"] = round(self.score, 1)
        if self.note:
            data["note"] = self.note
        return data


@dataclass(slots=True)
class Decision:
    decision_id: str
    decision_maker: str            # position / agent, e.g. "RuleBasedWAO@WAO1", "HUMAN@WAO1"
    target: str | None             # callsign
    objective: str
    rationale: str
    observation_id: str | None = None
    candidates: list[Candidate] = field(default_factory=list)
    selected: list[str] = field(default_factory=list)       # command summaries
    confidence: float | None = None
    situation: dict[str, Any] = field(default_factory=dict)
    tick: int = 0
    time: float = 0.0

    def to_data(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "decision_maker": self.decision_maker,
            "callsign": self.target,
            "objective": self.objective,
            "rationale": self.rationale,
            "observation_id": self.observation_id,
            "candidates": [c.to_data() for c in self.candidates],
            "selected": list(self.selected),
            "confidence": None if self.confidence is None else round(self.confidence, 2),
            "situation": self.situation,
        }

    @classmethod
    def from_data(cls, data: dict[str, Any], tick: int = 0, time: float = 0.0) -> "Decision":
        return cls(
            decision_id=data["decision_id"], decision_maker=data["decision_maker"], target=data.get("callsign"),
            objective=data["objective"], rationale=data.get("rationale", ""),
            observation_id=data.get("observation_id"),
            candidates=[Candidate(c["option"], c.get("feasible", True), c.get("score"), c.get("note", ""))
                        for c in data.get("candidates", [])],
            selected=list(data.get("selected", [])), confidence=data.get("confidence"),
            situation=dict(data.get("situation") or {}), tick=tick, time=time,
        )


def summarize(command) -> str:
    """Short text of a command for the decision record."""
    name = type(command).__name__.replace("Command", "")
    params = command.parameters() if hasattr(command, "parameters") else {}
    parts = []
    for key, value in params.items():
        if value is None or key in ("reason",):
            continue
        if isinstance(value, dict) and "identifier" in value:
            value = value["identifier"]
        parts.append(f"{key}={value}")
    return f"{name}({', '.join(parts)})"
