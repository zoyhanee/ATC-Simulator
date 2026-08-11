from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from uuid import UUID

from commands.authority import ControlAuthority
from commands.command_processor import CommandProcessor
from commands.command_queue import CommandQueue
from commands.command_result import CommandResult
from conflict.conflict_detector import ConflictDetector
from conflict.conflict_result import ConflictResult
from controller.base_controller import BaseController
from controller.controller_runner import ControllerRunner
from knowledge.aircraft_state import AircraftState
from navigation.navigation_follower import NavigationFollower
from navigation.route_tracker import RouteTracker
from physics.aircraft_dynamics import AircraftDynamics
from runtime.clock import SimulationClock
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.observation import Observation
from runtime.scheduler import Scheduler
from runtime.simulation_result import SimulationResult
from runtime.simulation_step_result import SimulationStepResult
from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.scenario_result import ScenarioResult
from scoring.score_result import ScoreResult
from scoring.scoring_engine import ScoringEngine


@dataclass(slots=True)
class SimulationEngine:
    """
    Central runtime orchestrator.

    The SimulationEngine advances simulation time and
    coordinates all runtime subsystems.
    """

    world: World

    scenario: BaseScenario | None = None

    clock: SimulationClock = field(
        default_factory=SimulationClock,
    )

    conflict_detector: ConflictDetector = field(
        default_factory=ConflictDetector,
    )

    scoring_engine: ScoringEngine = field(
        default_factory=ScoringEngine,
    )

    controllers: list[BaseController] = field(
        default_factory=list,
    )

    scheduler: Scheduler = field(
        init=False,
    )

    event_processor: EventProcessor = field(
        init=False,
    )

    command_processor: CommandProcessor = field(
        init=False,
    )

    command_queue: CommandQueue = field(
        init=False,
    )

    last_command_results: list[CommandResult] = field(
        default_factory=list,
        init=False,
    )

    controller_runner: ControllerRunner | None = field(
        default=None,
        init=False,
    )

    def __post_init__(self) -> None:
        """
        Initialize runtime subsystems.
        """

        self.scheduler = Scheduler(
            self.clock,
        )

        self.event_processor = EventProcessor(
            self.world,
        )

        self.command_processor = CommandProcessor(
            world=self.world,
            authority=ControlAuthority(
                aircraft_ids=set(),
            ),
        )

        self.command_queue = CommandQueue()

        self._initialize_scenario()
        self._initialize_controller()

    def tick(self) -> SimulationStepResult:
        """
        Advance the simulation by one tick.
        """

        self.clock.advance()

        self._update_scenario()

        observation = self._run_controller()

        self._update_navigation()

        self._process_commands()

        processed_events = self._process_events()

        self._update_physics()

        conflicts = self._detect_conflicts()

        score_result = self._update_score(
            conflicts,
        )

        scenario_result = self._get_scenario_result()

        return self._build_step_result(
            processed_events=processed_events,
            conflicts=conflicts,
            score_result=score_result,
            scenario_result=scenario_result,
            observation=observation,
        )

    def _initialize_scenario(self) -> None:
        """
        Initialize the active scenario.
        """

        if self.scenario is None:
            return

        self.scenario.initialize(
            self.world,
        )

    def _initialize_controller(self) -> None:
        """
        Initialize the controller runner.
        """

        if not self.controllers:
            return

        self.controller_runner = ControllerRunner(
            controllers=self.controllers,
            command_queue=self.command_queue,
        )

    def _update_scenario(self) -> None:
        """
        Update the active scenario.
        """

        if self.scenario is None:
            return

        self.scenario.update(
            world=self.world,
            simulation_time=float(
                self.clock.tick,
            ),
        )

    def _run_controller(self) -> Observation:
        """
        Create the current observation and run the active controllers.
        """

        aircraft_states = (
            self._create_aircraft_state_snapshot()
        )

        observation = self._create_observation(
            aircraft_states,
        )

        if self.controller_runner is not None:
            self.controller_runner.run(
                observation,
            )

        return observation

    def _process_commands(self) -> None:
        """
        Process all queued commands.

        Command processing stops immediately when a command
        raises an exception. The failed command is removed
        from the queue, and its failure result is recorded.
        """

        self.last_command_results.clear()

        while not self.command_queue.empty():
            command = self.command_queue.pop()

            try:
                result = self.command_processor.process(
                    command,
                )
            except Exception as exc:
                self.last_command_results.append(
                    CommandResult(
                        success=False,
                        command=command,
                        error=str(exc),
                    )
                )
                raise

            self.last_command_results.append(
                result,
            )

    def _process_events(self) -> list[BaseEvent]:
        """
        Process all scheduled events.
        """

        scheduled_events = (
            self.scheduler.pop_ready_events()
        )

        processed_events: list[BaseEvent] = []

        for scheduled in scheduled_events:
            self.event_processor.process(
                scheduled.event,
            )

            processed_events.append(
                scheduled.event,
            )

        return processed_events

    def _update_navigation(self) -> None:
        """
        Update all navigation systems.
        """

        RouteTracker.update_world(
            self.world,
        )

        NavigationFollower.update_world(
            self.world,
        )

    def _update_physics(self) -> None:
        """
        Update all aircraft dynamics.
        """

        AircraftDynamics.update_world(
            world=self.world,
            dt=1.0,
        )

    def _detect_conflicts(
        self,
    ) -> list[ConflictResult]:
        """
        Detect separation conflicts in the current world state.
        """

        return self.conflict_detector.detect(
            self.world,
        )

    def _update_score(
        self,
        conflicts: list[ConflictResult],
    ) -> ScoreResult:
        """
        Update the simulation score using conflicts
        detected during the current tick.
        """

        return self.scoring_engine.evaluate(
            conflicts,
        )

    def _get_scenario_result(
        self,
    ) -> ScenarioResult | None:
        """
        Return the current scenario result.

        Returns None when no scenario is active.
        """

        if self.scenario is None:
            return None

        return self.scenario.result(
            self.world,
        )

    def _build_step_result(
        self,
        processed_events: list[BaseEvent],
        conflicts: list[ConflictResult],
        score_result: ScoreResult,
        scenario_result: ScenarioResult | None,
        observation: Observation | None,
    ) -> SimulationStepResult:
        """
        Build the result produced by the current simulation tick.
        """

        aircraft_states = (
            self._create_aircraft_state_snapshot()
        )

        return SimulationStepResult(
            tick=self.clock.tick,
            events=processed_events,
            command_results=self.last_command_results.copy(),
            conflicts=conflicts,
            aircraft_states=aircraft_states,
            score_result=score_result,
            scenario_result=scenario_result,
            observation=observation,
        )

    def result(self) -> SimulationResult:
        """
        Create the current simulation result.
        """

        scenario_result = self._get_scenario_result()

        if scenario_result is None:
            return SimulationResult(
                final_score=self.scoring_engine.score,
            )

        return SimulationResult(
            final_score=self.scoring_engine.score,
            scenario_result=scenario_result,
        )

    def is_finished(self) -> bool:
        """
        Return True when the simulation has finished.
        """

        return self.result().completed

    def reset(self) -> None:
        """
        Reset the simulation runtime.
        """

        self.clock.reset()
        self.scheduler.clear()
        self.command_queue.clear()
        self.last_command_results.clear()
        self.scoring_engine.reset()
        
        self.world.clear()

        if self.scenario is not None:
            self.scenario.reset(
                self.world,
            )

    def _create_aircraft_state_snapshot(
        self,
    ) -> dict[UUID, AircraftState]:
        """
        Create a snapshot of all aircraft states.
        """

        return {
            aircraft.id: deepcopy(aircraft.state)
            for aircraft in self.world.aircraft()
        }

    def _create_observation(
        self,
        aircraft_states: dict[UUID, AircraftState],
    ) -> Observation:
        """
        Create an observation from the current simulation state.
        """

        return Observation(
            tick=self.clock.tick,
            aircraft_states=aircraft_states,
        )