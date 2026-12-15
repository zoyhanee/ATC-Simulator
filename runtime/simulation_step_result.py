from __future__ import annotations

from typing import Any

from dataclasses import dataclass, field
from uuid import UUID

from commands.command_result import CommandResult
from conflict.conflict_result import ConflictResult
from knowledge.aircraft_state import AircraftState
from runtime.event import BaseEvent
from runtime.observation import Observation
from scenario.scenario_result import ScenarioResult
from scoring.score_result import ScoreResult


@dataclass(frozen=True, slots=True)
class SimulationStepResult:
    """
    Result produced by one simulation tick.
    """

    tick: int

    events: list[BaseEvent] = field(
        default_factory=list,
    )

    command_results: list[CommandResult] = field(
        default_factory=list,
    )

    conflicts: list[ConflictResult] = field(
        default_factory=list,
    )

    aircraft_states: dict[UUID, AircraftState] = field(
        default_factory=dict,
    )

    observation: Observation | None = None

    # the simulator's data of every aircraft (ground truth: callsign, type,
    # nav mode, ADS-B report ...; recorder / analysis)
    track_info: dict[UUID, Any] = field(default_factory=dict)

    # the core's flight data (owner, offer, identity, MOAs; recording.track_info.
    # core_flight_data) of every track it sees and every flight it holds
    flight_data: dict[UUID, dict[str, Any]] = field(default_factory=dict)

    score_result: ScoreResult | None = None

    scenario_result: ScenarioResult | None = None