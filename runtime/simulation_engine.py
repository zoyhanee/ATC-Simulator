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
from conflict.prediction import ConflictPredictor, PredictedConflict, system_tracks
from controller.base_controller import BaseController
from controller.controller_runner import ControllerRunner
from knowledge.aircraft_state import AircraftState
from knowledge.nav_mode import NavMode
from navigation.navigation_follower import NavigationFollower
from navigation.route_tracker import RouteTracker
from physics.aircraft_dynamics import AircraftDynamics
from bus import InProcessBus
from runtime.clock import SimulationClock
from runtime.control_boundary import ControlBoundary
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.observation import Observation
from runtime.observation_model import PerfectObservationModel
from runtime.scheduler import Scheduler
from runtime.state_events import StateEventTracker
from runtime.command_registry import CommandRegistry, FLIGHT_COMMANDS
from runtime.state_events import AXIS as COMMAND_AXIS
from runtime.world_state import StateHistory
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

    # False: no score is kept (step results carry no score_result and
    # the final score is None). The console and headless runs start
    # with scoring off until the score rules are settled.
    scoring_enabled: bool = True

    controllers: list[BaseController] = field(
        default_factory=list,
    )

    conflict_predictor: ConflictPredictor = field(
        default_factory=ConflictPredictor,
    )

    # Optional callable(step_result) e.g. a JSONL session recorder.
    recorder: Callable[[SimulationStepResult], None] | None = None

    # message bus between the core and the simulator (phase 0-2);
    # None: an InProcessBus of the engine's own
    bus: Any = None

    # command path through the bus (runtime.control_boundary)
    control: Any = field(
        default=None,
        init=False,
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

    # STCA input: "OBSERVED" (system tracks from the observation, like a
    # real STCA) or "TRUTH"; an alert is held for stca_hold_s after the
    # last prediction (hysteresis against radar noise)
    stca_source: str = "OBSERVED"
    stca_hold_s: float = 8.0
    _alerts: dict = field(default_factory=dict, init=False)

    # what the agents perceive (runtime.observation_model); a scenario
    # may provide its own (`observation_model` attribute)
    observation_model: Any = field(
        default_factory=PerfectObservationModel,
    )

    # observation of the last tick (human console / AI)
    last_observation: Observation | None = field(
        default=None,
        init=False,
    )

    # decisions submitted by the console (human) for the next tick
    pending_decisions: list = field(default_factory=list, init=False)
    # decision id -> DECISION_MADE event id (cause of the commands)
    _decision_events: dict = field(default_factory=dict, init=False)
    # decision id -> objective (carried onto its commands)
    _decision_objectives: dict = field(default_factory=dict, init=False)

    # control position -> agent staffing it ("HUMAN@WAO1",
    # "RuleBasedWAO@WAO1"); positions not listed are simulated (SIM)
    operators: dict = field(default_factory=dict, init=False)
    # detect the trainee position's operator from the controllers
    # (replay applies the recorded CONTROLLER_STAFFED events instead)
    auto_staffing: bool = True
    # (position, agent) to staff in the next tick (replay)
    scheduled_staffing: list = field(default_factory=list, init=False)

    # every processed command and its lifecycle (runtime.command_registry)
    command_log: CommandRegistry = field(
        default_factory=CommandRegistry,
        init=False,
    )

    # immutable world-state snapshots (runtime.world_state)
    history: StateHistory = field(
        default_factory=StateHistory,
        init=False,
    )

    # state-change / command-lifecycle events (runtime.state_events)
    state_events: StateEventTracker = field(
        default_factory=StateEventTracker,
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

        if self.bus is None:
            self.bus = InProcessBus()
        self.control = ControlBoundary(
            world=self.world,
            bus=self.bus,
            processor=self.command_processor,
            registry=self.command_log,
            clock=self.clock,
        )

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
        self.world.state.tick = self.clock.tick
        self.world.state.time = self.clock.time

        self._update_scenario()

        self._update_operations(dt)

        self._grant_scenario_authority()

        self._update_staffing()

        observation = self._run_controller()

        self._process_commands()

        processed_events = self._process_events()

        self._update_navigation(dt)

        self._update_physics(dt)

        self.state_events.update(self.world, self.world.operations, self.clock.tick, self.clock.time)
        self.history.record(self.world.state)

        conflicts = self._detect_conflicts()

        self._predict_conflicts()

        # entity relationships (every radar sweep)
        self.world.relationships.maybe_update(self)
        publish = getattr(self.world.operations, "publish_flight_data", None)
        if callable(publish):
            publish(self.world)

        domain_events = self.world.drain_events()

        score_result = self._update_score(
            conflicts,
            domain_events,
            dt,
        ) if self.scoring_enabled else None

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
            checkpoint = getattr(self.recorder, "maybe_checkpoint", None)
            if callable(checkpoint):
                checkpoint(self)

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
        model = getattr(self.scenario, "observation_model", None)
        if model is not None:
            self.observation_model = model
        self.observation_model.reset()
        operations = self.world.operations
        self.world.state.metadata.update({
            "scenario": type(self.scenario).__name__,
            "position": getattr(operations, "trainee_position", None),
            "seed": getattr(operations, "seed", None),
        })
        self._bind_operations()

    def _bind_operations(self) -> None:
        operations = self.world.operations

        if operations is None:
            return

        attach = getattr(operations, "attach_bus", None)
        if callable(attach):
            attach(self.bus)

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
        self.last_observation = observation

        if self.controller_runner is not None:
            self.controller_runner.run(
                observation,
            )

        decisions = list(self.pending_decisions)
        self.pending_decisions.clear()
        if self.controller_runner is not None:
            decisions.extend(self.controller_runner.decisions)
        self._decision_events = {}
        for decision in decisions:
            self._emit_decision(decision)

        return observation

    def _update_staffing(self) -> None:
        for position, agent in self.scheduled_staffing:
            self.staff(position, agent)
        self.scheduled_staffing.clear()
        operations = self.world.operations
        if not self.auto_staffing or operations is None or not operations.trainee_position:
            return
        position = operations.trainee_position
        agent = f"HUMAN@{position}"
        for controller in self.controllers:
            if getattr(controller, "position", None) == position and getattr(controller, "enabled", True):
                agent = f"{type(controller).__name__}@{position}"
                break
        if self.operators.get(position) != agent:
            self.staff(position, agent)

    def staff(self, position: str, agent: str) -> None:
        """
        `agent` takes over control position `position`
        (CONTROLLER_STAFFED; relationship Agent staffs Controller).
        """

        previous = self.operators.get(position)
        self.operators[position] = agent
        self.world.emit(SimEvent(
            tick=self.clock.tick,
            kind=EventKind.CONTROLLER_STAFFED,
            sim_time=self.clock.time,
            source=agent,
            target=position,
            data={"position": position, "agent": agent, "previous": previous,
                  "type": "HUMAN" if agent.startswith("HUMAN@") else "AI"},
        ))

    def submit_decision(self, decision) -> None:
        """
        Record a decision (runtime.decision.Decision) made outside the
        controllers (human console); its commands carry decision_id.
        """

        self.pending_decisions.append(decision)

    def _emit_decision(self, decision) -> None:
        event = self.world.emit(SimEvent(
            tick=self.clock.tick,
            kind=EventKind.DECISION_MADE,
            sim_time=self.clock.time,
            source=decision.decision_maker,
            target=decision.target,
            data=decision.to_data(),
        ))
        self._decision_events[decision.decision_id] = event.id
        self._decision_objectives[decision.decision_id] = decision.objective

    def _process_commands(self) -> None:
        """
        Process all queued commands through the control boundary
        (runtime.control_boundary, phase 0-2 slice B): each is sent to
        the core as a ControlInput message and handled as decoded from
        it; a cleared flight command is flown by the simulator's
        pseudo-pilot (ClearanceIssued). A failing command is recorded as
        a failed CommandResult (and a COMMAND_REJECTED event);
        processing continues with the next command. Results name the
        command object that was submitted.
        """

        self.last_command_results.clear()

        while not self.command_queue.empty():
            submitted = self.command_queue.pop()
            command = self.control.receive(submitted)
            receiver = self._receiver_of(command)

            try:
                result = self.control.process(command)
            except Exception as exc:  # noqa: BLE001 - recorded
                result = CommandResult(
                    success=False,
                    command=command,
                    error=str(exc),
                )

            self.last_command_results.append(
                result if command is submitted
                else CommandResult(success=result.success, command=submitted, error=result.error)
            )
            self._emit_command_event(result, receiver)
            self.control.settle(submitted, command, result)

    def _receiver_of(self, command) -> str | None:
        """
        Receiver of a command (ontology 07), read before it executes:
        flight commands go to the pilot (callsign), a hand-off offer to
        the receiving position, an acceptance to the transferring
        position, identification to the MCRC track picture.
        """

        name = type(command).__name__
        aircraft_id = getattr(command, "aircraft_id", None)
        operations = self.world.operations
        if name == "OfferHandoffCommand":
            return getattr(command, "to_position", None)
        if name == "AcceptHandoffCommand":
            if operations is not None and aircraft_id is not None:
                return operations.handoff.owner(aircraft_id)
            return None
        if name == "SetIdentityCommand":
            return "MCRC"
        if aircraft_id is None:
            return None
        if operations is not None:
            callsign = operations.callsign_for(aircraft_id)
            if callsign:
                return callsign
        entity = self.world.get_entity(aircraft_id)
        return getattr(entity, "callsign", None)

    def _emit_command_event(self, result: CommandResult, receiver: str | None = None) -> None:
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

        decision_id = getattr(command, "decision_id", None)
        objective = getattr(command, "objective", None) or self._decision_objectives.get(decision_id)
        record = self.command_log.create(
            command, self.clock.tick, self.clock.time, callsign, receiver, objective, params,
        )
        command.status = record.status
        if result.success:
            record.set_status("ISSUED", self.clock.tick)
            record.set_status("ACKNOWLEDGED", self.clock.tick)
        else:
            record.set_status("REJECTED", self.clock.tick)

        event = self.world.emit(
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
                    "decision": decision_id,
                    **record.to_data(),
                },
                cause=self._decision_events.get(decision_id),
            )
        )
        self.command_log.link_event(record, event.id)
        if result.success:
            if type(command).__name__ in COMMAND_AXIS:
                self.state_events.command_executed(self.world, event, aircraft_id, record)
            else:
                # instant commands (hand-off, MOA reassignment, identity)
                # take effect in the tick they are processed
                record.set_status("COMPLETED", self.clock.tick)
                self.world.emit(SimEvent(
                    tick=self.clock.tick,
                    kind=EventKind.COMMAND_COMPLETED,
                    sim_time=self.clock.time,
                    source=event.source,
                    target=event.target,
                    cause=event.id,
                    data={"callsign": callsign, "command": record.command_type,
                          "command_id": record.command_id, "status": "COMPLETED"},
                ))
        command.status = record.status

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
        """
        STCA on the system tracks (ontology 05): the observation made at
        the start of the tick holds the radar plots and the state before
        this tick's motion, so the tracks are dead-reckoned over their
        age plus the tick. Aircraft without a radar track get no alert.
        """

        aircraft = list(self.world.aircraft())
        present = {a.id for a in aircraft}
        excluded = self._excluded_pairs() | {
            frozenset((c.first_aircraft_id, c.second_aircraft_id))
            for c in self.last_conflicts
        }
        tracks = aircraft
        if self.stca_source == "OBSERVED" and self.last_observation is not None:
            tracks = system_tracks(
                self.last_observation, aircraft, self.clock.time + self.clock.delta_time,
            )
        now = self.clock.time
        for prediction in self.conflict_predictor.predict(tracks, exclude=excluded):
            pair = frozenset((prediction.first_aircraft_id, prediction.second_aircraft_id))
            self._alerts[pair] = (now, prediction)
        self._alerts = {
            pair: (seen, prediction)
            for pair, (seen, prediction) in self._alerts.items()
            if now - seen <= self.stca_hold_s + 1e-9 and pair not in excluded and pair <= present
        }
        self.last_predictions = [prediction for _seen, prediction in self._alerts.values()]

        for pair, (_seen, prediction) in self._alerts.items():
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
                        "source": self.stca_source,
                    },
                )
            )
        self._predicted_pairs = set(self._alerts)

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

        operations = self.world.operations
        track_info = {}
        if operations is not None and self.recorder is not None:
            track_info = {a.id: operations.track_info(a) for a in self.world.aircraft()}

        return SimulationStepResult(
            tick=self.clock.tick,
            events=processed_events,
            command_results=self.last_command_results.copy(),
            conflicts=conflicts,
            aircraft_states=aircraft_states,
            score_result=score_result,
            scenario_result=scenario_result,
            observation=observation,
            track_info=track_info,
        )

    def result(self) -> SimulationResult:
        scenario_result = self._get_scenario_result()

        final_score = self.scoring_engine.score if self.scoring_enabled else None

        if scenario_result is None:
            return SimulationResult(
                final_score=final_score,
            )

        return SimulationResult(
            final_score=final_score,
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
        self.control.reset()
        self.last_command_results.clear()
        self.last_conflicts = []
        self.last_predictions = []
        self._predicted_pairs = set()
        self._alerts = {}
        self.state_events.reset()
        self.history.clear()
        self.observation_model.reset()
        self.last_observation = None
        self.pending_decisions.clear()
        self._decision_events = {}
        self._decision_objectives = {}
        self.command_log.reset()
        self.operators.clear()
        self.scheduled_staffing.clear()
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
        # copies of the states owned by the WorldState
        states = self.world.state.entity_states
        return {
            aircraft.id: deepcopy(states[aircraft.id])
            for aircraft in self.world.aircraft()
        }

    def _create_observation(
        self,
        aircraft_states: dict[UUID, AircraftState],
    ) -> Observation:
        """
        Ground truth -> observation model -> what the agents perceive
        (ontology 05). Tracks the model does not see are left out.
        """

        operations = self.world.operations
        perceived, quality = self.observation_model.observe(aircraft_states, self.clock.time)
        model = getattr(self.observation_model, "name", "IDEAL")

        if operations is None:
            return Observation(
                tick=self.clock.tick,
                aircraft_states=perceived,
                time=self.clock.time,
                quality=quality,
                model=model,
            )

        tracks = {
            aircraft.id: operations.track_info(aircraft)
            for aircraft in self.world.aircraft()
            if aircraft.id in perceived
        }

        return Observation(
            tick=self.clock.tick,
            aircraft_states=perceived,
            time=self.clock.time,
            position=operations.trainee_position,
            tracks=tracks,
            moa_status=operations.board.snapshot(),
            alerts=list(self.last_predictions),
            losses=list(self.last_conflicts),
            observer=operations.trainee_position,
            quality=quality,
            model=model,
        )
