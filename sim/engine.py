"""
Simulator engine - the simulator's side of a tick (phase 0-2 slice E,
docs/architecture/21_phase0_engine_split.md).

The simulator's part of the operations (sim.operations: counterpart
positions, scripted and real traffic, encounters), scenario updates,
guidance and aircraft dynamics, the state-change events of the
manoeuvres (runtime.state_events), the training evaluation on the
ground truth (loss of separation, score; the score reads the core's
work from its Event messages, phase 0-6c5g), the scenario result and the
radar sites' plots for the core's tracker (publish_plots, phase 0-6c4b). Its
events and coordination messages go to the core through its outbox
(sim.outbox, phase 0-6c3b2); the core numbers the events. The
coordinator (runtime.simulation_engine.SimulationEngine) calls these
steps in the tick order; the operational core's side is
runtime.core_engine.CoreEngine.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from bus import topics, v1
from conflict.conflict_detector import ConflictDetector
from knowledge.nav_mode import NavMode
from navigation.navigation_follower import NavigationFollower
from navigation.route_tracker import RouteTracker
from physics.aircraft_dynamics import AircraftDynamics
from runtime.event_stream import event_of
from runtime.simulation_step_result import TruthStepResult, is_simulator_event
from runtime.state_events import StateEventTracker
from runtime.world_state import StateHistory
from scoring.scoring_engine import ScoringEngine
from sim.core_view import CoreView
from sim.evaluation import SeparationEvaluation
from sim.operations import SimulatedOperations
from sim.outbox import SimOutbox
from sim.pilot import FlyingAircraft, PseudoPilot


class SimulatorEngine:
    def __init__(self, world, scenario=None, bus=None, clock=None) -> None:
        self.world = world
        self.scenario = scenario
        self.bus = bus
        # the session clock, advanced by whoever drives the ticks (the coordinator in one process)
        self.clock = clock
        # what the simulator sends the core: its events, coordination and command progress, with their place in the tick
        self.outbox = SimOutbox(bus)
        # the simulator's part of the session's operations (bind_operations, phase 0-6c3a)
        self.operations: SimulatedOperations | None = None
        # the pseudo-pilot flies the core's clearances (ClearanceIssued) once they reach the simulator
        self.pilot = PseudoPilot(FlyingAircraft(world, lambda: self.core_view))
        self._clearances = bus.reader(topics.CLEARANCE) if bus is not None else None
        # the core's state, at each hand-off of the tick (runtime.core_state, phase 0-6c3c2)
        self._core_state = bus.reader(topics.CORE_STATE) if bus is not None else None
        # the last reason of the agents inside the core per flight, for the instructor (phase 0-6c5z)
        self._ai_notes = bus.reader(topics.AI_NOTES) if bus is not None else None
        self.ai_notes: list = []
        # the core's numbered events (topics.EVENTS) the score reads, in a session (bind_operations, phase 0-6c5g)
        self._core_events = None
        # the simulator's own events the core numbered this tick, with their ids (take_core_events, phase 0-6c5h)
        self._numbered: list = []
        self.conflict_detector = ConflictDetector()
        self.scoring_engine = ScoringEngine()
        self.scoring_enabled = True
        self.evaluation = SeparationEvaluation()
        # state-change / command-lifecycle events (runtime.state_events)
        self.state_events = StateEventTracker()
        self.history = StateHistory()
        self.last_conflicts: list = []

    @property
    def time(self) -> float:
        return self.clock.time

    @property
    def core_view(self) -> CoreView | None:
        """The simulator's copy of the core's state (sim.core_view); None without a session's operations."""
        return self.operations.core if self.operations is not None else None

    def take_core_state(self) -> None:
        """
        The core's state as it handed it to the simulator (phase 0-6c2, a
        hand-off of the lockstep; a CoreSnapshot message since 0-6c3c2):
        the simulator's copy (sim.core_view.CoreState) becomes the newest;
        so do the notes of the agents inside the core (ai_notes, 0-6c5z).
        """
        if self._ai_notes is not None:
            sent = self._ai_notes.take()
            if sent:
                self.ai_notes = list(sent[-1].notes)
        view = self.core_view
        if self._core_state is None or view is None:
            return
        for message in self._core_state.take():
            view.take(message)

    def send_ai_setting(self, enabled: bool) -> None:
        """
        The instructor's AI on/off for the agents inside the core (0-6c5y): the simulator sends it, and the
        coordinator closes it with a round trip between ticks.
        """
        if self.bus is not None:
            stamp = v1.Stamp(tick=self.clock.tick, time_s=self.clock.time)
            self.bus.publish(topics.AI_SETTING, v1.AiSetting(stamp=stamp, enabled=bool(enabled)))

    def publish_plots(self, model, truth: dict, time: float) -> None:
        """
        The radar sites' plots of the simulated aircraft (`truth`: their
        states now) on the bus, for the core's tracker (phase 0-6c4b; the
        observation model's simulator half, runtime.observation_model).
        """
        model.publish_plots(truth, time)

    def fly_clearances(self) -> None:
        """
        The clearances the core issued this tick, in order (they come with
        the core's state, phase 0-6c2); the motion they cause is theirs
        (state events, command progress).
        """
        if self._clearances is not None:
            for clearance in self._clearances.take():
                self.state_events.follow(clearance, self.pilot.apply(clearance))

    def bind_operations(self) -> SimulatedOperations | None:
        """
        The simulator's part of the session that just started: built from
        the scenario's plan of the session (scenario.session_plan.SessionPlan,
        the one the core was built from, phase 0-6c4a) with its real traffic
        and encounters, on the engine's bus. The coordinator then calls
        `operations.initialize` and takes what it sent (take_between_ticks).
        A scenario without a plan (engine unit tests) has no operations.
        """

        if self.operations is not None:
            self.operations.close_readers()
            self.operations = None
        if self._core_events is not None:
            self._core_events.close()
            self._core_events = None
        self.outbox.sent, self._numbered = None, []
        plan = getattr(self.scenario, "plan", None)
        if plan is None:
            return None
        if self.bus is not None:
            self._core_events = self.bus.reader(topics.EVENTS)
            # a transient-local topic (DDS) hands a new reader the writer's history, an earlier session's events
            # on a bus that outlives sessions; this session's core has published none yet (it does in its tick).
            # A gated reader's take gives only what was admitted: its clear drops what came (runtime.sim_side)
            drop = getattr(self._core_events, "clear", None)
            if drop is None:
                drop = self._core_events.take
            drop()
            self.outbox.sent = {}
        self.operations = SimulatedOperations(
            plan,
            self.outbox,
            live_traffic=getattr(self.scenario, "live_traffic", None),
            encounters=getattr(self.scenario, "encounters", None),
        )
        self.operations.attach_bus(self.bus)
        # the scenario's result is judged on the simulator's side (its copy of the core's state)
        self.scenario.bind_simulator(self.operations)
        return self.operations

    def close(self) -> None:
        """Stop reading the core's clearances and the filed plans (the engine ended on a bus that outlives it)."""
        if self._clearances is not None:
            self._clearances.close()
        if self._core_state is not None:
            self._core_state.close()
        if self._ai_notes is not None:
            self._ai_notes.close()
        if self._core_events is not None:
            self._core_events.close()
        if self.operations is not None:
            self.operations.close_readers()

    def run_operations(self, now: float, tick: int) -> None:
        """
        The simulator's operations steps of a tick
        (sim.operations.SimulatedOperations): late MOA occupants and
        sorties, transits and encounters, civil and live traffic, reports.
        Each message it sends carries its step, where the core takes it
        among its own steps (runtime.core_engine.CoreEngine.run_operations,
        phase 0-6c5i). Nothing without a session.
        """
        operations = self.operations
        if operations is None:
            return
        operations.begin_tick(now, tick)
        operations.launch_sorties(self.world)
        operations.fly_transits(self.world)
        operations.start_civil(self.world)
        operations.report(self.world)

    def update_scenario(self, time: float) -> None:
        if self.scenario is None:
            return
        self.scenario.update(
            world=self.world,
            simulation_time=time,
        )

    def move(self, dt: float = 1.0) -> None:
        """Guidance (route tracking, navigation / holding), then dynamics."""
        RouteTracker.update_world(
            self.world,
        )
        NavigationFollower.update_world(
            self.world,
            dt,
        )
        AircraftDynamics.update_world(
            world=self.world,
            dt=dt,
        )

    def fly(self, dt: float, tick: int, time: float) -> list:
        """
        The simulator's flight steps of a tick, after the core handed it its
        state and clearances (CSP_COMMANDS): the clearances flown, guidance
        and dynamics, the state-change events and clearance progress
        (SS_MOTION), the losses of separation (SS_SEPARATION, returned). The
        core takes the messages of both steps afterwards
        (runtime.core_engine.CoreEngine.take_flight, phase 0-6c5j).
        """
        self.take_core_state()
        self.fly_clearances()
        self.move(dt)
        self.record_state(tick, time)
        return self.evaluate_separation(tick, time)

    def end_tick(self, conflicts: list, dt: float, checkpoint: bool = False) -> tuple:
        """
        The simulator's end of a tick, after the core's (phase 0-6c5k): it
        takes the core's state of the end of the tick, updates the
        simulated world's relationships (at a recorder checkpoint up to
        this tick, phase 0-6c5e), scores the tick from the losses of
        separation and the core's events read on the bus (phase 0-6c5g;
        None with scoring off) and returns that with the scenario result.
        """
        self.take_core_state()
        self.world.truth_relationships.maybe_update(self)
        if checkpoint:
            self.world.truth_relationships.update(self)
        core_events = self.take_core_events()
        score_result = self.score(conflicts, core_events, dt) if self.scoring_enabled else None
        return score_result, self.scenario_result()

    def record_state(self, tick: int, time: float) -> None:
        """State-change events of this tick's motion, and the state history."""
        core = self.core_view
        with self.outbox.step(v1.SimStep.SS_MOTION):
            self.state_events.update(self.world, core, tick, time, self.outbox.emit)
            # the clearances' progress (and those for no flying aircraft, cancelled when flown)
            for command_id, status, changed in self.state_events.drain_progress():
                self.outbox.progress(command_id, status, changed, time)
        self.history.record(self.world.state)

    def evaluate_separation(self, tick: int, time: float) -> list:
        """Loss of separation on the ground truth (sim/evaluation.py), not between sorties under weapons control."""
        with self.outbox.step(v1.SimStep.SS_SEPARATION):
            conflicts = self.evaluation.update(self.world, self.conflict_detector, self.weapons_control_pairs(),
                                               tick, time, self.outbox.emit)
        self.last_conflicts = conflicts
        return conflicts

    def weapons_control_pairs(self) -> set[frozenset]:
        """
        Pairs not monitored for loss of separation: sorties both under
        weapons control are separated by their MOA blocks. The owner is
        the core's hand-off record (FlightStrip, via CoreView, phase
        0-6b3d); the same rule as the core's STCA
        (runtime.core_engine.CoreEngine.excluded_pairs).
        """

        core = self.core_view
        if core is None:
            return set()
        mission = [a.id for a in self.world.aircraft() if str(core.owner(a.id) or "").startswith("WC-")]
        return {frozenset((a, b)) for index, a in enumerate(mission) for b in mission[index + 1:]}

    def take_core_events(self) -> list:
        """
        Every event the core published this tick (topics.EVENTS, with their
        ids; phase 0-6c5g): what the score reads of the core's work (hand-offs,
        CDCM, rejected commands). The simulator's own are among them, with the
        place in the tick it sent them (origin "sim"); the simulator takes
        their ids for the events it sent (phase 0-6c5h: step_result). None
        read without a session.
        """
        if self._core_events is None:
            return []
        events = [event_of(message) for message in self._core_events.take()]
        sent = self.outbox.sent if self.outbox.sent is not None else {}
        for event in events:
            kept = sent.get(event.order[1]) if event.order is not None else None
            # a sequence number of an earlier outbox (DDS history of another session) fits no step and kind
            if kept is None or kept[0] != event.order[0] or kept[1].kind != event.kind:
                continue
            del sent[event.order[1]]
            own = kept[1]
            own.id, own.origin = event.id, event.origin
            self._numbered.append(own)
        return events

    def score(
        self,
        conflicts: list,
        events: list[Any] | None = None,
        dt: float = 1.0,
    ):
        """
        This tick's score: the losses of separation (`conflicts`) and, in a
        session, the holding aircraft the trainee owns and the core's `events`
        as the simulator read them (take_core_events).
        """
        operations = self.operations

        if operations is None:
            return self.scoring_engine.evaluate(
                conflicts,
            )

        trainee = operations.trainee_position
        core = operations.core
        holding = sum(
            1
            for aircraft in self.world.aircraft()
            if aircraft.nav_mode is NavMode.HOLD
            and core.owner(aircraft.id) == trainee
        )

        return self.scoring_engine.evaluate_step(
            conflicts,
            events or [],
            dt,
            holding_aircraft=holding,
            trainee_position=trainee,
        )

    def scenario_result(self):
        if self.scenario is None:
            return None
        return self.scenario.result(
            self.world,
        )

    def aircraft_states(self) -> dict:
        """Copies of every simulated aircraft's state (the ground truth's, owned by the WorldState)."""
        states = self.world.state.entity_states
        return {aircraft.id: deepcopy(states[aircraft.id]) for aircraft in self.world.aircraft()}

    def step_result(self, events: list, conflicts: list, score_result=None, scenario_result=None, *,
                    record: bool = False) -> TruthStepResult:
        """
        The simulator's side of this tick (phase 0-6c5f): its own events (in
        a session the ones it sent that the core numbered this tick, with the
        ids it read back, phase 0-6c5h; without one, one process only, those
        of the tick's `events`), the losses of separation, every aircraft's
        true state and, for a recorder (`record`) in a session, its simulated
        data (recording.track_info.simulated_track_info), the score and the
        scenario result.
        """
        track_info = {}
        if record and self.operations is not None:
            from recording.track_info import simulated_track_info

            track_info = {aircraft.id: simulated_track_info(aircraft) for aircraft in self.world.aircraft()}
        if self._core_events is not None:
            # in a session, the events it sent that the core numbered this tick (take_core_events), in its order
            own, self._numbered = self._numbered, []
        else:
            own = [event for event in events if is_simulator_event(event)]      # one process only
        return TruthStepResult(
            tick=self.clock.tick,
            time=self.clock.time,
            events=own,
            conflicts=conflicts,
            aircraft_states=self.aircraft_states(),
            track_info=track_info,
            score_result=score_result,
            scenario_result=scenario_result,
        )

    def final_score(self):
        return self.scoring_engine.score if self.scoring_enabled else None

    def reset(self) -> None:
        self.last_conflicts = []
        self.evaluation.reset()
        self.state_events.reset()
        self.history.clear()
        self.scoring_engine.reset()
        if self._clearances is not None:
            self._clearances.take()
        if self._core_state is not None:
            self._core_state.take()
        if self._ai_notes is not None:
            self._ai_notes.take()
        self.ai_notes = []
        if self._core_events is not None:
            self._core_events.take()
        if self.outbox.sent is not None:
            self.outbox.sent.clear()
        self._numbered = []
