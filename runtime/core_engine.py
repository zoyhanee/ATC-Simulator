"""
Core engine - the operational core's side of a tick (phase 0-2 slice E,
docs/architecture/21_phase0_engine_split.md).

Commands (through the control boundary), decisions, position staffing
and control authority, scheduled events, the STCA, the flight-data
publication, and what the simulator reports: its events, numbered here,
and its coordination messages (`take_from_simulator`, phase 0-6c3b2).
The coordinator (runtime.simulation_engine.SimulationEngine) calls these
steps in the tick order; the simulator's side is
sim.engine.SimulatorEngine.

The core has a World of its own in a session (operations, catalog,
relationships, its events; phase 0-6c5b) and sees no aircraft there. A run
without flight plans shares the simulated world (one process only), so
command validation (T8) and the control boundary's labels read it as the
core's `world`. STCA input (T16), authority grants and the core's labels
(T9) read the simulated world as `truth`, only on the truth path (a run
without flight plans or a TRUTH comparison) - see docs/architecture/21
section 5.
"""

from __future__ import annotations

from uuid import UUID

from bus import topics, v1
from commands.authority import ControlAuthority
from commands.base_command import BaseCommand
from commands.command_processor import CommandProcessor
from commands.command_queue import CommandQueue
from commands.command_result import CommandResult
from conflict.prediction import ConflictPredictor, observed_tracks, system_tracks
from core.stca import StcaMonitor
from operations.operations import Operations
from runtime.command_registry import CommandRegistry
from runtime.control_boundary import ControlBoundary
from runtime.core_state import CoreStateSender
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.scheduler import Scheduler
from runtime.sim_event import EventKind, SimEvent
from runtime.simulation_step_result import CoreStepResult, is_simulator_event
from runtime.simulator_link import SimulatorLink
from runtime.state_events import AXIS as COMMAND_AXIS


class CoreEngine:
    def __init__(self, world, clock, bus, route_lookup=None, truth=None) -> None:
        # the core's world: in a session its own (phase 0-6c5b); without flight plans the simulated one
        self.world = world
        # the simulated world, read only by the truth bridges (reads_ground_truth); the coordinator passes it
        # in one process. None: no ground truth at all (a core in a process of its own)
        self.truth = truth
        self.clock = clock
        self.bus = bus
        # the core's own route database (traffic.routes.RouteLookup: origin / destination of the live
        # ADS-B flights by callsign), looked up by the core itself as a real system would (phase 0-6c4d,
        # the user's choice); None: no lookup (simulated or replayed traffic). The simulator has its own
        # for the ground truth.
        self.route_lookup = route_lookup
        self.scheduler = Scheduler(clock)
        self.event_processor = EventProcessor(world)
        self.command_processor = CommandProcessor(
            world=world,
            authority=ControlAuthority(
                aircraft_ids=set(),
            ),
        )
        self.command_queue = CommandQueue()
        self.command_log = CommandRegistry()
        self.control = ControlBoundary(
            world=world,
            bus=bus,
            processor=self.command_processor,
            registry=self.command_log,
            clock=clock,
        )
        self.last_command_results: list[CommandResult] = []
        # decisions (DECISION_MADE) and the commands they cause
        self.pending_decisions: list = []
        self._external_inputs: list = []           # the console's ControlInputs of this tick (0-4c)
        self._decision_events: dict = {}
        self._decision_objectives: dict = {}
        # who staffs which control position (CONTROLLER_STAFFED)
        self.operators: dict = {}
        self.auto_staffing = True
        # who staffs a position from outside the core (0-5b): the agent of the last control input
        # with that issuer ("RuleBasedWAO@WAO1" from an AI process, "HUMAN@WAO1" from a console);
        # it holds the position while no controller inside the core does
        self.external_staff: dict = {}
        self._staffed_inside: set = set()
        self.scheduled_staffing: list = []
        # STCA input: "OBSERVED" (system tracks from the observation, like a
        # real STCA) or "TRUTH"; an alert is held for stca_hold_s after the
        # last prediction (hysteresis against radar noise)
        self.conflict_predictor = ConflictPredictor()
        self.stca = StcaMonitor()
        self.stca_source = "OBSERVED"
        self.stca_hold_s = 8.0
        self.last_predictions: list = []
        # the core's state for the simulator at each hand-off of the tick (phase 0-6c3c2)
        self.state_sender = CoreStateSender()
        # the flight command each aircraft follows per axis (aircraft_id, axis) -> (event id, command, command id)
        # until the simulator reports it completed or cancelled: a newer one on the axis supersedes it (0-6c3c1)
        self._flown: dict = {}
        # the simulator's events, coordination messages and command progress, taken at their place in the tick
        self.simulator_link = SimulatorLink(world, bus, self.apply_command_progress)

    def begin_operations(self, now: float, tick: int) -> None:
        """The tick's clock for the operations (before it takes what was sent between ticks)."""
        operations = self.world.operations
        if operations is not None:
            operations.begin_tick(now, tick)

    def run_operations(self) -> None:
        """
        The core's operations steps of a tick (operations.Operations), after
        the simulator ran its own (sim.engine.SimulatorEngine.run_operations):
        the messages of each simulator step are taken at that step's place
        among the core's, so events are numbered as when the two sides were
        called in turn (phase 0-6c5i).
        """
        operations = self.world.operations
        if operations is None:
            return
        take = self.take_from_simulator
        operations.reserve_upcoming()
        take(v1.SimStep.SS_LAUNCH)
        operations.review_cdcm(self.world)
        take(v1.SimStep.SS_TRANSITS)                   # with the flight plans filed (encounters)
        take(v1.SimStep.SS_CIVIL)
        operations.take_adsb(self.world)               # the live ADS-B reports the simulator sent at SS_CIVIL
        take(v1.SimStep.SS_REPORT)

    def take_from_simulator(self, step: v1.SimStep) -> None:
        """The simulator's events (numbered here), coordination and progress of `step` (runtime.simulator_link)."""
        self.simulator_link.take(step)

    def take_flight(self) -> None:
        """
        The messages of the simulator's flight steps (sim.engine.SimulatorEngine.fly,
        phase 0-6c5j): its state-change events and the progress of the
        clearances the aircraft follow (SS_MOTION), then its losses of
        separation (SS_SEPARATION).
        """
        self.take_from_simulator(v1.SimStep.SS_MOTION)
        self.take_from_simulator(v1.SimStep.SS_SEPARATION)

    def end_tick(self, checkpoint: bool = False) -> None:
        """
        The core's end of a tick, before its events go out: its
        relationships (every radar sweep; brought up to this tick at a
        recorder checkpoint, phase 0-6c5e), its state for the simulator
        (CSP_TICK_END, with its STCA alerts) and its flight data (one call
        since phase 0-6c5k).
        """
        self.world.relationships.maybe_update(self)
        if checkpoint:
            self.world.relationships.update(self)
        self.send_state(v1.CoreStatePoint.CSP_TICK_END)
        self.publish_flight_data()

    def take_between_ticks(self) -> None:
        """
        What the simulator sent outside a tick's steps (session start, the
        instructor's runway or wind): the core takes it and, if it took
        anything, answers with its state (CSP_OPERATIONS, phase 0-6c5d) -
        also when it refused a message (its ValueError is raised after the
        state went), since the others were applied. Nothing taken, nothing
        sent: the simulator's copy of the end of the last tick is the state.
        """
        taken = self.simulator_link.taken
        try:
            self.simulator_link.take(v1.SimStep.SS_BETWEEN_TICKS)
        finally:
            if self.simulator_link.taken != taken:
                self.send_state(v1.CoreStatePoint.CSP_OPERATIONS)

    def send_state(self, point: v1.CoreStatePoint) -> None:
        """The core hands its state to the simulator, with its last STCA predictions (runtime.core_state)."""
        operations = self.world.operations
        if operations is None:
            return
        stamp = v1.Stamp(tick=self.clock.tick, time_s=self.clock.time)
        message = self.state_sender.message(operations, self.world.catalog, self.last_predictions, stamp, point)
        self.bus.publish(topics.CORE_STATE, message)

    def grant_scenario_authority(self, scenario) -> None:
        """
        Legacy scenarios without hand-off procedures give the
        controller authority over every aircraft.
        """

        if scenario is None or self.world.operations is not None:
            return

        if not getattr(scenario, "grants_authority_on_spawn", True):
            return

        for aircraft in self._truth_aircraft():
            self.command_processor.authority.grant(aircraft.id)

    def update_staffing(self, controllers) -> None:
        for position, agent in self.scheduled_staffing:
            self.staff(position, agent)
        self.scheduled_staffing.clear()
        operations = self.world.operations
        if not self.auto_staffing or operations is None or not operations.trainee_position:
            return
        position = operations.trainee_position
        agent = self.external_staff.get(position, f"HUMAN@{position}")
        self._staffed_inside.discard(position)
        for controller in controllers:
            if getattr(controller, "position", None) == position and getattr(controller, "enabled", True):
                agent = f"{type(controller).__name__}@{position}"
                self._staffed_inside.add(position)
                break
        if self.operators.get(position) != agent:
            self.staff(position, agent)

    def _staff_from_outside(self, message) -> None:
        """
        A control input from outside the core names who sent it (0-5b): an AI
        process staffs the trainee position as its agent, a console as HUMAN,
        unless a controller inside the core holds it.
        """

        operations = self.world.operations
        position = message.issuer
        if not self.auto_staffing or operations is None or position != operations.trainee_position:
            return
        ai = message.origin == v1.Origin.ORIGIN_AI and message.agent
        agent = f"{message.agent}@{position}" if ai else f"HUMAN@{position}"
        self.external_staff[position] = agent
        if position not in self._staffed_inside and self.operators.get(position) != agent:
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

    def receive_inputs(self, observation_id: str | None = None) -> None:
        """
        Take the control inputs sent from outside the core (the console's
        ControlInput, phase 0-4c): their decisions are recorded with this
        tick's, before the agents'; their commands are handled first in
        process_commands. `observation_id`: the core's observation the
        console saw when it decided (the last one).
        """

        self._external_inputs = self.control.intake(observation_id)
        for external in self._external_inputs:
            if external.error is None:                 # an input the core could not read names no one
                self._staff_from_outside(external.message)
            if external.decision is not None:
                self.pending_decisions.append(external.decision)

    def submit_decision(self, decision) -> None:
        """
        Record a decision (runtime.decision.Decision) made outside the
        controllers (human console); its commands carry decision_id.
        """

        self.pending_decisions.append(decision)

    def record_decisions(self, agent_decisions) -> None:
        """DECISION_MADE for the decisions of this tick: the console's (submit_decision), then the agents'."""
        decisions = list(self.pending_decisions)
        self.pending_decisions.clear()
        decisions.extend(agent_decisions)
        self._decision_events = {}
        for decision in decisions:
            self._emit_decision(decision)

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

    def apply_command_progress(self, progress) -> None:
        """Record the simulator's command status changes (command_id, status, tick).

        EXECUTING / COMPLETED / CANCELLED of flight commands come from the
        simulator, which follows the manoeuvre (CommandProgress); it never
        writes the records. A command that ended is no longer followed;
        a record that already ended (cancelled by a newer command) stays so.
        """
        for command_id, status, tick in progress:
            record = self.command_log.records.get(command_id)
            if record is not None and record.status not in ("COMPLETED", "CANCELLED"):
                record.set_status(status, tick)
            if status in ("COMPLETED", "CANCELLED"):
                for key, flown in list(self._flown.items()):
                    if flown[2] == command_id:
                        del self._flown[key]

    def process_commands(self) -> None:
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

        externals, self._external_inputs = self._external_inputs, []
        for external in externals:                   # the console's, in the order they came
            if external.decision is not None:
                event_id = self._decision_events.get(external.decision.decision_id)
                external.decision_event_id = "" if event_id is None else str(event_id)
            for command in external.commands:
                self._handle(command, command)

        while not self.command_queue.empty():
            submitted = self.command_queue.pop()
            self._handle(submitted, self.control.receive(submitted))

    def _handle(self, submitted, command) -> None:
        """Validate and apply one command (as received), record it, answer it."""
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

    def _supersede(self, event: SimEvent, aircraft_id, command_id: str) -> None:
        """
        A flight command replaces the one the aircraft follows on the same
        axis (runtime.state_events.AXIS): the core issued both, so it
        cancels the older one and raises COMMAND_SUPERSEDED (phase 0-6c3c1).
        """
        name = event.data.get("command", "")
        axis = COMMAND_AXIS.get(name)
        if axis is None or aircraft_id is None:
            return
        key = (aircraft_id, axis)
        previous = self._flown.get(key)
        if previous is not None:
            previous_event, previous_command, previous_id = previous
            record = self.command_log.records.get(previous_id) if previous_id is not None else None
            if record is not None:
                record.set_status("CANCELLED", event.tick)
            self.world.emit(SimEvent(
                tick=event.tick, kind=EventKind.COMMAND_SUPERSEDED, sim_time=event.sim_time,
                source=event.source, target=event.target, cause=previous_event,
                data={"callsign": event.data.get("callsign"), "command": previous_command,
                      "command_id": previous_id, "status": "CANCELLED",
                      "superseded_by": event.id, "superseded_by_command": command_id},
            ))
        self._flown[key] = (event.id, name, command_id)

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
        entity = self._simulated(aircraft_id)
        return getattr(entity, "callsign", None)

    def _emit_command_event(self, result: CommandResult, receiver: str | None = None) -> None:
        command = result.command
        operations = self.world.operations
        callsign = None
        aircraft_id = getattr(command, "aircraft_id", None)

        if operations is not None and aircraft_id is not None:
            callsign = operations.callsign_for(aircraft_id)
        elif aircraft_id is not None:
            entity = self._simulated(aircraft_id)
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
                self._supersede(event, aircraft_id, record.command_id)
                # the simulator's pseudo-pilot flies it (state-change events and completion are the simulator's)
                self.control.issue_clearance(command, record.command_id, event.id)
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

    def process_events(self) -> list[BaseEvent]:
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

    def excluded_pairs(self) -> set[frozenset]:
        """
        Pairs excluded from separation monitoring: sorties that are
        both under weapons control are separated by their MOA blocks.
        The simulator's loss of separation evaluation applies the same
        rule itself (sim.engine.SimulatorEngine.weapons_control_pairs).
        """

        operations = self.world.operations

        if operations is None:
            return set()

        # flights the core hands to weapons control (hand-off records, phase 0-3c)
        mission = [
            flight_id
            for flight_id, owner in operations.handoff.owners().items()
            if str(owner or "").startswith("WC-")
        ]

        return {
            frozenset((a, b))
            for index, a in enumerate(mission)
            for b in mission[index + 1:]
        }

    def _pair_callsigns(self, pair: frozenset) -> list[str]:
        operations = self.world.operations
        names = []
        for aircraft_id in pair:
            if operations is not None and operations.knows_callsign(aircraft_id):
                names.append(operations.callsign_for(aircraft_id))
                continue
            # aircraft without a flight plan: label from the simulated aircraft (truth bridge T9)
            entity = self._simulated(aircraft_id)
            names.append(getattr(entity, "callsign", str(aircraft_id)[:8]))
        return sorted(names)

    def predict_conflicts(self, observation, losses: list) -> None:
        """
        STCA on the system tracks (ontology 05; core/stca.py): the
        observation made at the start of the tick holds the radar plots
        and the state before this tick's motion, so the tracks are
        dead-reckoned over their age plus the tick. Aircraft without a
        radar track get no alert. `losses` (the ground truth's) is read only
        on the truth path (reads_ground_truth).
        """

        operations = self.world.operations
        excluded = self.excluded_pairs()
        if self.stca_source == "OBSERVED" and observation is not None and operations is not None:
            # the core's tracks and flight data (phase 0-3c). An alert lasts while both are
            # system tracks or flights the core manages (hand-off records: held over a track loss).
            # A pair already in loss of separation is alerted like any other (phase 0-3d: the
            # core does not know the ground truth's losses); a track without a speed estimate
            # yet is checked against the current separation only
            present = set(observation.aircraft_states) | set(operations.handoff.owners())
            tracks = observed_tracks(
                observation, self.clock.time + self.clock.delta_time, operations.flight_rules_of,
            )
        else:
            # scenarios without flight plans / TRUTH comparison (T16): pairs in loss of
            # separation (ground truth) get no alert
            excluded = excluded | {frozenset((c.first_aircraft_id, c.second_aircraft_id)) for c in losses}
            aircraft = list(self._truth_aircraft())
            present = {a.id for a in aircraft}
            tracks = aircraft
            if self.stca_source == "OBSERVED" and observation is not None:
                tracks = system_tracks(
                    observation, aircraft, self.clock.time + self.clock.delta_time,
                )
        now = self.clock.time
        raised = self.stca.update(
            now, self.conflict_predictor.predict(tracks, exclude=excluded), excluded, present, self.stca_hold_s,
        )
        self.last_predictions = self.stca.predictions()

        for pair in raised:
            prediction = self.stca.alerts[pair].prediction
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
        self.stca.publish(self.bus, now, self._pair_callsigns)

    def publish_flight_data(self) -> None:
        """End of tick: changed flight strips and MOA states (operations.flight_data)."""
        store = getattr(self.world.operations, "flight_store", None)
        if store is not None:
            store.burn(self.clock.delta_time)       # fuel estimates (phase 0-3b)
        publish = getattr(self.world.operations, "publish_flight_data", None)
        if callable(publish):
            publish(self.world)

    def step_result(self, events: list[BaseEvent], observation, *, record: bool = False) -> CoreStepResult:
        """
        The core's side of this tick (phase 0-6c5f): its own of the tick's
        `events` (both sides', in the order it numbered them), the command
        results, the air picture `observation` it showed and, for a recorder
        (`record`), its flight data of every track it sees and flight it
        holds (recording.track_info.core_flight_data).
        """
        operations = self.world.operations
        flight_data = {}
        if record and operations is not None:
            from recording.track_info import core_flight_data

            flight_data = core_flight_data(operations, observation)
        return CoreStepResult(
            tick=self.clock.tick,
            time=self.clock.time,
            events=[event for event in events if not is_simulator_event(event)],
            command_results=self.last_command_results.copy(),
            observation=observation,
            flight_data=flight_data,
        )

    @property
    def time(self) -> float:
        return self.clock.time

    @property
    def reads_ground_truth(self) -> bool:
        """
        The core reads the ground truth (`truth`) - truth bridges T1 / T9 / T16 of a
        session without flight plans, or STCA on the truth for comparison: such a
        run stays in one process (phase 0-6c5); a session's core never does.
        """
        return self.world.operations is None or self.stca_source != "OBSERVED"

    def _truth_aircraft(self):
        """The simulated aircraft, on the truth path only (none for a session's core unless STCA TRUTH)."""
        if self.truth is None or not self.reads_ground_truth:
            return iter(())
        return self.truth.aircraft()

    def _simulated(self, aircraft_id):
        """A simulated aircraft for a label (T9), on the truth path only."""
        if self.truth is None or not self.reads_ground_truth:
            return None
        return self.truth.get_entity(aircraft_id)

    def open_session(self, plan) -> None:
        """
        The core's operations built from the session's plan (scenario.session_plan,
        phase 0-6c5b: the core builds its own, the scenario only the plan), in the
        core's world. Whoever runs the core rebuilds the plan from the session's
        SessionInfo (scenario.session_rebuild, phase 0-6c5o). No plan: a run without
        flight plans.
        """

        if plan is None:
            return
        operations = Operations.from_plan(plan)
        self.world.operations = operations
        operations.initialize(self.world)
        self.bind_operations()

    def bind_operations(self) -> None:
        operations = self.world.operations

        if operations is None:
            return

        attach = getattr(operations, "attach_bus", None)
        if callable(attach):
            attach(self.bus)
        adsb = getattr(operations, "adsb", None)
        if adsb is not None:
            adsb.routes = self.route_lookup

        authority = self.command_processor.authority
        trainee = operations.trainee_position

        def on_change(aircraft_id: UUID, owner: str) -> None:
            if owner == trainee:
                authority.grant(aircraft_id)
            else:
                authority.revoke(aircraft_id)

        operations.handoff.set_callback(on_change)

    def submit_command(self, command: BaseCommand) -> None:
        """
        Queue a command from an external controller (e.g. the GUI).
        It is processed during the next tick.
        """

        self.command_queue.push(command)


    def close(self) -> None:
        """
        The engine ends on a bus that outlives it (phase 0-4d2): withdraw the STCA alerts as on
        reset and stop reading the console's inputs.
        """

        self.stca.withdraw(self.bus)
        self.control.close()
        self.simulator_link.close()

    def reset(self) -> None:
        self.scheduler.clear()
        self.command_queue.clear()
        self.control.reset()
        self.last_command_results.clear()
        self.last_predictions = []
        self.stca.withdraw(self.bus)
        self.stca.reset()
        self.pending_decisions.clear()
        self._external_inputs = []
        self._decision_events = {}
        self._decision_objectives = {}
        self.command_log.reset()
        self.operators.clear()
        self.external_staff.clear()
        self._staffed_inside.clear()
        self.scheduled_staffing.clear()
        self.simulator_link.clear()
        self.state_sender.reset()
        self._flown.clear()
        self.command_processor.authority.aircraft_ids.clear()
