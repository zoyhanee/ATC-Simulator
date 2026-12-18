"""
The core's part of a tick, phase by phase (phase 0-6c5r,
docs/architecture/21_phase0_engine_split.md).

A tick has two halves on the core's side, each run when the simulator's
marker before it has come (bus.lockstep):

* `commands` after PHASE_INPUT_COMPLETE: the core's operations steps
  (taking the simulator's messages at each step's place), staffing, the
  console's control inputs, its picture from the radar plots on the bus,
  the agents inside the core (RuleBasedWAO, user decision
  "코어 프로세스 안") and their notes for the instructor (AiNotes,
  0-6c5z), the commands and their events; then its state after
  the commands (CSP_COMMANDS) and PHASE_COMMANDS_DONE.
* `end` after PHASE_FLIGHT_DONE: the simulator's flight messages, STCA,
  the end of the tick (relationships, state, flight data), the tick's
  domain events on the bus and the core's part of the step result; then
  PHASE_TICK_DONE.

The one-process engine (runtime.simulation_engine.SimulationEngine) calls
both halves between the simulator's; a core driven by the simulator's
markers on the bus (runtime.core_side.CoreSide, phase 0-6c5t) calls them
on those markers, as a core in a process of its own does. Like the core engine, this module imports
nothing of the simulator, the scenarios, physics, navigation or scoring.
"""

from __future__ import annotations

from typing import Any

from bus import topics, v1
from controller.controller_runner import ControllerRunner
from controller.rule_based_wao import RuleBasedWAO
from runtime.core_engine import CoreEngine
from runtime.event_stream import EventStream
from runtime.observation import Observation
from runtime.simulation_step_result import CoreStepResult


class CoreTick:
    """The core's two halves of a tick, with the agents it runs and the observation they decide on."""

    def __init__(self, core: CoreEngine, bus: Any, events: EventStream) -> None:
        self.core = core
        # the core's counting view of the bus: what it sent since its last marker goes on the next one (0-6c5m)
        self.bus = bus
        self.events = events
        # the agents inside the core and their runner (None: no agents); the instructor turns them on and off with
        # the simulator's AiSetting between ticks (0-6c5y, user decision "시뮬레이터가 틱 사이에 전달")
        self.controllers: list = []
        self._ai_settings = bus.reader(topics.AI_SETTING)
        self.ai_enabled: bool | None = None     # the last setting taken (None: none yet, the agents' own)
        # the agents' last reason per flight as last sent to the simulator, for the instructor (0-6c5z, user
        # decision "코어가 따로 보냄")
        self._notes_sent: list = []
        self.controller_runner: ControllerRunner | None = None
        # the observation of the last tick: the agents' and the console's (its control inputs name it)
        self.last_observation: Observation | None = None
        self._observation: Observation | None = None
        self._processed: list = []

    @property
    def operations(self) -> Any | None:
        """The core's operations of the session (operations.Operations); None without flight plans."""
        return self.core.world.operations

    def set_controllers(self, controllers: list) -> None:
        """The agents that decide inside the core, each tick on the core's observation."""
        self.controllers = controllers       # the caller's list itself, as before (the engine copies it)
        self._apply_ai_setting()             # agents set after the instructor's setting follow it too
        self.controller_runner = (ControllerRunner(controllers=self.controllers, command_queue=self.core.command_queue)
                                  if self.controllers else None)

    def open_agents(self, info: v1.SessionInfo) -> None:
        """
        The agents inside the core of the session the simulator announced (phase 0-6c6a, user decision
        "세션 알림에 실음"): a RuleBasedWAO on the core's own operations when the session has one, with the
        session's settings. A session without one keeps the agents the coordinator handed in (one process).
        """
        operations = self.operations
        if not info.ai_wao or operations is None:
            return
        self.set_controllers([RuleBasedWAO(operations.airspace, operations.trainee_position or None,
                                           resolve_conflicts=info.ai_resolve_conflicts)])

    def take_ai_setting(self) -> None:
        """
        The instructor's AI on/off the simulator sent between ticks (0-6c5y): the agents inside the core
        follow the last one. The round trip's marker counts it, so a core behind the gate gets it there.
        """
        settings = self._ai_settings.take()
        if settings:
            self.ai_enabled = bool(settings[-1].enabled)
            self._apply_ai_setting()

    def _apply_ai_setting(self) -> None:
        if self.ai_enabled is not None:
            for controller in self.controllers:
                controller.enabled = self.ai_enabled

    def close(self) -> None:
        """Stop reading the AI settings (a core on a bus that outlives it)."""
        self._ai_settings.close()

    def reset(self) -> None:
        """
        Forget the last observation, the tick in progress and the notes sent (the bus dropped them; the agents
        and their runner stay).
        """
        self._notes_sent = []
        self.last_observation = None
        self._observation = None
        self._processed = []

    def commands(self, picture: Any, model: str, truth: dict | None = None, scenario: Any = None) -> None:
        """
        The core's tick up to its commands, on the inputs the simulator closed with
        PHASE_INPUT_COMPLETE. `picture`: the core's half of the observation model (its tracker
        takes the radar plots on the bus), `model` its name. `truth` (the aircraft's true states)
        and `scenario` are read only without flight plans (one process only: a picture of the
        truth, authority on every aircraft of a legacy scenario).
        """
        core = self.core
        clock = core.clock
        operations = self.operations
        if operations is not None:
            # its operations steps: it starts its tick, takes what was sent between ticks and not taken
            # yet (nothing in a session, every sender closes it with the round trip, 0-6c5p), then takes the
            # simulator's messages of each step at that step's place (phase 0-6c5i)
            core.begin_operations(clock.time, clock.tick)
            core.take_between_ticks()
            core.run_operations()
        core.grant_scenario_authority(scenario)
        core.update_staffing(self.controllers)
        # the console's control inputs (decided on the last observation)
        core.receive_inputs(getattr(self.last_observation, "observation_id", None))
        observation = self.run_controller(picture, model, truth or {})
        if operations is not None:
            operations.set_picture(observation)     # core air picture for validation
        core.process_commands()
        self._processed = core.process_events()
        self._observation = observation
        # lockstep hand-off (phase 0-6c2): the core's state after this tick's commands, then its mid-tick marker
        core.send_state(v1.CoreStatePoint.CSP_COMMANDS)
        self.events.time_sync(clock.tick, clock.time, v1.TickPhase.PHASE_COMMANDS_DONE, "core", self.bus.take_sent())

    def end(self, losses: list, checkpoint: bool, record: bool) -> tuple[CoreStepResult, list]:
        """
        The core's end of the tick, once the simulator closed its flight with PHASE_FLIGHT_DONE:
        it takes the simulator's flight messages, predicts conflicts (STCA) and ends the tick
        (its relationships at a recorded `checkpoint`, its state for the simulator, flight data,
        phase 0-6c5k); the tick's domain events go out, then PHASE_TICK_DONE. `losses`: the
        simulated losses of separation, read only by a core that reads the ground truth (bridge
        T16, one process only). Returns the core's part of the step result and the tick's events
        (the commands' and the domain events).
        """
        core = self.core
        clock = core.clock
        core.take_flight()
        core.predict_conflicts(self.last_observation, losses if core.reads_ground_truth else [])
        core.end_tick(checkpoint)
        domain_events = core.world.drain_events()
        self.events.publish(domain_events)
        events = self._processed + domain_events
        part = core.step_result(events, self._observation, record=record)
        self.events.time_sync(clock.tick, clock.time, v1.TickPhase.PHASE_TICK_DONE, "core", self.bus.take_sent())
        return part, events

    def run_controller(self, picture: Any, model: str, truth: dict) -> Observation:
        """The core's observation of the tick, the agents' decisions on it, and their record."""
        observation = self.observe(picture, model, truth)
        self.last_observation = observation
        runner = self.controller_runner
        if runner is not None:
            runner.run(observation)
        self.core.record_decisions(runner.decisions if runner is not None else [])
        self.send_ai_notes()
        return observation

    def send_ai_notes(self) -> None:
        """
        The agents' last reason per flight (RuleBasedWAO.rationale, also of a decision that gave no command),
        all of them and only when they changed, for the instructor's picture (phase 0-6c5z). The core's
        PHASE_COMMANDS_DONE counts it.
        """
        notes = []
        for controller in self.controllers:
            for callsign, text in (getattr(controller, "rationale", None) or {}).items():
                notes.append(v1.AiNote(str(callsign)[:16], str(text)[:256]))
        if notes == self._notes_sent:
            return
        self._notes_sent = notes
        clock = self.core.clock
        self.bus.publish(topics.AI_NOTES, v1.AiNotes(stamp=v1.Stamp(tick=clock.tick, time_s=clock.time), notes=notes))

    def observe(self, picture: Any, model: str, truth: dict) -> Observation:
        """
        What the agents perceive (ontology 05): the core's picture of the tick. The simulator has
        sent the plots of the aircraft it flies, the core's tracker takes them (phase 0-6c4b);
        tracks the model does not see are left out. The true states are read only without
        flight plans (T1, one process only).
        """
        core = self.core
        clock = core.clock
        operations = self.operations
        perceived, quality = picture.track(truth, clock.time)

        if operations is None:
            return Observation(
                tick=clock.tick,
                aircraft_states=perceived,
                time=clock.time,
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
            tick=clock.tick,
            aircraft_states=perceived,
            time=clock.time,
            position=operations.trainee_position,
            tracks=tracks,
            moa_status=operations.board.snapshot(),
            alerts=list(core.last_predictions),
            observer=operations.trainee_position,
            quality=quality,
            model=model,
        )
