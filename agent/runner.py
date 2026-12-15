"""
The AI WAO on the bus (phase 0-5a/0-5b): it reads the core's messages like
a console (console.picture, console.statics), decides once per core tick
and sends its decisions as ControlInput.

    agent = BusAgent(bus)              # the session's trainee position
    while running:
        agent.step()                   # as often as the core may tick

The core takes the inputs at the start of its next tick (runtime.core_engine
receive_inputs): an agent outside the core acts one tick after it saw
the picture, as the console does. A new session (SessionInfo) starts a
new agent: its memory of the flights is the session's.

In another process (python -m agent, 0-5b) the messages of a tick may come
in pieces and late, so the agent decides once the core has ended a tick
(TimeSync PHASE_TICK_DONE, after the strips, MOA board and alerts) and a
track batch came since it last decided. A flight it sent commands for gets
no more until the core has answered them and ended that tick (no command
twice on an old picture). While the simulator's own AI WAO is on
(SimStatus.ai_enabled) the agent holds back: one AI at a position.
"""

from __future__ import annotations

import logging
from uuid import uuid4

from bus import Disposed, topics, v1
from console.picture import ConsolePicture, sent_ns
from console.statics import ConsoleStatics
from controller.rule_based_wao import RuleBasedWAO

from .control import control_inputs, send
from .observation import observe

AGENT = "RuleBasedWAO"
PENDING_TICKS = 30              # an input the core has not answered after this many ticks is given up
LAG_TICKS = 2                   # the core this many ticks past the last tick it ended: decide anyway
log = logging.getLogger(__name__)


class BusAgent:
    """A rule-based WAO that sees and acts through the bus only."""

    def __init__(self, bus, position: str | None = None, resolve_conflicts: bool = True, sending: bool = True,
                 whole_ticks: bool = True):
        self.bus = bus
        self.position = position                  # None: the session's trainee position
        self.resolve_conflicts = resolve_conflicts
        self.sending = sending                    # False: decide only (a shadow of the core's own agent)
        # True: decide on a tick once the core ended it (strips, board, alerts and answers in);
        # False: on every new track batch (a shadow called from inside the core's tick)
        self.whole_ticks = whole_ticks
        self.picture = ConsolePicture(bus)
        self.statics = ConsoleStatics()
        self.agent: RuleBasedWAO | None = None
        self.decisions: list = []                 # the last step's (runtime.decision.Decision)
        self.commands: list = []                  # the last step's command objects
        self.inputs: list[v1.ControlInput] = []   # the last step's inputs
        self.sent = 0                             # inputs published
        self.failed = 0                           # steps that raised (logged, the agent goes on)
        # input ids: the position, this agent's own token (a restarted agent sends no id again) and a count
        self._token = uuid4().hex[:6]
        self._count = 0
        self._session = (0, None)                 # (SessionInfo arrivals, airspace) the agent is for
        self._time = bus.reader(topics.TIME)
        self._results = bus.reader(topics.CONTROL_RESULT)
        self._status = bus.reader(topics.SIM_STATUS)
        self._sessions = 0
        self.done_tick = -1                       # the last tick the core ended (PHASE_TICK_DONE)
        self.acted_tick = -1                      # the core's tick the agent last decided on
        self._fresh = False                       # a track batch came since the agent last decided
        self.simulator_ai = False                 # the simulator's own AI WAO is on: hold back
        # own inputs the core has not yet answered and ended the tick of: input id -> [callsigns, sent at tick, answered at tick]
        self.pending: dict[str, list] = {}
        self.held = 0                             # inputs not sent: their flight had one pending

    @property
    def acting_position(self) -> str | None:
        return self.position or self.picture.trainee_position

    def close(self) -> None:
        self.picture.close()
        for reader in (self._time, self._results, self._status):
            reader.close()

    def _read(self) -> None:
        self.picture.update()
        if self.picture.sessions != self._sessions:     # a new session counts its ticks again
            self._sessions = self.picture.sessions
            self.done_tick, self.acted_tick, self.pending = -1, -1, {}
        self._fresh |= bool(self.picture.take_batches())
        since = self.picture.session_ns
        for sync in self._time.take():
            if isinstance(sync, Disposed) or sync.phase != v1.TickPhase.PHASE_TICK_DONE:
                continue
            if since is None or (sent_ns(sync) or since) >= since:     # not the old session's (DDS)
                self.done_tick = max(self.done_tick, sync.stamp.tick)
        for result in self._results.take():
            entry = None if isinstance(result, Disposed) else self.pending.get(result.input_id)
            if entry is not None:
                entry[2] = result.stamp.tick
        for status in self._status.take():
            self.simulator_ai = not isinstance(status, Disposed) and bool(status.ai_enabled)
        now = max(self.done_tick, self.picture.tick)
        for input_id, (_flights, sent, answered) in list(self.pending.items()):
            if (answered is not None and answered <= self.done_tick) or now - sent > PENDING_TICKS:
                del self.pending[input_id]

    def _due(self) -> bool:
        """
        A new tick to decide on: a track batch came since the last decision and the core has ended
        the tick of the newest data (not one whose tracks came without its strips and answers).
        An agent that falls behind (the core ticks on while it reads) decides on what it has.
        """
        if not self._fresh:
            return False
        if not self.whole_ticks:
            return True
        tick = self.picture.tick
        return self.done_tick > self.acted_tick and (self.done_tick >= tick or tick - self.done_tick > LAG_TICKS)

    def _agent(self) -> RuleBasedWAO | None:
        self.statics.update(self.picture.session)
        airspace = self.statics.airspace
        position = self.acting_position
        if airspace is None or not position:
            return None
        session = (self.picture.sessions, airspace)
        if self.agent is None or self._session != session or self.agent.position != position:
            self.agent = RuleBasedWAO(airspace, position, resolve_conflicts=self.resolve_conflicts)
            self._session = session
        return self.agent

    def step(self) -> list[v1.ControlInput]:
        """Read what arrived; on a new picture tick, decide and send. Returns the inputs sent."""

        self.decisions, self.commands, self.inputs = [], [], []
        self._read()
        agent = self._agent()
        if agent is None or not self._due():
            return []
        self._fresh = False
        self.acted_tick = self.done_tick
        if self.simulator_ai:
            return []
        tick = self.picture.tick
        try:
            seen = observe(self.picture, agent.position)
            # what the agent keeps of flights with a command unanswered: a decision on them that is
            # not sent must not be remembered as made (e.g. a conflict it thinks resolved)
            saved = agent.remember(self._busy()) if self.sending else {}
            self.commands = agent.decide(seen.observation)
            self.decisions = agent.drain_decisions()
            self.inputs = control_inputs(
                self.decisions, self.commands, seen.callsign_of, agent.position, AGENT,
                v1.Stamp(tick=tick, time_s=self.picture.time_s), self._input_id,
            )
        except Exception:
            self.failed += 1
            log.exception("agent step at tick %s failed", tick)
            self.decisions, self.commands, self.inputs = [], [], []
            return []
        if self.sending:
            ready, held = self._unpending(self.inputs)
            agent.restore({callsign: kept for callsign, kept in saved.items() if callsign in held})
            self.inputs = send(self.bus, ready)
            self._sent(self.inputs, tick)
            sent = {message.decision_ref for message in self.inputs}
            self.decisions = [decision for decision in self.decisions if decision.decision_id in sent]
        return self.inputs

    def _sent(self, inputs: list[v1.ControlInput], tick: int) -> None:
        """Note published inputs as pending until the core answers them and ends that tick."""
        for message in inputs:
            self.pending[message.input_id] = [{command.callsign for command in message.commands}, tick, None]
        self.sent += len(inputs)

    def _busy(self) -> set[str]:
        """The flights with an input the core has not yet answered and ended the tick of."""
        return {callsign for flights, _sent, _answered in self.pending.values() for callsign in flights}

    def _unpending(self, inputs: list[v1.ControlInput]) -> tuple[list[v1.ControlInput], set[str]]:
        """The inputs whose flights have none pending, and the flights of those held back."""
        busy = self._busy()
        ready, held = [], set()
        for message in inputs:
            flights = {command.callsign for command in message.commands}
            if flights & busy:
                self.held += 1
                held |= flights
                log.info("held %s for %s (pending): %s", message.decision[0].objective if message.decision else "-",
                         sorted(flights), [str(command.body)[:80] for command in message.commands])
                continue
            ready.append(message)
        return ready, held

    def _input_id(self) -> str:
        self._count += 1
        return f"{(self.acting_position or '')[:12]}:AI.{self._token}:{self._count}"[:32]
