"""
State-change and command-lifecycle events.

Aircraft motion is integrated every tick; the event log records its
boundaries (ontology 04: State Change Event), so a session can be
followed - and its commands traced to their effect - from the events:

    COMMAND_EXECUTED (HeadingCommand 270)
        -> TURN_STARTED        cause = command
        -> HEADING_CHANGED     cause = command
        -> COMMAND_COMPLETED   cause = command

Events
------
TURN_STARTED / HEADING_CHANGED     turns of 10 deg or more (not in holds)
CLIMB_STARTED / DESCENT_STARTED / ALTITUDE_CHANGED   (level-off)
SPEED_CHANGED                      speed changes of 10 kt or more, when
                                   the new speed is reached
HOLDING_STARTED                    a WAO-controlled sortie enters a hold

Command lifecycle: COMMAND_EXECUTED (issued and applied) ->
COMMAND_COMPLETED when the target is reached, or COMMAND_SUPERSEDED
when a newer command on the same axis replaces it first. The
command's CommandRecord (runtime.command_registry) follows:
ACKNOWLEDGED -> EXECUTING (first motion it causes) -> COMPLETED, or
CANCELLED. The tracker follows the clearances the pseudo-pilot flies
(`follow`, ClearanceIssued) and only reports EXECUTING / COMPLETED /
CANCELLED (drain_progress; the simulator sends them as CommandProgress,
phase 0-6c3c1); the core applies them to its records. A newer command
on the same axis is the core's to see (it issued both): it raises
COMMAND_SUPERSEDED and cancels the older one itself
(runtime.core_engine.CoreEngine), and the tracker only follows the
newer one. Hand-off, reassignment and identification commands are
completed by the engine in the tick they are processed.

Live ADS-B tracks are excluded (their motion comes from the feed).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.nav_mode import NavMode
from navigation.heading_math import heading_error
from runtime.sim_event import EventKind, SimEvent

TURN_MIN_DEG = 10.0
SPEED_MIN_KT = 10.0

AXIS = {
    "HeadingCommand": "lateral",
    "DirectToCommand": "lateral",
    "HoldCommand": "lateral",
    "ResumeNavigationCommand": "lateral",
    "AltitudeCommand": "vertical",
    "VerticalSpeedCommand": "vertical",
    "SpeedCommand": "speed",
    "ResumeCruiseCommand": "speed",
}

# the command a flight clearance carries (ClearanceIssued) by its name in the core (runtime.control_boundary)
COMMAND_OF_KIND = {
    v1.CommandKind.CMD_HEADING: "HeadingCommand",
    v1.CommandKind.CMD_DIRECT_TO: "DirectToCommand",
    v1.CommandKind.CMD_HOLD: "HoldCommand",
    v1.CommandKind.CMD_RESUME_NAV: "ResumeNavigationCommand",
    v1.CommandKind.CMD_ALTITUDE: "AltitudeCommand",
    v1.CommandKind.CMD_VERTICAL_SPEED: "VerticalSpeedCommand",
    v1.CommandKind.CMD_SPEED: "SpeedCommand",
    v1.CommandKind.CMD_RESUME_CRUISE: "ResumeCruiseCommand",
}


@dataclass
class _Motion:
    turning: bool = False
    turn_from: float = 0.0
    turn_cause: str | None = None
    vertical: int = 0
    speed_changing: bool = False
    speed_from: float = 0.0
    holding: bool = False


@dataclass
class _Active:
    event_id: str
    command: str
    issued_tick: int
    command_id: str | None = None
    executing: bool = False


@dataclass
class StateEventTracker:
    motions: dict = field(default_factory=dict)
    # (aircraft_id, axis) -> active command
    active: dict = field(default_factory=dict)
    # (command_id, status, tick) not yet handed to the core's command registry
    progress: list = field(default_factory=list)
    _tick: int = 0

    def reset(self) -> None:
        self.motions.clear()
        self.active.clear()
        self.progress.clear()

    def drain_progress(self) -> list[tuple[str, str, int]]:
        """The command status changes since the last drain, oldest first.

        The simulator does not write the core's command records: it reports
        EXECUTING / COMPLETED / CANCELLED here and sends them to the core
        (CommandProgress, sim.engine.SimulatorEngine.record_state).
        """
        progress, self.progress = self.progress, []
        return progress

    def _report(self, active: _Active, status: str, tick: int) -> None:
        if active.command_id is not None:
            self.progress.append((active.command_id, status, tick))

    # -- command lifecycle ------------------------------------------------

    def follow(self, clearance: v1.ClearanceIssued, aircraft: Aircraft | None) -> None:
        """
        The pseudo-pilot flies `clearance` on `aircraft` (None: not flying):
        its motion from now on is caused by the clearance's COMMAND_EXECUTED
        event. A command it replaces on the same axis was cancelled by the
        core, which issued both (COMMAND_SUPERSEDED); a clearance for an
        aircraft that is not flying is cancelled here.
        """
        command = COMMAND_OF_KIND.get(clearance.command.body.discriminator, "")
        axis = AXIS.get(command)
        if axis is None:
            return
        tick = clearance.stamp.tick
        active = _Active(clearance.executed_event or "", command, tick, clearance.command_id or None)
        if aircraft is None:
            self._report(active, "CANCELLED", tick)
            return
        key = (aircraft.id, axis)
        replaced = self.active.get(key)
        if replaced is not None and replaced.command_id != active.command_id:
            # the core cancelled it when it recorded the newer one; reported too in case the core
            # flew it on another aircraft (a duplicate callsign), so that it never stays open
            self._report(replaced, "CANCELLED", tick)
        self.active[key] = active

    def _cause(self, aircraft_id, axis: str) -> str | None:
        active = self.active.get((aircraft_id, axis))
        if active is None:
            return None
        if not active.executing:
            # the first motion caused by the command: it is executing
            active.executing = True
            self._report(active, "EXECUTING", self._tick)
        return active.event_id

    def _complete(self, emit, tick, time, aircraft, axis, **data) -> None:
        active = self.active.pop((aircraft.id, axis), None)
        if active is None:
            return
        self._report(active, "COMPLETED", tick)
        emit(SimEvent(
            tick=tick, kind=EventKind.COMMAND_COMPLETED, sim_time=time, target=aircraft.callsign, origin="sim",
            cause=active.event_id, data={"callsign": aircraft.callsign, "command": active.command,
                                         "command_id": active.command_id, "status": "COMPLETED", **data},
        ))

    # -- per tick -------------------------------------------------------

    def update(self, world, core, tick: int, time: float, emit) -> None:
        """
        The state-change events of this tick's motion, given to `emit`.
        `core`: the simulator's view of the core (sim.core_view.CoreView),
        None without operations.
        """
        self._tick = tick
        present = set()
        for aircraft in list(world.aircraft()):
            if aircraft.metadata.get("adsb_hex"):
                continue
            present.add(aircraft.id)
            motion = self.motions.setdefault(aircraft.id, _Motion())
            self._lateral(emit, core, tick, time, aircraft, motion)
            self._vertical(emit, tick, time, aircraft, motion)
            self._speed(emit, tick, time, aircraft, motion)
            self._lifecycle(emit, tick, time, aircraft)
        for aircraft_id in [a for a in self.motions if a not in present]:
            del self.motions[aircraft_id]
        for key in [k for k in self.active if k[0] not in present]:
            # aircraft left the simulation before the command completed
            self._report(self.active.pop(key), "CANCELLED", tick)

    def _emit(self, emit, kind, tick, time, aircraft, cause=None, **data) -> None:
        emit(SimEvent(tick=tick, kind=kind, sim_time=time, target=aircraft.callsign, origin="sim",
                      cause=cause, data={"callsign": aircraft.callsign, **data}))

    def _lateral(self, emit, core, tick, time, aircraft: Aircraft, motion: _Motion) -> None:
        state = aircraft.state
        holding = aircraft.nav_mode is NavMode.HOLD
        if holding and not motion.holding:
            motion.holding = True
            motion.turning = False
            callsign = core.sortie_callsign(aircraft.id) if core is not None else None
            if callsign is not None and core.sortie_status(callsign).value == "WAO":
                fix = aircraft.holding.fix_id if aircraft.holding else None
                self._emit(emit, EventKind.HOLDING_STARTED, tick, time, aircraft,
                           cause=self._cause(aircraft.id, "lateral"), fix=fix)
            return
        if not holding:
            motion.holding = False
        else:
            return
        target = state.target_heading
        remaining = abs(heading_error(state.heading, target % 360.0)) if target is not None else 0.0
        if not motion.turning and remaining > 0.5:
            if remaining >= TURN_MIN_DEG or (state.turn_direction is not None):
                motion.turning = True
                motion.turn_from = state.heading
                motion.turn_cause = self._cause(aircraft.id, "lateral")
                self._emit(emit, EventKind.TURN_STARTED, tick, time, aircraft, cause=motion.turn_cause,
                           heading=round(state.heading, 1), target_heading=round(target % 360.0, 1),
                           direction=state.turn_direction or ("R" if heading_error(state.heading, target) > 0 else "L"))
        elif motion.turning and remaining <= 0.5:
            motion.turning = False
            self._emit(emit, EventKind.HEADING_CHANGED, tick, time, aircraft, cause=motion.turn_cause,
                       previous=round(motion.turn_from, 1), heading=round(state.heading, 1))

    def _vertical(self, emit, tick, time, aircraft: Aircraft, motion: _Motion) -> None:
        state = aircraft.state
        vs = state.vertical_speed
        direction = 1 if vs > 50 else (-1 if vs < -50 else 0)
        if direction != motion.vertical:
            cause = self._cause(aircraft.id, "vertical")
            if direction == 1:
                self._emit(emit, EventKind.CLIMB_STARTED, tick, time, aircraft, cause=cause,
                           altitude=round(state.location.altitude), target_altitude=state.target_altitude)
            elif direction == -1:
                self._emit(emit, EventKind.DESCENT_STARTED, tick, time, aircraft, cause=cause,
                           altitude=round(state.location.altitude), target_altitude=state.target_altitude)
            else:
                self._emit(emit, EventKind.ALTITUDE_CHANGED, tick, time, aircraft, cause=cause,
                           altitude=round(state.location.altitude))
            motion.vertical = direction

    def _speed(self, emit, tick, time, aircraft: Aircraft, motion: _Motion) -> None:
        state = aircraft.state
        target = state.target_speed
        error = abs(target - state.ground_speed) if target is not None else 0.0
        if not motion.speed_changing and error >= SPEED_MIN_KT:
            motion.speed_changing = True
            motion.speed_from = state.ground_speed
        elif motion.speed_changing and error < 1.0:
            motion.speed_changing = False
            if abs(state.ground_speed - motion.speed_from) >= SPEED_MIN_KT:
                from knowledge.atmosphere import kt_to_mach

                self._emit(emit, EventKind.SPEED_CHANGED, tick, time, aircraft,
                           cause=self._cause(aircraft.id, "speed"),
                           previous=round(motion.speed_from), speed=round(state.ground_speed),
                           mach=round(kt_to_mach(state.ground_speed, state.location.altitude), 2))

    def _lifecycle(self, emit, tick, time, aircraft: Aircraft) -> None:
        state = aircraft.state
        lateral = self.active.get((aircraft.id, "lateral"))
        if lateral is not None and lateral.issued_tick < tick:
            done = False
            if lateral.command == "HeadingCommand":
                done = state.target_heading is not None and abs(heading_error(state.heading, state.target_heading % 360.0)) <= 0.5
            elif lateral.command == "DirectToCommand":
                navigation = aircraft.navigation
                done = navigation is None or getattr(navigation, "completed", lambda: False)() or aircraft.nav_mode is NavMode.HOLD
            else:   # hold entered / navigation resumed
                done = True
            if done:
                self._complete(emit, tick, time, aircraft, "lateral", heading=round(state.heading, 1))
        vertical = self.active.get((aircraft.id, "vertical"))
        if vertical is not None and vertical.issued_tick < tick:
            if vertical.command != "AltitudeCommand" or (
                state.target_altitude is not None and abs(state.location.altitude - state.target_altitude) < 1.0
            ):
                self._complete(emit, tick, time, aircraft, "vertical", altitude=round(state.location.altitude))
        speed = self.active.get((aircraft.id, "speed"))
        if speed is not None and speed.issued_tick < tick:
            if state.target_speed is None or abs(state.target_speed - state.ground_speed) < 1.0:
                self._complete(emit, tick, time, aircraft, "speed", speed=round(state.ground_speed))
