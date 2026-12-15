"""
The AI WAO on the bus (phase 0-5a): it reads the core's messages like a
console (console.picture, console.statics), decides once per system
track batch and sends its decisions as ControlInput.

    agent = BusAgent(bus)              # the session's trainee position
    while running:
        agent.step()                   # after each of the core's ticks

The core takes the inputs at the start of its next tick (runtime.core_engine
receive_inputs): an agent outside the core acts one tick after it saw
the picture, as the console does. A new session (SessionInfo) starts a
new agent: its memory of the flights is the session's.
"""

from __future__ import annotations

import logging
from uuid import uuid4

from bus import v1
from console.picture import ConsolePicture
from console.statics import ConsoleStatics
from controller.rule_based_wao import RuleBasedWAO

from .control import control_inputs, send
from .observation import observe

AGENT = "RuleBasedWAO"
log = logging.getLogger(__name__)


class BusAgent:
    """A rule-based WAO that sees and acts through the bus only."""

    def __init__(self, bus, position: str | None = None, resolve_conflicts: bool = True, sending: bool = True):
        self.bus = bus
        self.position = position                  # None: the session's trainee position
        self.resolve_conflicts = resolve_conflicts
        self.sending = sending                    # False: decide only (a shadow of the core's own agent)
        self.picture = ConsolePicture(bus)
        self.statics = ConsoleStatics()
        self.agent: RuleBasedWAO | None = None
        self.decisions: list = []                 # the last step's (runtime.decision.Decision)
        self.commands: list = []                  # the last step's command objects
        self.inputs: list[v1.ControlInput] = []   # the last step's inputs
        self.sent = 0
        self.failed = 0                           # steps that raised (logged, the agent goes on)
        # input ids: the position, this agent's own token (a restarted agent sends no id again) and a count
        self._token = uuid4().hex[:6]
        self._session = (0, None)                 # (SessionInfo arrivals, airspace) the agent is for

    @property
    def acting_position(self) -> str | None:
        return self.position or self.picture.trainee_position

    def close(self) -> None:
        self.picture.close()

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
        self.picture.update()
        fresh = self.picture.take_batches()          # a new system track batch: the core's next tick
        agent = self._agent()
        if agent is None or not fresh:
            return []
        tick = self.picture.tick
        try:
            seen = observe(self.picture, agent.position)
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
            send(self.bus, self.inputs)
        return self.inputs

    def _input_id(self) -> str:
        self.sent += 1
        return f"{(self.acting_position or '')[:12]}:AI.{self._token}:{self.sent}"[:32]
