"""
The result of one simulation tick, and each side's part of it (phase
0-6c5f): the core's (CoreStepResult, from runtime.core_engine.CoreEngine)
and the simulator's (TruthStepResult, from sim.engine.SimulatorEngine).
The recorder's core part reads only the first, its truth part only the
second (recording.parts); the coordinator joins them into the
SimulationStepResult the console, the agents and the tests read.
"""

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


# BaseEvent.origin of the simulator's events (runtime.sim_event.SimEvent.origin)
SIMULATOR_ORIGIN = "sim"


def is_simulator_event(event) -> bool:
    """Whether the simulator made the event (origin "sim"); any other origin is the core's."""
    return getattr(event, "origin", "core") == SIMULATOR_ORIGIN


@dataclass(frozen=True, slots=True)
class CoreStepResult:
    """
    The core's side of one tick: its events, the command results, the air
    picture it showed and its flight data.
    """

    tick: int

    time: float

    # the core's events (not the simulator's), in the order the core numbered them
    events: list[BaseEvent] = field(default_factory=list)

    command_results: list[CommandResult] = field(default_factory=list)

    observation: Observation | None = None

    # the core's flight data (owner, offer, identity, MOAs; recording.track_info.
    # core_flight_data) of every track it sees and every flight it holds
    flight_data: dict[UUID, dict[str, Any]] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TruthStepResult:
    """
    The simulator's side of one tick (ground truth): its events, the
    losses of separation, the true state and simulated data of every
    aircraft, the score and the scenario result.
    """

    tick: int

    time: float

    # the simulator's events, in the order the core numbered them (in a session its own, with the ids read
    # back from EVENTS, phase 0-6c5h)
    events: list[BaseEvent] = field(default_factory=list)

    conflicts: list[ConflictResult] = field(default_factory=list)

    aircraft_states: dict[UUID, AircraftState] = field(default_factory=dict)

    # the simulator's data of every aircraft (callsign, type, nav mode, ADS-B report ...)
    track_info: dict[UUID, Any] = field(default_factory=dict)

    score_result: ScoreResult | None = None

    scenario_result: ScenarioResult | None = None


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

    # each side's part (None in a result built by hand); the fields above repeat them
    core: CoreStepResult | None = field(default=None, repr=False, compare=False)

    truth: TruthStepResult | None = field(default=None, repr=False, compare=False)

    @classmethod
    def join(cls, core: CoreStepResult, truth: TruthStepResult,
             events: list[BaseEvent]) -> SimulationStepResult:
        """
        Both sides' parts of a tick; `events` are both sides' events in the engine's order (with the core in a
        process of its own, the simulator's only, as the core numbered them, 0-6c6e).
        """
        return cls(
            tick=core.tick,
            events=events,
            command_results=core.command_results,
            conflicts=truth.conflicts,
            aircraft_states=truth.aircraft_states,
            observation=core.observation,
            track_info=truth.track_info,
            flight_data=core.flight_data,
            score_result=truth.score_result,
            scenario_result=truth.scenario_result,
            core=core,
            truth=truth,
        )
