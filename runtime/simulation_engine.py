from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

from bus import default_bus, topics, v1
from commands.base_command import BaseCommand
from controller.base_controller import BaseController
from controller.controller_runner import ControllerRunner
from knowledge.aircraft_state import AircraftState
from recording.track_info import core_flight_data, simulated_track_info
from runtime.clock import SimulationClock
from runtime.core_engine import CoreEngine
from runtime.event import BaseEvent
from runtime.event_stream import EventStream
from runtime.observation import Observation
from runtime.observation_model import PerfectObservationModel
from runtime.simulation_result import SimulationResult
from runtime.simulation_step_result import SimulationStepResult
from runtime.world import World
from scenario.base_scenario import BaseScenario
from sim.day_plan import DayPlanPublisher
from sim.engine import SimulatorEngine
from sim.live_traffic import LiveTrafficManager


def _delegate(side: str, name: str, writable: bool = False) -> property:
    """An attribute of the simulator or core engine under its earlier engine name."""

    def get(self):
        return getattr(getattr(self, side), name)

    def put(self, value) -> None:
        setattr(getattr(self, side), name, value)

    return property(get, put if writable else None, doc=f"{side}.{name}")


@dataclass(slots=True)
class SimulationEngine:
    """
    Coordinator of a tick (phase 0-2 slice E): calls the simulator's
    (sim.engine.SimulatorEngine) and the operational core's
    (runtime.core_engine.CoreEngine) steps in a fixed order, so events
    and their ids stay as before. Slice F replaces the coordinator by
    the TimeSync lockstep between two processes.

    Tick order
    ----------
    1. advance clock (dt = clock.delta_time seconds)
    2. sim: scenario update (spawns)
    3. operations: the simulator's part (sim.operations.SimulatedOperations:
       simulated positions, traffic, encounters, live ADS-B) and the core's
       (operations.Operations: MOA board, hand-offs, CDCM, flight plans,
       ADS-B) in turn (slice C, phase 0-6c3a); the simulator reads its copy
       of the core's state (phase 0-6c3c2, sim.core_view.CoreState: the
       end of the last tick's, or the CoreSnapshot at CSP_OPERATIONS the
       core sent when it took the simulator's messages between ticks,
       0-6c5d; what it does itself in the step it keeps on its side);
       after each of its steps the core takes the events
       and coordination messages it sent (numbers the events, applies the
       messages; phase 0-6c3b2, runtime.simulator_link)
    4. core: control authority, position staffing
    5. observation: sim plots (the observation model's simulator half,
       publish_plots) -> core tracks (its core half's track, phase 0-6c4b;
       a half for each side since 0-6c5c) -> agents decide ->
       core: decisions; TimeSync PHASE_INPUT_COMPLETE
    6. core: commands (validate, authorize, record; a cleared flight
       command is published as ClearanceIssued with its COMMAND_EXECUTED
       event; one replacing the command on the same axis supersedes it,
       which the core sees itself, phase 0-6c3c1), scheduled events
    7. the core's state and clearances go to the sim (hand-off 2 of the
       lockstep); sim: the pseudo-pilot flies the clearances, guidance
       and dynamics, state-change events (the core numbers them) and the
       clearances' progress (CommandProgress; the core records it)
    8. sim: loss of separation (ground truth; the core numbers its
       events); core: STCA (the truth's losses only without flight plans
       or in a TRUTH comparison, T16)
    9. core relationships; the core's state goes to the sim (hand-off
       of the end of the tick); the simulated world's relationships,
       core: flight data; events -> Event messages,
       sim: score, scenario result; TimeSync PHASE_TICK_DONE;
       step result (+ optional recorder). At a recorder checkpoint
       both relationship graphs are brought up to this tick here.
    """

    # the simulated world (ground truth): the aircraft, their state, what only it shows
    world: World
    scenario: BaseScenario | None = None
    clock: SimulationClock = field(
        default_factory=SimulationClock,
    )

    controllers: list[BaseController] = field(
        default_factory=list,
    )

    # Optional callable(step_result) e.g. a JSONL session recorder. A recorder that
    # has maybe_checkpoint must also have checkpoint_due(time) (recording.SessionRecorder).
    recorder: Callable[[SimulationStepResult], None] | None = None

    # message bus between the core and the simulator (phase 0-2);
    # None: bus.default_bus() (InProcessBus, or DdsBus with ATC_BUS=dds)
    bus: Any = None

    # what the agents perceive (runtime.observation_model): a session's
    # scenario provides the radar network's (`observation_model`
    # attribute); the ground truth (IDEAL) only for an engine without one
    observation_model: Any = field(
        default_factory=PerfectObservationModel,
    )

    # the core's route lookup for the live ADS-B flights (runtime.core_engine.CoreEngine.route_lookup,
    # phase 0-6c4d); None: no lookup (simulated or replayed traffic)
    route_lookup: Any = None

    # the core's world (phase 0-6c5b): its operations, catalog, relationships and events. A session's
    # scenario (builds_session_plan) gets one of its own; without flight plans (one process only) the
    # core shares the simulated world (truth bridges, runtime.core_engine.CoreEngine.reads_ground_truth)
    core_world: World | None = None

    # the two sides of a tick
    simulator: SimulatorEngine = field(init=False)
    core: CoreEngine = field(init=False)
    # Event / TimeSync messages on the bus
    events: EventStream = field(init=False)
    day_plan: DayPlanPublisher = field(init=False)            # the session's day plan on the bus (0-4b3)

    # observation of the last tick (human console / AI)
    last_observation: Observation | None = field(
        default=None,
        init=False,
    )

    controller_runner: ControllerRunner | None = field(
        default=None,
        init=False,
    )

    _session_info: Any = field(default=None, init=False, repr=False)   # withdrawn when the engine closes

    # earlier engine attributes, now owned by one side
    scheduler = _delegate("core", "scheduler")
    event_processor = _delegate("core", "event_processor")
    command_processor = _delegate("core", "command_processor")
    command_queue = _delegate("core", "command_queue")
    control = _delegate("core", "control")
    command_log = _delegate("core", "command_log")
    last_command_results = _delegate("core", "last_command_results")
    pending_decisions = _delegate("core", "pending_decisions")
    operators = _delegate("core", "operators")
    auto_staffing = _delegate("core", "auto_staffing", writable=True)
    scheduled_staffing = _delegate("core", "scheduled_staffing")
    stca = _delegate("core", "stca")
    conflict_predictor = _delegate("core", "conflict_predictor", writable=True)
    stca_source = _delegate("core", "stca_source", writable=True)
    stca_hold_s = _delegate("core", "stca_hold_s", writable=True)
    last_predictions = _delegate("core", "last_predictions", writable=True)
    conflict_detector = _delegate("simulator", "conflict_detector", writable=True)
    scoring_engine = _delegate("simulator", "scoring_engine", writable=True)
    scoring_enabled = _delegate("simulator", "scoring_enabled", writable=True)
    evaluation = _delegate("simulator", "evaluation")
    state_events = _delegate("simulator", "state_events")
    history = _delegate("simulator", "history")
    last_conflicts = _delegate("simulator", "last_conflicts", writable=True)

    def __post_init__(self) -> None:
        if self.bus is None:
            self.bus = default_bus()
        if self.core_world is None:
            self.core_world = World() if getattr(self.scenario, "builds_session_plan", False) else self.world
        self.core = CoreEngine(self.core_world, self.clock, self.bus, route_lookup=self.route_lookup,
                               truth=self.world)
        self.simulator = SimulatorEngine(self.world, self.scenario, self.bus, clock=self.clock)
        self.events = EventStream(self.bus)
        self.day_plan = DayPlanPublisher()

        try:
            self._initialize_scenario()
            self._initialize_controller()
        except Exception:
            # a scenario that does not start: what it opened on a bus that outlives it is closed
            try:
                self.close()
            except Exception:  # noqa: BLE001, S110 - the scenario's own error is the one to raise
                pass
            raise

    @property
    def time(self) -> float:
        """
        Simulation time in seconds.
        """

        return self.clock.time

    @property
    def operations(self) -> Any | None:
        """The core's operations (operations.Operations) of the session; None without flight plans."""
        return self.core_world.operations

    def set_controllers(self, controllers: list[BaseController]) -> None:
        self.controllers = list(controllers)
        self.controller_runner = None
        self._initialize_controller()

    def submit_command(self, command: BaseCommand) -> None:
        """
        Queue a command from an external controller (e.g. the GUI).
        It is processed during the next tick.
        """

        self.core.submit_command(command)

    def submit_decision(self, decision) -> None:
        self.core.submit_decision(decision)

    def staff(self, position: str, agent: str) -> None:
        self.core.staff(position, agent)

    def tick(self) -> SimulationStepResult:
        """
        Advance the simulation by one tick: the simulator's and the
        core's steps in the order of the class docstring.
        """

        self.clock.advance()
        dt = self.clock.delta_time
        self.world.state.tick = self.clock.tick
        self.world.state.time = self.clock.time
        tick, now = self.clock.tick, self.clock.time

        self.simulator.update_scenario(now)
        self._update_operations(dt)
        self.core.grant_scenario_authority(self.scenario)
        self.core.update_staffing(self.controllers)
        # the console's control inputs (decided on the last observation)
        self.core.receive_inputs(getattr(self.last_observation, "observation_id", None))
        observation = self._run_controller()
        if self.operations is not None:
            self.operations.set_picture(observation)     # core air picture for validation
        # the core has this tick's inputs (coordination, plots, control inputs)
        self.events.time_sync(tick, now, v1.TickPhase.PHASE_INPUT_COMPLETE, "sim")
        self.core.process_commands()
        processed_events = self.core.process_events()

        # lockstep hand-off (phase 0-6c2): the core's state after this tick's commands
        self.core.send_state(v1.CoreStatePoint.CSP_COMMANDS)
        self.simulator.take_core_state()
        self.simulator.fly_clearances()
        self.simulator.move(dt)
        self.simulator.record_state(tick, now)
        # with EXECUTING / COMPLETED / CANCELLED of the clearances the aircraft follow
        self.core.take_from_simulator(v1.SimStep.SS_MOTION)
        conflicts = self.simulator.evaluate_separation(tick, now)
        self.core.take_from_simulator(v1.SimStep.SS_SEPARATION)
        # STCA. Only a session without flight plans or a TRUTH comparison reads the ground
        # truth's losses (bridge T16, one process only); the core of a session never gets them
        self.core.predict_conflicts(self.last_observation, conflicts if self.core.reads_ground_truth else [])

        # entity relationships (every radar sweep), each side's graph from its own engine (phase 0-6c5);
        # at a recorded checkpoint each side's graph of this tick (phase 0-6c5e)
        checkpoint = self._checkpoint_due()
        self.core_world.relationships.maybe_update(self.core)
        if checkpoint:
            self.core_world.relationships.update(self.core)
        # lockstep hand-off (phase 0-6c2): the core's state at the end of the tick (with its STCA alerts)
        self.core.send_state(v1.CoreStatePoint.CSP_TICK_END)
        self.simulator.take_core_state()
        self.world.truth_relationships.maybe_update(self.simulator)
        if checkpoint:
            self.world.truth_relationships.update(self.simulator)
        self.core.publish_flight_data()

        domain_events = self.core_world.drain_events()
        self.events.publish(domain_events)

        score_result = self.simulator.score(
            conflicts,
            domain_events,
            dt,
        ) if self.simulator.scoring_enabled else None

        scenario_result = self.simulator.scenario_result()

        result = self._build_step_result(
            processed_events=processed_events + domain_events,
            conflicts=conflicts,
            score_result=score_result,
            scenario_result=scenario_result,
            observation=observation,
        )
        self.events.time_sync(tick, now, v1.TickPhase.PHASE_TICK_DONE, "core")

        if self.recorder is not None:
            self.recorder(result)
            checkpoint = getattr(self.recorder, "maybe_checkpoint", None)
            if callable(checkpoint):
                checkpoint(self)

        return result

    def _checkpoint_due(self) -> bool:
        """Whether the recorder takes a checkpoint at the end of this tick (recording.parts.checkpoint_due)."""
        due = getattr(self.recorder, "checkpoint_due", None)
        return bool(due(self.clock.time)) if callable(due) else False

    def refresh_relationships(self) -> None:
        """
        Both relationship graphs of this tick, out of the tick's order (a
        replay's checkpoint comparison): the core's, its state of the end
        of the tick to the simulator again (the truth graph names flights
        as the core's catalog does), then the simulated world's. A recorded
        checkpoint does the same inside the tick (phase 0-6c5e).
        """
        if self.operations is None:
            return
        self.core_world.relationships.update(self.core)
        self.core.send_state(v1.CoreStatePoint.CSP_TICK_END)
        self.simulator.take_core_state()
        self.world.truth_relationships.update(self.simulator)

    def _initialize_scenario(self) -> None:
        if self.scenario is None:
            return

        self.scenario.initialize(
            self.world,
        )
        self._open_core_session()
        model = getattr(self.scenario, "observation_model", None)
        if model is not None:
            self.observation_model = model
        if self.operations is not None and not getattr(self.observation_model, "publishes_system_tracks", False):
            # phase 0-6b4b (T19): a session's picture is the core's tracker's, never the ground truth
            raise ValueError(f"scenario {type(self.scenario).__name__} gives no radar observation "
                             "(IDEAL / single RADAR were retired, phase 0-6b4b)")
        self._reset_observation()
        # radar plots travel on the engine's bus (slice F1): each side's half of the model on it (0-6c5c)
        for half in self._observation_halves(core_first=True):
            attach = getattr(half, "attach_bus", None)
            if callable(attach):
                attach(self.bus)
        operations = self.operations
        self.world.state.metadata.update({
            "scenario": type(self.scenario).__name__,
            "position": getattr(operations, "trainee_position", None),
            "seed": getattr(operations, "seed", None),
        })
        self._bind_simulator_operations()
        self._bind_observation()
        self._publish_session()

    def _open_core_session(self) -> None:
        """The core builds its operations from the scenario's plan in its own world (phase 0-6c5b)."""
        plan = getattr(self.scenario, "plan", None)
        if plan is not None and self.core_world is self.world:
            raise ValueError(f"scenario {type(self.scenario).__name__} builds a session plan: "
                             "it declares builds_session_plan (the core needs a world of its own)")
        self.core.open_session(plan)

    def _bind_simulator_operations(self) -> None:
        """
        The simulator's part of the session's operations (phase 0-6c3a); it
        places the sorties already in a MOA, the core takes their coordination.
        """

        operations = self.simulator.bind_operations()
        if operations is None:
            return
        # the core's state as the session starts (phase 0-6c3c2)
        self.core.send_state(v1.CoreStatePoint.CSP_START)
        self.simulator.take_core_state()
        operations.initialize(self.world)
        self.take_between_ticks()

    def take_between_ticks(self) -> None:
        """
        The core takes what the simulator sent outside a tick's steps (session
        start, the instructor's runway or wind, phase 0-6c3b2): in one process
        right after it was sent, so it takes effect at once as before. The
        exchange between ticks (phase 0-6c5d): the core answers with its
        state only when it took something, and the simulator takes that copy.
        """

        try:
            self.core.take_between_ticks()
        finally:
            self.simulator.take_core_state()

    def _publish_session(self) -> None:
        """
        The session on the bus (SessionInfo, phase 0-4): trainee position,
        clock at T+0, observation model, the session config and the
        airspace's MOAs and test areas (0-4d), for a console that reads
        only the bus and builds its static data from the same files. Published again on reset: a
        reader takes it as the start of a session.
        """

        from recording.session_recorder import SCHEMA_VERSION

        operations = self.operations
        if operations is None or self.scenario is None:
            return
        seed = getattr(operations, "seed", None)
        scenario = type(self.scenario).__name__[:32]
        self._session_info = v1.SessionInfo(
            session_id=f"{scenario}/{seed}"[:40],
            mode=v1.SystemMode.MODE_TRAINING,
            trainee_position=(operations.trainee_position or "")[:24],
            scenario=scenario,
            seed=seed if isinstance(seed, int) and 0 <= seed < 2**32 else 0,
            start_clock_s=float(operations.clock_offset_s or 0.0),
            observation_model=str(getattr(self.observation_model, "name", "IDEAL"))[:16],
            schema_version=SCHEMA_VERSION,
            config_json=json.dumps(operations.session_config or {}, sort_keys=True, default=str),
            # what a console needs to build the static airspace from the same data files (0-4d)
            has_clock=operations.clock_offset_s is not None,
            moas=[moa_id for moa_id, moa in operations.airspace.moas.items() if moa.kind != "TEST"],
            test_areas=[moa_id for moa_id, moa in operations.airspace.moas.items() if moa.kind == "TEST"],
        )
        self.bus.publish(topics.SESSION, self._session_info)
        # the bases' runways and winds (0-4d), right after the session: a console draws them before the first tick
        operations.flight_data.publish_aerodromes(self.bus)
        # the day plan (phase 0-4b3): the sorties not yet airborne have no strip; the simulator
        # files it from its own copy of the plan (phase 0-6b4a, not the core's sortie objects)
        self.day_plan.publish(self.bus, self.simulator.operations.script.sorties.values())

    @property
    def observation_plotting(self):
        """
        The simulator's half of the observation model (phase 0-6c5c:
        RadarPlotting, the plots of the simulated aircraft); a model
        without halves (PerfectObservationModel, engine unit tests) is
        both.
        """
        return getattr(self.observation_model, "plotting", self.observation_model)

    @property
    def observation_picture(self):
        """The core's half of the observation model (phase 0-6c5c: RadarPicture, the tracker's picture)."""
        return getattr(self.observation_model, "picture", self.observation_model)

    def _observation_halves(self, core_first: bool = False) -> list:
        """The two halves, each once (a model without halves is both)."""
        halves = [self.observation_plotting, self.observation_picture]
        if core_first:
            halves.reverse()
        return halves[:1] if halves[0] is halves[1] else halves

    def _reset_observation(self) -> None:
        for half in self._observation_halves():
            half.reset()

    def _bind_observation(self) -> None:
        """
        Phase 0-3: the core tracker correlates by the flight plans' SSR
        codes (core flight data); the plot generator gets each simulated
        aircraft's transponder code (simulator side).
        """

        picture, plotting = self.observation_picture, self.observation_plotting
        if not callable(getattr(picture, "set_flight_data", None)):
            return
        operations = self.operations
        if operations is not None:
            picture.set_flight_data(operations.ssr.by_code, operations.aircraft_id_for, operations.flight_store.get,
                                   operations.flight_ended, operations.adsb.flight_of, operations.callsign_for)
        else:
            picture.set_flight_data(None, None)
        world = self.world

        def transponder(aircraft_id):
            entity = world.get_entity(aircraft_id)
            return entity.metadata.get("transponder_3a") if entity is not None else None

        def mode_s(aircraft_id):
            entity = world.get_entity(aircraft_id)
            return LiveTrafficManager.mode_s_address(entity) if entity is not None else None

        plotting.set_transponders(transponder, mode_s)

    def _initialize_controller(self) -> None:
        if not self.controllers:
            return

        self.controller_runner = ControllerRunner(
            controllers=self.controllers,
            command_queue=self.core.command_queue,
        )

    def _update_operations(self, dt: float) -> None:
        """
        The operations steps of a tick (docs/architecture/21 section 16.2),
        the core's (operations.Operations) and the simulator's
        (sim.operations.SimulatedOperations) in turn. The simulator reads the
        core's state of the end of the last tick (phase 0-6c2); after each of
        its steps the core takes that step's coordination messages and events
        (phase 0-6c3b2), and first what was sent between ticks and not taken yet.
        """

        # each side's steps on its own world (phase 0-6c5b)
        core, simulator, world, core_world = self.operations, self.simulator.operations, self.world, self.core_world
        if core is None:
            return
        now, tick = self.clock.time, self.clock.tick
        take = self.core.take_from_simulator
        core.begin_tick(now, tick)
        # what was sent between ticks and not taken yet; the core's state only if that changed it (0-6c5d)
        self.take_between_ticks()
        simulator.begin_tick(now, tick)
        core.reserve_upcoming()
        simulator.launch_sorties(world)
        take(v1.SimStep.SS_LAUNCH)
        core.review_cdcm(core_world)
        simulator.fly_transits(world)
        take(v1.SimStep.SS_TRANSITS)                   # with the flight plans filed (encounters)
        simulator.start_civil(world)
        take(v1.SimStep.SS_CIVIL)
        core.take_adsb(core_world)
        simulator.report(world)
        take(v1.SimStep.SS_REPORT)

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

        self.core.record_decisions(
            self.controller_runner.decisions if self.controller_runner is not None else [],
        )

        return observation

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

        operations = self.operations
        track_info, flight_data = {}, {}
        if operations is not None and self.recorder is not None:
            track_info = {a.id: simulated_track_info(a) for a in self.world.aircraft()}
            flight_data = core_flight_data(operations, observation)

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
            flight_data=flight_data,
        )

    def result(self) -> SimulationResult:
        scenario_result = self.simulator.scenario_result()
        final_score = self.simulator.final_score()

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

    def _end_session(self) -> None:
        """
        Withdraw the session's messages from the bus: its strips, MOA states, day plan and runways
        (a console keeps the plan and the runways across a SessionInfo), and drop what was not
        delivered yet (a console must not apply it after the next session's SessionInfo).
        """

        operations = self.operations
        simulated = self.simulator.operations
        flight_data = getattr(operations, "flight_data", None)
        if flight_data is not None:
            # the session's strips and MOA states end with it (phase 0-4)
            flight_data.withdraw(self.bus, keep=(topics.AERODROMES, topics.FLIGHT_ENDED))
        # undelivered messages of the old session go; the new session's readers start empty
        self.bus.clear()
        # its day plan too (phase 0-4b3), after the clear: a console keeps the plan across a
        # SessionInfo (it may come first on DDS), so the disposes must reach it
        self.day_plan.withdraw(self.bus)
        if simulated is not None and simulated.encounters is not None:
            simulated.encounters.withdraw()     # its filed plans end with the session (the consoles' copy)
        if flight_data is not None:
            # and the runways (0-4d) and the ended flights (0-4d3), kept across a SessionInfo like the plan
            flight_data.withdraw(self.bus)

    def close(self) -> None:
        """
        End the engine on a bus that outlives it (a simulator host that loads another scenario,
        phase 0-4d2): the session's messages as on reset, the radar sites, and the readers of the
        core, the observation and the session's operations, so they no longer collect messages.
        """

        self._end_session()
        if self._session_info is not None:
            # a console that joins later must not take it for the running session
            self.bus.dispose(topics.SESSION, self._session_info)
            self._session_info = None
        for half in self._observation_halves():
            detach = getattr(half, "detach_bus", None)
            if callable(detach):
                detach()
        operations = self.operations
        if operations is not None:
            operations.close_readers()
        self.core.close()
        self.simulator.close()

    def reset(self) -> None:
        """
        Reset the runtime and re-initialise the scenario.
        """

        self.clock.reset()
        self.core.reset()
        self.simulator.reset()
        self._reset_observation()
        self.last_observation = None

        self._end_session()
        self.world.clear()
        self.core_world.clear()
        self.core_world.operations = None

        if self.scenario is not None:
            self.scenario.reset(
                self.world,
            )
            self.scenario.initialize(
                self.world,
            )
            self._open_core_session()
            self._bind_simulator_operations()
            self._bind_observation()
            self._publish_session()

        for controller in self.controllers:
            reset = getattr(controller, "reset", None)
            if callable(reset):
                reset()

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

        operations = self.operations
        # the simulator sends the plots of the aircraft it flies, the core's tracker takes them (phase 0-6c4b)
        self.simulator.publish_plots(self.observation_plotting, aircraft_states, self.clock.time)
        perceived, quality = self.observation_picture.track(aircraft_states, self.clock.time)
        model = getattr(self.observation_model, "name", "IDEAL")

        if operations is None:
            return Observation(
                tick=self.clock.tick,
                aircraft_states=perceived,
                time=self.clock.time,
                quality=quality,
                model=model,
            )

        # the core's data blocks of the flights it shows (phase 0-3e: not of the simulated aircraft)
        tracks = {}
        for flight_id in perceived:
            info = operations.track_info(flight_id)
            if info is not None:
                tracks[flight_id] = info

        return Observation(
            tick=self.clock.tick,
            aircraft_states=perceived,
            time=self.clock.time,
            position=operations.trainee_position,
            tracks=tracks,
            moa_status=operations.board.snapshot(),
            alerts=list(self.last_predictions),
            observer=operations.trainee_position,
            quality=quality,
            model=model,
        )
