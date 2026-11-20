from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

from commands.authority import ControlAuthority
from commands.base_command import BaseCommand
from commands.command_processor import CommandProcessor
from commands.command_queue import CommandQueue
from commands.command_result import CommandResult
from conflict.conflict_detector import ConflictDetector
from conflict.conflict_result import ConflictResult
from conflict.prediction import ConflictPredictor, PredictedConflict
from controller.base_controller import BaseController
from controller.controller_runner import ControllerRunner
from knowledge.aircraft_state import AircraftState
from knowledge.nav_mode import NavMode
from navigation.navigation_follower import NavigationFollower
from navigation.route_tracker import RouteTracker
from physics.aircraft_dynamics import AircraftDynamics
from runtime.clock import SimulationClock
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.observation import Observation
from runtime.scheduler import Scheduler
from runtime.sim_event import EventKind, SimEvent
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

    Tick order
    ----------
    1. advance clock (dt = clock.delta_time seconds)
    2. scenario update (spawns)
    3. operations update (counterpart positions, MOA board)
    4. observation -> controllers (AI) decide -> command queue
    5. command processing (validate, authorize, execute;
       failures are recorded, never abort the tick)
    6. guidance (route tracking, navigation / holding)
    7. dynamics (turn / climb / acceleration limits, position)
    8. conflict detection (loss of separation) and prediction
    9. scoring, events, step result (+ optional recorder)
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

    conflict_predictor: ConflictPredictor = field(
        default_factory=ConflictPredictor,
    )

    # Optional callable(step_result) e.g. a JSONL session recorder.
    recorder: Callable[[SimulationStepResult], None] | None = None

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

    last_predictions: list[PredictedConflict] = field(
        default_factory=list,
        init=False,
    )

    last_conflicts: list[ConflictResult] = field(
        default_factory=list,
        init=False,
    )

    controller_runner: ControllerRunner | None = field(
        default=None,
        init=False,
    )

    _predicted_pairs: set = field(
        default_factory=set,
        init=False,
    )

    def __post_init__(self) -> None:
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

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def time(self) -> float:
        """
        Simulation time in seconds.
        """

        return self.clock.time

    @property
    def operations(self) -> Any | None:
        return self.world.operations

    def submit_command(self, command: BaseCommand) -> None:
        """
        Queue a command from an external controller (e.g. the GUI).
        It is processed during the next tick.
        """

        self.command_queue.push(command)

    def set_controllers(self, controllers: list[BaseController]) -> None:
        self.controllers = list(controllers)
        self.controller_runner = None
        self._initialize_controller()

    def tick(self) -> SimulationStepResult:
        """
        Advance the simulation by one tick.
        """

        self.clock.advance()
        dt = self.clock.delta_time

        self._update_scenario()

        self._update_operations(dt)

        self._grant_scenario_authority()

        observation = self._run_controller()

        self._process_commands()

        processed_events = self._process_events()

        self._update_navigation(dt)

        self._update_physics(dt)

        conflicts = self._detect_conflicts()

        self._predict_conflicts()

        domain_events = self.world.drain_events()

        score_result = self._update_score(
            conflicts,
            domain_events,
            dt,
        )

        scenario_result = self._get_scenario_result()

        result = self._build_step_result(
            processed_events=processed_events + domain_events,
            conflicts=conflicts,
            score_result=score_result,
            scenario_result=scenario_result,
            observation=observation,
        )

        if self.recorder is not None:
            self.recorder(result)

        return result

    # ------------------------------------------------------------------
    # Initialisation
    # ------------------------------------------------------------------

    def _initialize_scenario(self) -> None:
        if self.scenario is None:
            return

        self.scenario.initialize(
            self.world,
        )
        self._bind_operations()

    def _bind_operations(self) -> None:
        operations = self.world.operations

        if operations is None:
            return

        authority = self.command_processor.authority
        trainee = operations.trainee_position

        def on_change(aircraft_id: UUID, owner: str) -> None:
            if owner == trainee:
                authority.grant(aircraft_id)
            else:
                authority.revoke(aircraft_id)

        operations.handoff.set_callback(on_change)

    def _initialize_controller(self) -> None:
        if not self.controllers:
            return

        self.controller_runner = ControllerRunner(
            controllers=self.controllers,
            command_queue=self.command_queue,
        )

    # ------------------------------------------------------------------
    # Tick steps
    # ------------------------------------------------------------------

    def _update_scenario(self) -> None:
        if self.scenario is None:
            return

        self.scenario.update(
            world=self.world,
            simulation_time=self.clock.time,
        )

    def _update_operations(self, dt: float) -> None:
        operations = self.world.operations

        if operations is None:
            return

        operations.update(
            self.world,
            now=self.clock.time,
            tick=self.clock.tick,
            dt=dt,
        )

    def _grant_scenario_authority(self) -> None:
        """
        Legacy scenarios without hand-off procedures give the
        controller authority over every aircraft.
        """

        if self.scenario is None or self.world.operations is not None:
            return

        if not getattr(self.scenario, "grants_authority_on_spawn", True):
            return

        for aircraft in self.world.aircraft():
            self.command_processor.authority.grant(aircraft.id)

    def _run_controller(self) -> Observation:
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
        Process all queued commands. A failing command is recorded
        as a failed CommandResult (and a COMMAND_REJECTED event);
        processing continues with the next command.
        """

        self.last_command_results.clear()

        while not self.command_queue.empty():
            command = self.command_queue.pop()

            try:
                result = self.command_processor.process(
                    command,
                )
            except Exception as exc:  # noqa: BLE001 - recorded
                result = CommandResult(
                    success=False,
                    command=command,
                    error=str(exc),
                )

            self.last_command_results.append(result)
            self._emit_command_event(result)

    def _emit_command_event(self, result: CommandResult) -> None:
        command = result.command
        operations = self.world.operations
        callsign = None
        aircraft_id = getattr(command, "aircraft_id", None)

        if operations is not None and aircraft_id is not None:
            callsign = operations.callsign_for(aircraft_id)
        elif aircraft_id is not None:
            entity = self.world.get_entity(aircraft_id)
            callsign = getattr(entity, "callsign", None)

        params = {}
        parameters = getattr(command, "parameters", None)
        if callable(parameters):
            params = parameters()

        self.world.emit(
            SimEvent(
                tick=self.clock.tick,
                kind=(
                    EventKind.COMMAND_EXECUTED
                    if result.success
                    else EventKind.COMMAND_REJECTED
                ),
                sim_time=self.clock.time,
                source=getattr(command, "issuer", None),
                data={
                    "callsign": callsign,
                    "command": type(command).__name__,
                    "origin": getattr(command, "origin", None),
                    "params": params,
                    "error": result.error,
                },
            )
        )

    def _process_events(self) -> list[BaseEvent]:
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

    def _update_navigation(self, dt: float = 1.0) -> None:
        RouteTracker.update_world(
            self.world,
        )

        NavigationFollower.update_world(
            self.world,
            dt,
        )

    def _update_physics(self, dt: float = 1.0) -> None:
        AircraftDynamics.update_world(
            world=self.world,
            dt=dt,
        )

    def _excluded_pairs(self) -> set[frozenset]:
        """
        Pairs excluded from separation monitoring: sorties that are
        both under weapons control are separated by their MOA blocks.
        """

        operations = self.world.operations

        if operations is None:
            return set()

        mission = [
            aircraft.id
            for aircraft in self.world.aircraft()
            if str(operations.handoff.owner(aircraft.id) or "").startswith("WC-")
        ]

        return {
            frozenset((a, b))
            for index, a in enumerate(mission)
            for b in mission[index + 1:]
        }

    def _detect_conflicts(
        self,
    ) -> list[ConflictResult]:
        conflicts = self.conflict_detector.detect(
            self.world,
        )

        excluded = self._excluded_pairs()

        if excluded:
            conflicts = [
                conflict
                for conflict in conflicts
                if frozenset(
                    (conflict.first_aircraft_id, conflict.second_aircraft_id)
                ) not in excluded
            ]

        self._emit_separation_events(conflicts)
        self.last_conflicts = conflicts
        return conflicts

    def _emit_separation_events(self, conflicts: list[ConflictResult]) -> None:
        previous = {
            frozenset((c.first_aircraft_id, c.second_aircraft_id))
            for c in self.last_conflicts
        }
        current = {
            frozenset((c.first_aircraft_id, c.second_aircraft_id)): c
            for c in conflicts
        }

        for pair, conflict in current.items():
            if pair in previous:
                continue
            self.world.emit(
                SimEvent(
                    tick=self.clock.tick,
                    kind=EventKind.LOSS_OF_SEPARATION,
                    sim_time=self.clock.time,
                    data={
                        "callsigns": self._pair_callsigns(pair),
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
            self.world.emit(
                SimEvent(
                    tick=self.clock.tick,
                    kind=EventKind.SEPARATION_RESTORED,
                    sim_time=self.clock.time,
                    data={"callsigns": self._pair_callsigns(pair)},
                )
            )

    def _pair_callsigns(self, pair: frozenset) -> list[str]:
        names = []
        for aircraft_id in pair:
            entity = self.world.get_entity(aircraft_id)
            names.append(getattr(entity, "callsign", str(aircraft_id)[:8]))
        return sorted(names)

    def _predict_conflicts(self) -> None:
        aircraft = list(self.world.aircraft())
        excluded = self._excluded_pairs() | {
            frozenset((c.first_aircraft_id, c.second_aircraft_id))
            for c in self.last_conflicts
        }
        predictions = self.conflict_predictor.predict(
            aircraft,
            exclude=excluded,
        )
        self.last_predictions = predictions

        pairs = {
            frozenset((p.first_aircraft_id, p.second_aircraft_id)): p
            for p in predictions
        }
        for pair, prediction in pairs.items():
            if pair in self._predicted_pairs:
                continue
            self.world.emit(
                SimEvent(
                    tick=self.clock.tick,
                    kind=EventKind.CONFLICT_PREDICTED,
                    sim_time=self.clock.time,
                    data={
                        "callsigns": self._pair_callsigns(pair),
                        "time_to_los_s": round(prediction.time_to_los_s, 0),
                        "cpa_nm": round(prediction.cpa_distance_nm, 2),
                    },
                )
            )
        self._predicted_pairs = set(pairs)

    def _update_score(
        self,
        conflicts: list[ConflictResult],
        events: list[Any] | None = None,
        dt: float = 1.0,
    ) -> ScoreResult:
        operations = self.world.operations

        if operations is None:
            return self.scoring_engine.evaluate(
                conflicts,
            )

        trainee = operations.trainee_position
        holding = sum(
            1
            for aircraft in self.world.aircraft()
            if aircraft.nav_mode is NavMode.HOLD
            and operations.handoff.owner(aircraft.id) == trainee
        )

        return self.scoring_engine.evaluate_step(
            conflicts,
            events or [],
            dt,
            holding_aircraft=holding,
            trainee_position=trainee,
        )

    def _get_scenario_result(
        self,
    ) -> ScenarioResult | None:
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
        return self.result().completed

    def reset(self) -> None:
        """
        Reset the runtime and re-initialise the scenario.
        """

        self.clock.reset()
        self.scheduler.clear()
        self.command_queue.clear()
        self.last_command_results.clear()
        self.last_conflicts = []
        self.last_predictions = []
        self._predicted_pairs = set()
        self.scoring_engine.reset()
        self.command_processor.authority.aircraft_ids.clear()

        self.world.clear()
        self.world.operations = None

        if self.scenario is not None:
            self.scenario.reset(
                self.world,
            )
            self.scenario.initialize(
                self.world,
            )
            self._bind_operations()

        for controller in self.controllers:
            reset = getattr(controller, "reset", None)
            if callable(reset):
                reset()

    # ------------------------------------------------------------------
    # Snapshots
    # ------------------------------------------------------------------

    def _create_aircraft_state_snapshot(
        self,
    ) -> dict[UUID, AircraftState]:
        return {
            aircraft.id: deepcopy(aircraft.state)
            for aircraft in self.world.aircraft()
        }

    def _create_observation(
        self,
        aircraft_states: dict[UUID, AircraftState],
    ) -> Observation:
        operations = self.world.operations

        if operations is None:
            return Observation(
                tick=self.clock.tick,
                aircraft_states=aircraft_states,
                time=self.clock.time,
            )

        tracks = {
            aircraft.id: operations.track_info(aircraft)
            for aircraft in self.world.aircraft()
        }

        return Observation(
            tick=self.clock.tick,
            aircraft_states=aircraft_states,
            time=self.clock.time,
            position=operations.trainee_position,
            tracks=tracks,
            moa_status=operations.board.snapshot(),
            alerts=list(self.last_predictions),
            losses=list(self.last_conflicts),
        )
