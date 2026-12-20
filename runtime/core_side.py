"""
The core driven by the simulator's markers on the bus (phase 0-6c5t,
docs/architecture/21_phase0_engine_split.md), as a core in a process of
its own runs: it learns everything of the session from the bus.

The core takes the simulator's markers (topics.TIME, sender "sim") in
order, admits the messages each counts through its gate (bus.gate,
phase 0-6c5s), sets its clock to the marker's tick and time and answers:

* PHASE_BETWEEN_TICKS: a session announced since the last marker
  (SessionInfo) is opened - the plan rebuilt from the session's settings
  (user decision "코어가 설정으로 다시 만듦"), the radar picture built from
  the session's site records, its AI WAO built if the session has one
  (0-6c6a) - and the core answers with its state at
  CSP_START; otherwise it takes what was sent between ticks and answers
  with its state if it took something (the instructor's AI on/off turns
  its agents on or off with no state answer, 0-6c5y). Then PHASE_BETWEEN_TAKEN (user
  decision "틱 사이 왕복", phase 0-6c5p).
* PHASE_INPUT_COMPLETE: the core runs its tick up to the commands (CoreTick.commands, which ends
  with PHASE_COMMANDS_DONE).
* PHASE_FLIGHT_DONE: the end of its tick (CoreTick.end, which ends with
  PHASE_TICK_DONE).

A session ends in the core too (phase 0-6c6d): a marker that announces
another session ends the open one before it admits the new one's
messages, and a withdrawn announcement (the SessionInfo disposed, no
other announced) ends it once no marker is waiting; the core withdraws
the flight data it sent and lets go of the session (CoreSide.end_session),
as the one-process coordinator's reset did for it before.

The markers after one whose step raised are answered first the next
time (the one that raised is not answered again). The SessionInfo is
keyed, so on DDS between two processes it may come after the
PHASE_BETWEEN_TICKS that closes it (DDS keeps the order of one topic
only): that marker announces it (its count of the session,
`topics.ANNOUNCED`, phase 0-6c5w), and the core waits for it.

`rebuild` makes the plan from a SessionInfo (scenario.session_rebuild.session_plan):
whoever runs the core passes it in, so this module imports nothing of the
simulator, the scenarios, physics, navigation or scoring. In one process
the coordinator pumps the core after each of the simulator's markers
(SimulationEngine with split_core); what it still hands the core
directly (runtime.core_process.CoreProcess builds the core; the console's
commands, the replay's inputs, the agents other than a session's AI WAO,
which the core builds from the SessionInfo (0-6c6a), the recorder's
checkpoints of a session not announced as recorded (one announced as
recorded the core takes from the SessionInfo, 0-6c6b), the simulated
losses of separation of an STCA TRUTH comparison) comes on the bus in a process of its own, or stays in
one process (the TRUTH comparison).

A core in a process of its own records its part of a recorded session itself (phase 0-6c6f, user decision
"코어가 자기 부분을 씀"): `recorder_for` makes the part's recorder from the SessionInfo
(recording.parts.core_part_recorder; passed in, like `rebuild`), which takes the core's part of each tick
and its checkpoints and is closed as the session ends. In one process the coordinator's recorder writes both
parts.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

from bus import topics, v1
from bus.gate import GatedBus
from bus.inproc import Disposed
from runtime.core_tick import CoreTick
from runtime.observation_model import RadarPicture

BETWEEN_TICKS = v1.TickPhase.PHASE_BETWEEN_TICKS
INPUT_COMPLETE = v1.TickPhase.PHASE_INPUT_COMPLETE
FLIGHT_DONE = v1.TickPhase.PHASE_FLIGHT_DONE


def session_picture(info: v1.SessionInfo) -> RadarPicture:
    """
    The core's radar picture of a session: its tracker built from the site records the
    session's settings carry (the ones the simulator plots with), the default sites without.
    """
    from operations.radar_sites import load_radar_sites, sites_from_records

    records = json.loads(info.config_json or "{}").get("radar_sites")
    return RadarPicture(sites=sites_from_records(records) if records else load_radar_sites())


def announces_session(mark: v1.TimeSync) -> bool:
    """Whether a marker closes a session's announcement (its count of the session, phase 0-6c5w)."""
    return any(entry.topic == topics.SESSION and entry.count for entry in mark.sent)


class CoreSide:
    """The core of a session, answering the simulator's markers it finds on the bus."""

    def __init__(self, core_tick: CoreTick, gate: GatedBus, rebuild: Callable[[v1.SessionInfo], Any],
                 shared_bus: Any, before_open: Callable[[], None] | None = None,
                 recorder_for: Callable[[v1.SessionInfo], Any] | None = None) -> None:
        self.tick = core_tick
        self.core = core_tick.core
        self.gate = gate
        self.rebuild = rebuild
        # called before a session opens (a core in a process of its own waits there until DDS found the simulator's
        # readers of what it sends, 0-6c6e)
        self.before_open = before_open
        # the recorder of the core's part of a recorded session (a core in a process of its own, 0-6c6f), the open one's
        self.recorder_for = recorder_for
        self.recorder: Any = None
        # the simulator's markers and its session, read on the bus (the core's participant of its own on DDS,
        # 0-6c5x; neither is gated; the marker that closes a session counts it, phase 0-6c5w)
        self.shared_bus = shared_bus
        self._time = shared_bus.reader(topics.TIME)
        self._session = shared_bus.reader(topics.SESSION)
        self.session: v1.SessionInfo | None = None
        self._arrived: list = []      # sessions taken from the bus and not opened yet
        self._withdrawn = False       # the open session's announcement was withdrawn (its simulator ended it)
        self.picture: RadarPicture | None = None
        # the end of the tick: whether the session is recorded and the time of its next checkpoint, as the session
        # announced (phase 0-6c6b; the recorder's rule: the session's first tick, then every interval); in one
        # process a session not announced as recorded takes both from the coordinator (`checkpoint_due`, a
        # recorder attached later); whether the last tick took one; the core's part of the last tick's result
        self.record = False
        self.checkpoint_due: Callable[[float], bool] | None = None
        self._next_checkpoint: float | None = None
        self.checkpoint = False
        # one process only: the simulated losses of separation of the tick, read by a core that reads the
        # ground truth (an STCA TRUTH comparison, bridge T16)
        self.losses: list = []
        self.last_end: tuple | None = None
        self._pending: list = []     # markers taken and not answered yet (a step that raised)

    def pump(self, expected: int = 0, timeout_s: float = 10.0) -> int:
        """
        Answer every marker of the simulator that came, in order; the number answered. With
        `expected`, wait until that many were answered (a bus that delivers later, DDS) or the
        timeout passed. A marker that announces a session waits for it within the same timeout,
        also with no `expected` (the loop of a core in a process of its own).
        """
        deadline = time.monotonic() + timeout_s
        answered = self._answer(deadline)
        while answered < expected:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"{answered} of the simulator's {expected} markers came in {timeout_s} s")
            time.sleep(0.001)
            answered += self._answer(deadline)
        self._take_sessions()
        if self._withdrawn and not self._pending:
            self.end_session()      # its simulator withdrew the session and announced no other (0-6c6d)
        return answered

    def _answer(self, deadline: float) -> int:
        answered = 0
        self._pending.extend(mark for mark in self._time.take() if mark.sender == "sim")
        while self._pending:
            mark = self._pending.pop(0)
            if mark.phase == BETWEEN_TICKS and announces_session(mark):
                # the old session ends before the new one's messages are admitted (0-6c6d): its parts let go of
                # only what they were handed of it, as the coordinator's reset did
                try:
                    self.end_session()
                except BaseException:
                    # the marker is still admitted and answered, so the two sides' markers stay paired
                    self.gate.admit(mark.sent)
                    self._set_clock(mark)
                    self._took_between()
                    raise
            self.gate.admit(mark.sent)
            self._set_clock(mark)
            clock = self.core.clock
            answered += 1
            if mark.phase == BETWEEN_TICKS:
                self._between_ticks(mark, deadline)
            elif mark.phase == INPUT_COMPLETE:
                self.tick.commands(self.picture, self.model)
            elif mark.phase == FLIGHT_DONE:
                if self._next_checkpoint is not None:
                    self.checkpoint = self._checkpoint_due(clock.time)
                else:
                    self.checkpoint = self.checkpoint_due is not None and bool(self.checkpoint_due(clock.time))
                losses = self.losses if self.core.reads_ground_truth else []
                self.last_end = self.tick.end(losses, self.checkpoint, self.record)
                self._record()
        return answered

    def _record(self) -> None:
        """The core's part of the tick that ended, and its checkpoint when the tick took one, in its recorder."""
        recorder = self.recorder
        if recorder is None:
            return
        recorder(self.last_end[0])
        if self.checkpoint:
            recorder.maybe_checkpoint(self.core)

    def _close_recorder(self) -> None:
        recorder, self.recorder = self.recorder, None
        if recorder is not None:
            recorder.close()

    @property
    def model(self) -> str:
        """The observation model's name the session announced."""
        return self.session.observation_model if self.session is not None else "IDEAL"

    def _between_ticks(self, mark: v1.TimeSync, deadline: float) -> None:
        """
        A session the marker announces is opened and answered at CSP_START; otherwise
        the core takes what was sent between ticks (a message it refuses raises after its answer,
        CoreEngine.take_between_ticks). Its marker goes either way.
        """
        core = self.core
        try:
            announced = self._announced(mark, deadline)
            if announced:
                self._open(announced[-1])
                core.send_state(v1.CoreStatePoint.CSP_START)
            else:
                core.take_between_ticks()
        finally:
            self.tick.take_ai_setting()     # the instructor's AI on/off, whatever else came (0-6c5y)
            self._took_between()

    def _set_clock(self, mark: v1.TimeSync) -> None:
        clock = self.core.clock
        clock.tick, clock.time = mark.stamp.tick, mark.stamp.time_s

    def _took_between(self) -> None:
        """The core's answer to a marker between ticks (PHASE_BETWEEN_TAKEN), with what it counted since."""
        clock = self.core.clock
        self.tick.events.time_sync(clock.tick, clock.time, v1.TickPhase.PHASE_BETWEEN_TAKEN, "core",
                                   self.tick.bus.take_sent())

    def _announced(self, mark: v1.TimeSync, deadline: float) -> list:
        """
        The sessions a marker announces (its count of the session, phase 0-6c5w), waiting for them
        until the deadline: on DDS between two processes they may come after the marker. A marker that
        announces none opens none, even one that came late after an earlier marker gave up on it.
        """
        self._take_sessions()
        if not announces_session(mark):
            self._arrived = []
            return []
        while not self._arrived:
            if time.monotonic() >= deadline:
                raise TimeoutError("the session the simulator's marker announced did not come in time")
            time.sleep(0.001)
            self._take_sessions()
        announced, self._arrived = self._arrived, []
        return announced

    def _take_sessions(self) -> None:
        """
        The sessions that came, kept for the marker that announces them; a withdrawal of the open session
        (its simulator ended it, a Disposed SessionInfo) ends it once no marker is waiting, unless another
        session came after it (a reset, which the marker announcing it ends).
        """
        for info in self._session.take():
            if not isinstance(info, Disposed):
                self._arrived.append(info)
                self._withdrawn = False
            elif self.session is not None and info.message.session_id == self.session.session_id:
                self._withdrawn = True

    def _checkpoint_due(self, time: float) -> bool:
        """Whether the tick ending at `time` takes a recorder checkpoint (recording.parts, the same rule)."""
        if time + 1e-9 < self._next_checkpoint:
            return False
        self._next_checkpoint = time + self.session.checkpoint_interval_s
        return True

    def _open(self, info: v1.SessionInfo) -> None:
        """
        The session's operations from its rebuilt plan, its agents, the radar picture on the core's bus,
        whether it is recorded with its checkpoints (0-6c6b), and the clock's tick rate (0-6c6c).
        """
        if info.tick_rate_hz <= 0:
            raise ValueError(f"session {info.session_id} announces no tick rate ({info.tick_rate_hz} Hz)")
        if self.before_open is not None:
            self.before_open()
        self.session = info
        self._withdrawn = False
        self.core.clock.tick_rate = info.tick_rate_hz     # the markers carry no tick length (0-6c6c)
        self.record = bool(info.recorded)
        self._next_checkpoint = 0.0 if info.recorded else None
        self.checkpoint_due = None
        if self.recorder_for is not None and info.recorded:
            self.recorder = self.recorder_for(info)     # (closed as the session ends, also if it fails to open)
        self.core.open_session(self.rebuild(info))
        self.tick.open_agents(info)         # its agents, as the session says (0-6c6a)
        if self.picture is not None:
            self.picture.detach_bus()
        self.picture = session_picture(info)
        self.picture.attach_bus(self.tick.bus)
        operations = self.core.world.operations
        self.picture.set_flight_data(operations.ssr.by_code, operations.aircraft_id_for, operations.flight_store.get,
                                     operations.flight_ended, operations.adsb.flight_of, operations.callsign_for)
        # the bases' runways and winds for a console, before the session's first tick (0-4d; sent by the core
        # itself, 0-6c6d)
        operations.flight_data.publish_aerodromes(self.tick.bus)

    def withdraw(self) -> None:
        """
        The session's messages the core sent go from the bus (its strips, MOA states, runways and ended
        flights) and its operations stop reading (0-6c6d: the core's own end of a session, which the coordinator
        did before). What it holds stays, to be read after the end; `end_session` lets go of it too.
        """
        operations = self.core.world.operations
        if operations is None:
            return
        operations.flight_data.withdraw(self.shared_bus)
        operations.close_readers()

    def end_session(self) -> None:
        """
        The open session ends (0-6c6d): its messages withdrawn, and the core lets go of it (its engine, its
        tick, its world and radar picture), as the one-process coordinator reset it before. Before a new
        session's messages are admitted, or once its simulator withdrew its announcement.
        """
        self._withdrawn = False
        self._close_recorder()
        if self.session is None:
            return
        self.withdraw()
        self.core.reset()
        self.tick.reset()
        world = self.core.world
        world.clear()
        world.operations = None
        if self.picture is not None:
            self.picture.detach_bus()
            self.picture = None
        self.session = None
        self._next_checkpoint = None
        self.tick.bus.take_sent()       # (nothing counted is left of it: its last marker took its count)

    def close(self) -> None:
        self._close_recorder()
        if self.picture is not None:
            self.picture.detach_bus()
        self._time.close()
        self._session.close()
