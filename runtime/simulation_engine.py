from __future__ import annotations

import json
import os
import time as wallclock
from dataclasses import dataclass, field
from typing import Any, Callable
from uuid import UUID

from bus import default_bus, topics, v1
from bus.counting import CountingBus
from bus.gate import GatedBus
from commands.base_command import BaseCommand
from controller.base_controller import BaseController
from controller.controller_runner import ControllerRunner
from knowledge.aircraft_state import AircraftState
from runtime.clock import SimulationClock
from runtime.core_engine import CoreEngine
from runtime.core_process import CoreProcess
from runtime.core_side import CoreSide
from runtime.core_tick import CoreTick
from runtime.event_stream import EventStream
from runtime.observation import Observation
from runtime.observation_model import PerfectObservationModel
from runtime.sim_side import SimSide
from runtime.simulation_result import SimulationResult
from runtime.simulation_step_result import CoreStepResult, SimulationStepResult
from runtime.world import World
from scenario.base_scenario import BaseScenario
from sim.day_plan import DayPlanPublisher
from sim.engine import SimulatorEngine
from sim.live_traffic import LiveTrafficManager

# with the core in a process of its own (0-6c6e): how long the simulator lets what DDS hands its readers as they
# are found (a running core's events of an earlier session) come before it drops it and announces the session
SETTLE_S = 0.2


def _delegate(side: str, name: str, writable: bool = False) -> property:
    """An attribute of the simulator or core engine under its earlier engine name."""

    def get(self):
        return getattr(getattr(self, side), name)

    def put(self, value) -> None:
        setattr(getattr(self, side), name, value)

    return property(get, put if writable else None, doc=f"{side}.{name}")


def _check_rebuilt(plan, rebuilt, scenario: str) -> None:
    """
    The core's plan rebuilt from SessionInfo is the simulator's (phase 0-6c5o): a scenario the
    rebuild does not know (a subclass that plans otherwise) would give the core another session.
    """

    def defined(p):
        return (p.trainee_position, p.seed, p.clock_offset_s,
                sorted((s.callsign, float(s.takeoff_time), s.planned_moa) for s in p.sorties),
                sorted((c.callsign, float(c.spawn_time)) for c in p.civil_flights),
                sorted((base, w.direction_deg, w.speed_kt) for base, w in p.winds.items()))

    if defined(plan) != defined(rebuilt):
        raise ValueError(f"scenario {scenario}: the plan rebuilt from SessionInfo is not the simulator's "
                         "(scenario.session_rebuild rebuilds only the setups it knows)")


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
    The order is that of two processes (phase 0-6c5q): the simulator's
    inputs, then the core's tick on them, two round trips a tick. The
    core's steps 3 to 6 with its hand-off in 7 (CoreTick.commands), and
    step 8 with its part of 9 (CoreTick.end) are the two halves of
    runtime.core_tick.CoreTick (phase 0-6c5r). With split_core a core
    side (runtime.core_side.CoreSide, phase 0-6c5t) runs them on the
    simulator's markers it reads on the bus, as a core in a process of
    its own does, and opens the session on the marker after SessionInfo;
    the core is built by runtime.core_process.CoreProcess, with a clock
    of its own that takes each marker's tick and time (0-6c5u): step 1
    advances the simulator's clock only. The simulator then reads the
    core's clearances, state, events and agents' notes behind a gate of its own,
    admitted on the core's markers (runtime.sim_side.SimSide, 0-6c5v).
    On DDS the core may join the bus as a participant of its own in the
    same partition (core_participant, 0-6c5x): what the two sides send
    each other then crosses DDS, as between two processes. With
    separate_core (0-6c6e, user decision "따로 띄움") the core runs in a
    process of its own (python -m corehost): the engine builds no core and
    waits for the core's answer to each marker on the DDS bus. A recorded
    session's core writes the core part of its log itself and the
    simulator's recorder the truth part (0-6c6f, user decision "코어가
    자기 부분을 씀"; recording.merge joins them).

    1. advance clock (dt = clock.delta_time seconds)
    2. sim: scenario update (spawns); its operations steps
       (sim.operations.SimulatedOperations: simulated positions, traffic,
       encounters, live ADS-B), each message sent with its step, reading
       its copy of the core's state (phase 0-6c3c2, sim.core_view.CoreState:
       the end of the last tick's, or the core's answer between ticks); the
       radar plots of the aircraft it flies (the observation model's
       simulator half, publish_plots, phase 0-6c4b); TimeSync
       PHASE_INPUT_COMPLETE
    3. core: starts its tick and takes the messages sent between ticks not
       taken yet (none since every sender closes them with the round trip
       between ticks, take_between_ticks, 0-6c5p); its operations steps
       (operations.Operations: MOA board, hand-offs, CDCM, flight plans,
       ADS-B), taking the events and coordination messages of each
       simulator step at its place (numbers the events, applies the
       messages; phase 0-6c3b2, runtime.simulator_link; one call per side
       since 0-6c5i)
    4. core: control authority, position staffing, the console's control
       inputs
    5. core: tracks (its half of the observation model, track, phase 0-6c4b;
       a half for each side since 0-6c5c) -> agents decide -> decisions
    6. core: commands (validate, authorize, record; a cleared flight
       command is published as ClearanceIssued with its COMMAND_EXECUTED
       event; one replacing the command on the same axis supersedes it,
       which the core sees itself, phase 0-6c3c1), scheduled events
    7. the core's state and clearances go to the sim (hand-off 2 of the
       lockstep; TimeSync PHASE_COMMANDS_DONE, 0-6c5l); sim
       (SimulatorEngine.fly): the pseudo-pilot flies the clearances,
       guidance and dynamics, state-change events and the clearances'
       progress (CommandProgress), loss of separation (ground truth);
       TimeSync PHASE_FLIGHT_DONE
    8. core (CoreEngine.take_flight, one call per side since 0-6c5j):
       numbers the simulator's state-change and separation events, records
       the progress; STCA (the truth's losses only without flight plans or
       in a TRUTH comparison, T16)
    9. core (CoreEngine.end_tick): relationships, its state goes to the
       sim (hand-off of the end of the tick), flight data; events ->
       Event messages; its part of the step result; TimeSync
       PHASE_TICK_DONE. sim (SimulatorEngine.end_tick, one call per side
       since 0-6c5k): takes that state, the simulated world's
       relationships, score (the core's Event messages, phase 0-6c5g),
       scenario result; its part of the step result, joined with the
       core's (phase 0-6c5f)
       (+ optional recorder: each part from its side's). At a recorder
       checkpoint both relationship graphs are brought up to this tick here.

    Between ticks (session start, the instructor's runway or wind or AI
    on/off, also while paused): what the simulator sends goes with a round
    trip of its own, TimeSync PHASE_BETWEEN_TICKS (simulator) and PHASE_BETWEEN_TAKEN
    (core) (take_between_ticks, phase 0-6c5p).
    """

    # the simulated world (ground truth): the aircraft, their state, what only it shows
    world: World
    scenario: BaseScenario | None = None
    # the session clock the coordinator advances; with split_core the simulator's only (the core keeps its own,
    # set from the simulator's markers, phase 0-6c5u, its tick rate from the SessionInfo, 0-6c6c); its tick rate a
    # whole number of Hz (SessionInfo.tick_rate_hz)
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
    # attribute); the ground truth (IDEAL) only for an engine without one. A core side (split_core) builds a
    # radar picture of its own from the session's site records: the model's picture stays unused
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

    # the core reads the simulator's messages through a gate that hands out only what the simulator's markers
    # counted (bus.gate, phase 0-6c5s), as a core in a process of its own must; off by default (the engine's
    # tests publish simulator topics on the bus directly), on for the whole engine with ATC_GATE_CORE=1 (and
    # with split_core)
    gate_core: bool = field(default_factory=lambda: os.environ.get("ATC_GATE_CORE") == "1")
    # the core answers the simulator's markers it reads on the bus (runtime.core_side, phase 0-6c5t), as a core in a
    # process of its own does, behind the gate; for a session's scenario only; on for the engine with ATC_SPLIT_CORE=1.
    # The simulator then reads the core's messages behind a gate of its own too (runtime.sim_side, phase 0-6c5v)
    split_core: bool = field(default_factory=lambda: os.environ.get("ATC_SPLIT_CORE") == "1")
    # with split_core on DDS: the core joins the bus as a participant of its own in the bus's partition (phase
    # 0-6c5x), as a core in a process of its own does; it reads and sends only there. On with ATC_CORE_PARTICIPANT=1
    core_participant: bool = field(default_factory=lambda: os.environ.get("ATC_CORE_PARTICIPANT") == "1")
    # the core runs in a process of its own (python -m corehost, phase 0-6c6e, user decision "따로 띄움"): the
    # engine builds none and only waits for its answers on the DDS bus, a session's scenario only. Before it announces a
    # session it waits up to core_wait_s for the core to read it (DDS discovery); each answer up to core_timeout_s.
    # None of the core's objects in this process (operations, observation picture, commands). A recorded session's
    # core writes its own part (0-6c6f, below), the simulator's recorder only the truth part
    separate_core: bool = False
    core_wait_s: float = 60.0
    core_timeout_s: float = 120.0       # (longer than the core's own wait for the simulator as it opens a session)
    # a session's core runs an AI WAO (RuleBasedWAO) it builds itself on its own operations, as the session
    # announcement says (SessionInfo.ai_wao, phase 0-6c6a, user decision "세션 알림에 실음"); False: only the
    # agents handed in (controllers, set_controllers). ai_resolve_conflicts False: an open-loop agent
    ai_wao: bool = False
    ai_resolve_conflicts: bool = True
    # the session is recorded, with a checkpoint every checkpoint_interval_s (the recorder's): the announcement
    # says so (SessionInfo.recorded, phase 0-6c6b, user decision "세션 알림에 실음") and a core side takes its
    # checkpoint ticks and whether it records from it; the recorder attached later must match. Not announced: in
    # one process the coordinator hands a core side the recorder's (a recorder attached to any engine, as before)
    recorded: bool = False
    checkpoint_interval_s: float = 300.0
    # a recorded session's log: its name (a file name without extension) and header (recording.session_recorder.
    # session_header), announced with the session (SessionInfo.record_json, phase 0-6c6f, user decision "코어가 자기
    # 부분을 씀") so that a core in a process of its own writes its part under that name with that header; the
    # recorder attached later writes the same header. Needed with separate_core; optional otherwise.
    # make_record_header(plan) makes the header from the session's plan once the scenario built it, before the
    # session is announced (it is then record_header)
    record_name: str | None = None
    record_header: dict[str, Any] | None = None
    make_record_header: Callable[[Any], dict[str, Any]] | None = None

    # the two sides of a tick (with separate_core the core's objects here are None: core, core_bus, core_tick, events)
    simulator: SimulatorEngine = field(init=False)
    core: CoreEngine = field(init=False)
    # each side's view of `bus`, counting what the side publishes for its next tick marker (0-6c5m)
    core_bus: CountingBus = field(init=False)
    sim_bus: CountingBus = field(init=False)
    core_gate: GatedBus | None = field(default=None, init=False)     # gate_core / split_core: the readers' gate
    # split_core / separate_core: the simulator's readers' gate
    sim_gate: GatedBus | None = field(default=None, init=False)
    # the bus the core reads and sends on: `bus`, or its participant of its own (core_participant, 0-6c5x)
    core_shared_bus: Any = field(default=None, init=False)
    # Event / TimeSync messages on the bus: the core's, and the simulator's tick markers on its own view (0-6c5x)
    events: EventStream = field(init=False)
    sim_markers: EventStream = field(init=False)
    day_plan: DayPlanPublisher = field(init=False)            # the session's day plan on the bus (0-4b3)

    # the core's half of each tick, with the agents inside the core and their observation (phase 0-6c5r)
    core_tick: CoreTick = field(init=False)
    # with split_core: the core built as a process of its own would (0-6c5u), and its side driven by the markers
    # (it opens the session and holds its radar picture)
    core_process: CoreProcess | None = field(default=None, init=False)
    core_side: CoreSide | None = field(default=None, init=False)
    sim_side: SimSide | None = field(default=None, init=False)       # the simulator's reading of the core's markers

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
        if self.ai_wao and self.controllers:
            # the core builds the session's agent anew at each session start (0-6c6a): handed-in agents would run
            # only until the first reset
            raise ValueError("an engine whose core builds the AI WAO (ai_wao) takes no handed-in controllers")
        if self.bus is None:
            self.bus = default_bus()
        if self.core_world is None:
            self.core_world = World() if getattr(self.scenario, "builds_session_plan", False) else self.world
        if self.separate_core:
            self._check_separate()      # (before any reader is made on a bus that outlives the engine)
        split = self.split_core and getattr(self.scenario, "builds_session_plan", False) and not self.separate_core
        own_participant = split and self.core_participant
        if own_participant and getattr(self.bus, "partition", None) is None:
            # (before any reader is made on a bus that outlives the engine)
            raise ValueError("a core on a participant of its own needs the DDS bus (ATC_BUS=dds)")
        if split or self.separate_core:
            # the simulator reads the core's messages through a gate of its own, admitted on the core's markers
            # (phase 0-6c5v); its gated readers exist before the core publishes anything. A core in another process
            # must find them first: the gate reads each topic from its making (early, 0-6c6e), and the simulator's
            # writers of what the core reads are made now
            self.sim_gate = GatedBus(self.bus, topics.FROM_CORE, early=self.separate_core)
            self.sim_side = SimSide(self.sim_gate, self.bus)
            if self.separate_core:
                self.bus.open_writers(self._read_by_core)
        self.sim_bus = CountingBus(self.sim_gate or self.bus)
        self.sim_markers = EventStream(self.sim_bus)
        if not self.separate_core:
            self.core_shared_bus = self._core_participant() if own_participant else self.bus
        try:
            if self.separate_core:
                self._no_core()
            else:
                self._build_core(split)
            self.simulator = SimulatorEngine(self.world, self.scenario, self.sim_bus, clock=self.clock)
        except BaseException:
            self._close_core_participant()      # (nothing else holds it yet)
            if self.sim_side is not None:
                self.sim_side.close()           # and the simulator's readers of the core (on a bus that outlives it)
                self.sim_gate.close_sources()
            raise
        self.day_plan = DayPlanPublisher()

        try:
            self._initialize_scenario()
            if self.controllers:            # (none with ai_wao: the core built its agent itself, 0-6c6a)
                self.core_tick.set_controllers(self.controllers)
        except Exception:
            # a scenario that does not start: what it opened on a bus that outlives it is closed
            try:
                self.close()
            except Exception:  # noqa: BLE001, S110 - the scenario's own error is the one to raise
                pass
            raise

    # what a core in a process of its own reads of the simulator's (its markers and the counted topics; the session
    # and the other keyed topics are transient-local and reach a reader found later)
    _read_by_core = topics.FROM_SIMULATOR | {topics.TIME, topics.SESSION}

    def _check_separate(self) -> None:
        """What a core in a process of its own needs (0-6c6e)."""
        if not getattr(self.scenario, "builds_session_plan", False):
            raise ValueError("a core in a process of its own runs a session's scenario only (builds_session_plan)")
        if getattr(self.bus, "partition", None) is None:
            raise ValueError("a core in a process of its own needs the DDS bus (ATC_BUS=dds)")
        if self.recorded and (self.record_name is None
                              or (self.record_header is None and self.make_record_header is None)):
            raise ValueError("a recorded session with a core in a process of its own announces its log's name and "
                             "header (record_name, record_header): the core writes its part with them")
        if self.controllers:
            raise ValueError("a core in a process of its own builds its agents itself: no controllers handed in")

    def _no_core(self) -> None:
        """No core in this process (separate_core): none of its objects; its world stays empty."""
        self.core_shared_bus = None
        self.core_gate = self.core_bus = self.core = None
        self.events = self.core_tick = None

    @property
    def _core_local(self) -> bool:
        """The coordinator runs the core's steps itself (no core side in this process, no core in another)."""
        return self.core_side is None and not self.separate_core

    def _build_core(self, split: bool) -> None:
        """The core on `core_shared_bus`: built as a process of its own would (split_core), or by the engine."""
        if split:
            from scenario.session_rebuild import session_plan

            # the core built as a process of its own would build it (phase 0-6c5u), with a clock of its own (its
            # tick rate from the session's announcement, 0-6c6c); the simulated world only for an STCA TRUTH
            # comparison (one process). (The core's modules import no scenario code: whoever runs the core passes
            # the rebuild in.)
            process = CoreProcess(self.core_shared_bus, session_plan, world=self.core_world,
                                  route_lookup=self.route_lookup, clock=SimulationClock(), truth=self.world)
            self.core_process = process
            self.core_gate, self.core_bus, self.core = process.gate, process.bus, process.core
            self.events, self.core_tick, self.core_side = process.events, process.core_tick, process.side
        else:
            self.core_gate = GatedBus(self.bus, topics.FROM_SIMULATOR) if self.gate_core else None
            self.core_bus = CountingBus(self.core_gate or self.bus)
            self.core = CoreEngine(self.core_world, self.clock, self.core_bus, route_lookup=self.route_lookup,
                                   truth=self.world)
            self.events = EventStream(self.core_bus)        # the core's events and its own tick markers
            self.core_tick = CoreTick(self.core, self.core_bus, self.events)

    def _core_participant(self) -> Any:
        """
        The core's participant of its own in the bus's partition (phase 0-6c5x): what the two sides send
        each other crosses DDS, as between two processes. It keeps what the bus's writers publish with no
        reader (`retain`: a console that joins later gets the core's picture). The engine closes it.
        """
        participant = type(self.bus)(partition=self.bus.partition, domain_id=self.bus.domain_id)
        participant.retain = getattr(self.bus, "retain", frozenset())
        return participant

    def _close_core_participant(self) -> None:
        if self.core_shared_bus is not None and self.core_shared_bus is not self.bus:
            self.core_shared_bus.close()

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
        """Hand the core its agents (one process). Refused when the core builds the session's AI WAO (ai_wao)."""
        if self.ai_wao:
            raise ValueError("an engine whose core builds the AI WAO (ai_wao) takes no handed-in controllers")
        self._core_here("hand the core its agents")
        self.controllers = list(controllers)
        self.core_tick.set_controllers(self.controllers)

    def _core_here(self, what: str) -> None:
        """Refuse what needs the core's objects when the core runs in a process of its own (0-6c6e)."""
        if self.separate_core:
            raise RuntimeError(f"cannot {what}: the core runs in a process of its own (python -m corehost); "
                               "a console reaches it on the bus")

    @property
    def last_observation(self) -> Observation | None:
        """The core's observation of the last tick (human console / AI); None with the core in another process."""
        return self.core_tick.last_observation if self.core_tick is not None else None

    @property
    def controller_runner(self) -> ControllerRunner | None:
        """The runner of the agents inside the core (None: no agents, or the core in another process)."""
        return self.core_tick.controller_runner if self.core_tick is not None else None

    def submit_command(self, command: BaseCommand) -> None:
        """
        Queue a command from an external controller (e.g. the GUI).
        It is processed during the next tick.
        """

        self._core_here("submit a command")
        self.core.submit_command(command)

    def set_ai(self, enabled: bool) -> None:
        """
        Turn the agents inside the core on or off (the instructor, phase 0-6c5y): the simulator sends the
        setting and closes it with a round trip between ticks, so it takes effect at once, also while paused
        (user decision "시뮬레이터가 틱 사이에 전달").
        """
        self.simulator.send_ai_setting(enabled)
        self.take_between_ticks()

    def submit_decision(self, decision) -> None:
        self._core_here("submit a decision")
        self.core.submit_decision(decision)

    def staff(self, position: str, agent: str) -> None:
        self._core_here("staff a position")
        self.core.staff(position, agent)

    def tick(self) -> SimulationStepResult:
        """
        Advance the simulation by one tick: the simulator's and the
        core's steps in the order of the class docstring.
        """

        if (self.core_side is not None or self.separate_core) and self.recorded:
            self._check_recording()         # before anything of the tick (0-6c6b)
        if self.separate_core and self.recorder is not None and not self.recorded:
            # (the core records only a session announced as recorded: its part would be missing)
            raise ValueError("a session with a core in a process of its own is recorded only as announced (recorded)")
        self.clock.advance()
        dt = self.clock.delta_time
        self.world.state.tick = self.clock.tick
        self.world.state.time = self.clock.time
        tick, now = self.clock.tick, self.clock.time

        # the simulator's inputs of the tick, in the order of two processes (phase 0-6c5q): its
        # operations steps and its radar plots go before the core starts its tick
        truth = self._simulator_inputs(tick, now)
        self._sim_marker(v1.TickPhase.PHASE_INPUT_COMPLETE)

        # the core's tick on those inputs up to its commands (phase 0-6c5r: the core's half, runtime.core_tick);
        # a core side has run it on the marker (phase 0-6c5t), a core in another process on its own (0-6c6e)
        if self._core_local:
            self.core_tick.commands(self.observation_picture, getattr(self.observation_model, "name", "IDEAL"),
                                    truth, self.scenario)
        # the simulator flies the tick (phase 0-6c5j: one call per side), then the core ends it: it takes the
        # simulator's messages, STCA (the simulated losses only for a core that reads the ground truth,
        # bridge T16), its relationships at a recorded checkpoint of this tick (0-6c5e), its state for the
        # simulator (phase 0-6c2) and flight data (0-6c5k), its events, and its part of the result (0-6c5f)
        conflicts = self.simulator.fly(dt, tick, now)
        checkpoint = self._checkpoint_due()
        record = self.recorder is not None
        side = self.core_side
        if side is not None:
            # what the coordinator still hands a core side in one process (a TRUTH comparison's losses); a core
            # side of a session announced as recorded takes whether it records and its checkpoints from the
            # announcement (0-6c6b, checked at the start of the tick); otherwise they come from here
            if not self.recorded:
                due = getattr(self.recorder, "checkpoint_due", None)
                side.checkpoint_due, side.record = (due if callable(due) else None), record
            side.losses, side.last_end = conflicts, None
        self._sim_marker(v1.TickPhase.PHASE_FLIGHT_DONE)
        if self.separate_core:
            # the core's part stays in its process: the result carries the simulator's (its events as the core
            # numbered them, phase 0-6c5h)
            core_part, events = CoreStepResult(tick=tick, time=now), None
        elif side is None:
            core_part, events = self.core_tick.end(conflicts, checkpoint, record)
        else:
            core_part, events = side.last_end       # its end on the marker (the pump raised if it did not come)
            if side.checkpoint != checkpoint:
                raise ValueError(f"the core's checkpoint ({side.checkpoint}) is not the recorder's ({checkpoint}) at "
                                 f"t={self.clock.time}: the announced recording does not match the recorder")

        # the simulator's end once the core has ended the tick (phase 0-6c5q): its relationships on the
        # core's state, its score of the core's events read on the bus (0-6c5g)
        score_result, scenario_result = self.simulator.end_tick(conflicts, dt, checkpoint)
        # and its part, joined with the core's
        truth_part = self.simulator.step_result(events or [], conflicts, score_result, scenario_result, record=record)
        result = SimulationStepResult.join(core_part, truth_part, truth_part.events if events is None else events)

        if self.recorder is not None:
            self.recorder(result)
            checkpoint = getattr(self.recorder, "maybe_checkpoint", None)
            if callable(checkpoint):
                checkpoint(self)

        return result

    def _check_recording(self) -> None:
        """
        A core side records as the session announced (0-6c6b): the recorder (with its checkpoints) must be the
        one announced, attached before the first tick; with the core in a process of its own, a recorder of the truth
        part with the announced header (0-6c6f).
        """
        interval = getattr(self.recorder, "checkpoint_interval_s", None)
        if not callable(getattr(self.recorder, "checkpoint_due", None)) or (
                interval is not None and float(interval) != float(self.checkpoint_interval_s)):
            raise ValueError("a core side records as the session announced: an engine announced as recorded needs "
                             "its recorder, with the announced checkpoint_interval_s")
        if self.separate_core and (hasattr(self.recorder, "core")
                                   or getattr(self.recorder, "header", None) != self.record_header):
            # its core writes the core part with the announced header (0-6c6f): this one the truth part, the same header
            raise ValueError("with the core in a process of its own the recorder writes the truth part only "
                             "(recording.session_recorder.TruthPartRecorder), with the announced header")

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
        checkpoint does the same inside the tick (phase 0-6c5e). With a
        core side the simulator reads that state once a core marker counted
        it (0-6c5v): it goes with a round trip between ticks.
        """
        self._core_here("refresh the core's relationships")
        if self.operations is None:
            return
        self.core_world.relationships.update(self.core)
        self.core.send_state(v1.CoreStatePoint.CSP_TICK_END)
        if self.sim_side is not None:
            self.take_between_ticks()
        else:
            self.simulator.take_core_state()
        self.world.truth_relationships.update(self.simulator)

    def _initialize_scenario(self) -> None:
        if self.scenario is None:
            return

        self.scenario.initialize(
            self.world,
        )
        model = getattr(self.scenario, "observation_model", None)
        if model is not None:
            self.observation_model = model
        self._open_core_session()
        if self._session_operations is not None and not getattr(self.observation_model, "publishes_system_tracks",
                                                                 False):
            # phase 0-6b4b (T19): a session's picture is the core's tracker's, never the ground truth
            raise ValueError(f"scenario {type(self.scenario).__name__} gives no radar observation "
                             "(IDEAL / single RADAR were retired, phase 0-6b4b)")
        self._reset_observation()
        # radar plots travel on the engine's bus (slice F1): each side's half of the model on it (0-6c5c),
        # through that side's counting view (0-6c5m; a model without halves publishes as the simulator)
        for half in self._observation_halves(core_first=True):
            attach = getattr(half, "attach_bus", None)
            if callable(attach):
                attach(self.sim_bus if half is self.observation_plotting else self.core_bus)
        operations = self._session_operations
        self.world.state.metadata.update({
            "scenario": type(self.scenario).__name__,
            "position": getattr(operations, "trainee_position", None),
            "seed": getattr(operations, "seed", None),
        })
        self._bind_simulator_operations()
        self._bind_observation()
        self._publish_session()

    def _open_core_session(self) -> None:
        """
        The core builds its operations in its own world (phase 0-6c5b) from the session the
        simulator announces (SessionInfo, phase 0-6c5o): it rebuilds the plan from the
        session's settings, as a core in a process of its own does from the bus. The
        simulator announces the session first and closes it with PHASE_BETWEEN_TICKS; the
        core answers with its state at CSP_START and PHASE_BETWEEN_TAKEN when it has opened
        (the start's first round trip between ticks, phase 0-6c5p).
        """
        plan = getattr(self.scenario, "plan", None)
        if plan is not None and self.core_world is self.world:
            raise ValueError(f"scenario {type(self.scenario).__name__} builds a session plan: "
                             "it declares builds_session_plan (the core needs a world of its own)")
        from scenario.session_rebuild import session_plan

        if plan is None:
            self._session_info = None
            self.core.open_session(None)        # (a core in another process has a plan: _check_separate)
            return
        if self.record_header is None and self.make_record_header is not None:
            self.record_header = self.make_record_header(plan)     # (the plan's trainee position and settings)
        info = self._session_info_of(plan)
        # (the core engine imports no scenario code: whoever runs the core rebuilds the plan)
        rebuilt = session_plan(info)
        _check_rebuilt(plan, rebuilt, type(self.scenario).__name__)
        # the session on the bus (a reader takes it as the start of a session); a session that then
        # fails to open is withdrawn again (close). The simulator's view counts it: the marker that closes
        # it announces it (phase 0-6c5w), so that a core waits for it
        if self.separate_core:
            self._wait_for_core()
        self._session_info = info
        self.sim_bus.publish(topics.SESSION, info)
        self._sim_sent_between()
        if self._core_local:
            self.core.open_session(rebuilt)
            self.core_tick.open_agents(info)
        # (a core side has opened it on the marker, with its own rebuild, and answered: phase 0-6c5t; a core in
        # another process the same, 0-6c6e)

    def _wait_for_core(self) -> None:
        """
        A core in a process of its own reads what the simulator sends from the session's first marker (0-6c6e):
        wait until DDS found its readers of each topic the simulator writes for it and the simulator's gate found its
        writers, then drop what came of the core meanwhile (a core that ran an earlier session hands its events'
        history to a reader it finds, uncounted). A reader or writer of another participant is taken for the core's:
        a second simulator or core on the partition is not told apart.
        """
        try:
            self.bus.wait_for_readers(self._read_by_core, self.core_wait_s)
            # and its writers of what the simulator reads (whose history, if any, then comes before the settle)
            self.sim_gate.wait_for_writers(self.core_wait_s)
        except TimeoutError as error:
            raise TimeoutError(f"no core read the session in {self.core_wait_s} s: start it with python -m corehost on "
                               f"the same partition ({error})") from None
        wallclock.sleep(SETTLE_S)
        self.sim_gate.drop_held()
        self.sim_side.drop()

    @property
    def _session_operations(self) -> Any | None:
        """
        What the engine reads of the session's operations (its trainee position and seed; None: no session): the
        core's, or with the core in another process the scenario's plan, which says the same and is there before the
        simulator binds its own operations (0-6c6e).
        """
        return getattr(self.scenario, "plan", None) if self.separate_core else self.operations

    def _bind_simulator_operations(self) -> None:
        """
        The simulator's part of the session's operations (phase 0-6c3a); it
        places the sorties already in a MOA, the core takes their coordination.
        """

        operations = self.simulator.bind_operations()
        if operations is None:
            return
        # the core's state as the session starts (phase 0-6c3c2), its answer to the SessionInfo (0-6c5p;
        # a core side answered on the marker, phase 0-6c5t)
        if self._core_local:
            self.core.send_state(v1.CoreStatePoint.CSP_START)
            self._core_took_between()
        self.simulator.take_core_state()
        operations.initialize(self.world)
        self.take_between_ticks()

    def take_between_ticks(self) -> None:
        """
        The round trip between ticks (phase 0-6c5p, user decision "틱 사이 왕복"):
        the core takes what the simulator sent outside a tick's steps (session
        start, the instructor's runway or wind, also while paused; phase
        0-6c3b2; the instructor's AI on/off, 0-6c5y) right after it was sent,
        so it takes effect at once as before. The simulator closes what it
        sent with PHASE_BETWEEN_TICKS; the core answers with its state only
        when its operations took something (phase 0-6c5d; not for an AI
        setting, which changes no state it sends) and with PHASE_BETWEEN_TAKEN, and the simulator takes that
        copy before its next tick. A core side answers on the marker (phase 0-6c5t).
        """

        if not self._core_local:
            try:
                self._sim_sent_between()
            finally:
                self.simulator.take_core_state()
            return
        self._sim_sent_between()
        try:
            self.core.take_between_ticks()
        finally:
            self.core_tick.take_ai_setting()
            self._core_took_between()
            self.simulator.take_core_state()

    def _sim_sent_between(self) -> None:
        """The simulator's marker after what it sent between ticks (0-6c5p), stamped with the last tick ended."""
        self._sim_marker(v1.TickPhase.PHASE_BETWEEN_TICKS)

    def _sim_marker(self, phase: v1.TickPhase) -> None:
        """
        A marker of the simulator with its counts since its last one (0-6c5m); a gated core takes it
        and is handed the messages it counts (phase 0-6c5s), as a core in a process of its own. A core
        side reads the marker on the bus, admits them itself and answers (phase 0-6c5t); the simulator
        then admits what the core's answer counts through its own gate (phase 0-6c5v).
        """
        sent = self.sim_bus.take_sent()
        self.sim_markers.time_sync(self.clock.tick, self.clock.time, phase, "sim", sent)
        if self.core_side is not None:
            try:
                self.core_side.pump(expected=1)
            except BaseException:
                # the core's answer if it went before the step raised (a message between ticks the core
                # refused), so that the simulator takes the state it counts
                self.sim_side.admit_arrived()
                raise
            # the core's answer and what it counts for the simulator (phase 0-6c5v)
            self.sim_side.wait(phase, self.clock.tick)
        elif self.separate_core:
            self.sim_side.wait(phase, self.clock.tick, self.core_timeout_s)     # a core in another process (0-6c6e)
        elif self.core_gate is not None:
            self.core_gate.admit(sent)

    def _core_took_between(self) -> None:
        """The core's marker after its answer between ticks (0-6c5p): the simulator goes on once it has it."""
        self.events.time_sync(self.clock.tick, self.clock.time, v1.TickPhase.PHASE_BETWEEN_TAKEN, "core",
                              self.core_bus.take_sent())

    def _session_info_of(self, plan) -> v1.SessionInfo:
        """
        The session as the simulator announces it (SessionInfo, phase 0-4), from the plan it
        built (phase 0-6c5o, the simulator owns the session): trainee position, clock at T+0,
        observation model, the session's settings and the airspace's MOAs and test areas (0-4d,
        for a console that reads only the bus and builds its static data from the same files),
        and what the core rebuilds the plan from (the setup's scenario name, live civil traffic).
        """

        from recording.session_recorder import SCHEMA_VERSION

        seed = plan.seed
        if not (isinstance(seed, int) and 0 <= seed < 2**32):
            # the core rebuilds the plan with SessionInfo.seed (uint32): another seed would give another plan
            raise ValueError(f"session seed {seed!r} does not fit SessionInfo.seed (0 .. 2**32-1)")
        rate = self.clock.tick_rate
        if not (isinstance(rate, int) and 1 <= rate < 2**16):
            # a core in a process of its own takes its tick length from SessionInfo.tick_rate_hz (uint16, 0-6c6c)
            raise ValueError(f"tick rate {rate!r} does not fit SessionInfo.tick_rate_hz (1 .. 2**16-1 Hz)")
        scenario = type(self.scenario).__name__[:32]
        return v1.SessionInfo(
            session_id=f"{scenario}/{seed}"[:40],
            mode=v1.SystemMode.MODE_TRAINING,
            trainee_position=(plan.trainee_position or "")[:24],
            scenario=scenario,
            seed=seed,
            start_clock_s=float(plan.clock_offset_s or 0.0),
            observation_model=str(getattr(self.observation_model, "name", "IDEAL"))[:16],
            schema_version=SCHEMA_VERSION,
            config_json=json.dumps(plan.session_config or {}, sort_keys=True, default=str),
            has_clock=plan.clock_offset_s is not None,
            moas=[moa_id for moa_id, moa in plan.airspace.moas.items() if moa.kind != "TEST"],
            test_areas=[moa_id for moa_id, moa in plan.airspace.moas.items() if moa.kind == "TEST"],
            setup=str(getattr(self.scenario, "setup", ""))[:24],
            live_civil=bool(getattr(self.scenario, "civil_is_live", False)),
            ai_wao=bool(self.ai_wao), ai_resolve_conflicts=bool(self.ai_resolve_conflicts),
            recorded=bool(self.recorded), checkpoint_interval_s=float(self.checkpoint_interval_s),
            tick_rate_hz=rate, record_json=self._record_json(),
        )

    def _record_json(self) -> str:
        """The recorded session's log name and header (SessionInfo.record_json, 0-6c6f); empty when none is given."""
        if not self.recorded or self.record_name is None or self.record_header is None:
            return ""
        from recording.parts import record_json

        return record_json(self.record_name, self.record_header)

    def _publish_session(self) -> None:
        """
        What a console reads of the session after its SessionInfo (published as the core opens
        the session, again on reset, phase 0-6c5p): the bases' runways and winds (0-4d; only for a
        core the coordinator runs, a core side sends its own, 0-6c6d) and the day plan.
        """

        operations = self._session_operations
        if operations is None or self._session_info is None:
            return
        # the bases' runways and winds (0-4d), right after the session: a console draws them before the first tick
        # (a core side sent them as it opened the session, 0-6c6d)
        if self._core_local:
            operations.flight_data.publish_aerodromes(self.core_bus)
        # the day plan (phase 0-4b3): the sorties not yet airborne have no strip; the simulator
        # files it from its own copy of the plan (phase 0-6b4a, not the core's sortie objects)
        self.day_plan.publish(self.sim_bus, self.simulator.operations.script.sorties.values())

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
        """
        The core's half of the observation model (phase 0-6c5c: RadarPicture, the tracker's picture);
        a core side's own (phase 0-6c5t: it builds it from the session's site records); None with the core in
        another process (0-6c6e).
        """
        if self.separate_core:
            return None
        if self.core_side is not None:
            return self.core_side.picture
        return getattr(self.observation_model, "picture", self.observation_model)

    def _observation_halves(self, core_first: bool = False) -> list:
        """
        The two halves the engine binds, each once (a model without halves is both); only the
        simulator's with a core side, which binds its own picture (the model's stays unused).
        """
        if not self._core_local:
            return [self.observation_plotting]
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
        operations = self.operations
        if not self._core_local:
            pass        # a core side gave its picture the flight data as it opened the session (phase 0-6c5t)
        elif not callable(getattr(picture, "set_flight_data", None)):
            return
        elif operations is not None:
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

    def _simulator_inputs(self, tick: int, now: float) -> dict[UUID, AircraftState]:
        """
        The simulator's part of a tick before the core's (phase 0-6c5q, the order of two
        processes): the scenario's update (spawns), its operations steps
        (sim.operations.SimulatedOperations; each message carries its step, docs/architecture/21
        section 16.2) on its copy of the core's state of the end of the last tick or of the
        answer between ticks (phases 0-6c2, 0-6c5d, 0-6c5p), and the radar plots of the
        aircraft it flies (the observation model's simulator half, phase 0-6c4b). Returns the
        aircraft's true states the plots were made of.
        """
        self.simulator.update_scenario(now)
        self.simulator.run_operations(now, tick)            # nothing without a session (its own operations)
        truth = self._create_aircraft_state_snapshot()
        self.simulator.publish_plots(self.observation_plotting, truth, now)
        return truth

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
        delivered yet (a console must not apply it after the next session's SessionInfo). The core's
        flight data goes from the core's participant, whose readers drop theirs too (0-6c5x); a core side
        withdraws its own (0-6c6d: CoreSide.end_session on the next session's marker, CoreProcess.close).
        """

        simulated = self.simulator.operations
        # a core side withdraws its own session's flight data (0-6c6d: on the next session's marker, or as it
        # closes); the coordinator only for a core it runs itself
        flight_data = getattr(self.operations, "flight_data", None) if self._core_local else None
        core_bus = self.core_shared_bus
        if flight_data is not None:
            # the session's strips and MOA states end with it (phase 0-4), sent by the core where it sends them
            flight_data.withdraw(core_bus, keep=(topics.AERODROMES, topics.FLIGHT_ENDED))
        # undelivered messages of the old session go; the new session's readers start empty (the core's on its
        # participant too, 0-6c5x)
        self.bus.clear()
        if core_bus is not None and core_bus is not self.bus:
            core_bus.clear()
        if self.core_gate is not None:
            self.core_gate.drop_held()      # and what the core's gate held of it
        if self.sim_gate is not None:
            self.sim_gate.drop_held()       # and the simulator's, with the core's markers it had not admitted
            self.sim_side.drop()
        # and the old session's counts: the next session's first markers count its own messages (0-6c5m; a core
        # side drops its own as its session ends, 0-6c6d)
        if self._core_local:
            self.core_bus.take_sent()
        self.sim_bus.take_sent()
        # its day plan too (phase 0-4b3), after the clear: a console keeps the plan across a
        # SessionInfo (it may come first on DDS), so the disposes must reach it
        self.day_plan.withdraw(self.bus)
        if simulated is not None and simulated.encounters is not None:
            simulated.encounters.withdraw()     # its filed plans end with the session (the consoles' copy)
        if flight_data is not None:
            # and the runways (0-4d) and the ended flights (0-4d3), kept across a SessionInfo like the plan
            flight_data.withdraw(core_bus)

    def close(self) -> None:
        """
        End the engine on a bus that outlives it (a simulator host that loads another scenario,
        phase 0-4d2): the session's messages as on reset, the radar sites, and the readers of the
        core, the observation and the session's operations, so they no longer collect messages; and
        the core's participant of its own (0-6c5x), also when one of those steps raised.
        """

        try:
            self._close_sides()
        finally:
            self._close_core_participant()

    def _close_sides(self) -> None:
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
        if self.core_process is not None:
            self.core_process.close()       # its session's flight data withdrawn (0-6c6d), then the same readers
        elif self._core_local:
            if operations is not None:
                operations.close_readers()
            self.core_tick.close()
            self.core.close()
        self.simulator.close()
        if self.sim_side is not None:
            try:
                self.sim_side.close()
            finally:
                self.sim_gate.close_sources()

    def reset(self) -> None:
        """
        Reset the runtime and re-initialise the scenario.
        """

        self.clock.reset()
        split = not self._core_local
        if not split:
            # (a core side, or a core in another process, lets go of its session itself, on the marker that announces
            # the next one, 0-6c6d)
            self.core.reset()
            self.core_tick.reset()
        self.simulator.reset()
        self._reset_observation()

        self._end_session()
        self.world.clear()
        if not split:
            self.core_world.clear()
            if self.operations is not None:
                self.operations.close_readers()     # the old session's core stops reading (and its gated readers go)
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
        return self.simulator.aircraft_states()
