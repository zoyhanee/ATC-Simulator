"""
Control boundary (phase 0-2 slice B, docs/architecture/21_phase0_engine_split.md).

Every command crosses the message contract on its way to the core and,
once cleared, on its way to the simulator:

    console / agent command
      -> ControlInput (bus)                     encode: callsign, issuer, agent, decision, parameters
      -> core: decode, validate, authorize      (on the core's own flight data, phase 0-3c / 0-6b1)
      -> core: record (COMMAND_EXECUTED)
      -> flight clearance: ClearanceIssued (bus, with that event, phase 0-6c3c1) -> sim.pilot.PseudoPilot flies it
         (the simulator, after the core's state reaches it: sim.engine, phase 0-6c2)
         MCRC command (hand-off, MOA, identity, commit): applied to the operational state
      -> ControlResult (bus)

The core works on the command decoded from its message, so the message
must carry everything that decides the outcome and the log. For the
legacy API the engine still reports results against the submitted
command object (SimulationEngine.last_command_results).

Aircraft are named by callsign. An aircraft without one (legacy demo
scenarios, tests) is named by the first 8 hex digits of its id - as the
session log already names it (truth bridge T9). A command the contract
cannot carry (a class outside it, a value beyond its limits) is rejected
without a message (phase 0-6b1; it used to bypass the contract, T10).

Two kinds of input reach the core (phase 0-4c, docs/architecture/21
section 14.5):

* the console's ControlInput, published on the bus by the console
  itself (console.control): its commands by callsign and the trainee's
  decision. The core takes them at the start of the tick (`intake`),
  records the decision and handles the commands before the queued ones;
  one ControlResult answers the whole input.
* commands queued in-process (agents, replays, tests): encoded here,
  sent and handled as decoded, one input per command (`receive`).
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from uuid import NAMESPACE_URL, UUID, uuid5

from bus import topics, v1
from commands.altitude_command import AltitudeCommand
from commands.command_result import CommandResult
from commands.heading_command import HeadingCommand
from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand, CancelCommitCommand, CommitCommand, OfferHandoffCommand, ReassignMOACommand,
)
from commands.navigation_commands import DirectToCommand, HoldCommand, ResumeNavigationCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from commands.vertical_speed_command import VerticalSpeedCommand
from knowledge.waypoint import Waypoint
from runtime.decision import Candidate, Decision
from sim.pilot import FLIGHT_KINDS, TURN_DIRECTIONS, waypoint

K = v1.CommandKind
TURN_KINDS = {value: key for key, value in TURN_DIRECTIONS.items()}
REASON_MAX = 128


class AircraftLabels:
    """Aircraft id <-> callsign (T9: the id's first 8 hex digits when it has none)."""

    def __init__(self, world):
        self.world = world

    def label(self, aircraft_id) -> str:
        operations = self.world.operations
        if operations is not None:
            return operations.callsign_for(aircraft_id)
        entity = self.world.get_entity(aircraft_id) if isinstance(aircraft_id, UUID) else None
        callsign = getattr(entity, "callsign", "") or ""
        return callsign or str(aircraft_id)[:8]

    def find(self, label: str):
        """The flying aircraft of that label (the inverse of label(); the first one on a duplicate)."""
        for aircraft in self.world.aircraft():
            if self.label(aircraft.id) == label:
                return aircraft
        return None

    def resolve(self, label: str) -> UUID:
        """
        The flight a callsign names, as the core knows it (phase 0-6b1:
        the core's flights, not the simulated aircraft). Without an
        operational core (engine unit tests) the simulated aircraft of
        that label (T9).
        """
        operations = self.world.operations
        if operations is not None:
            return operations.flight_id_of(label)
        aircraft = self.find(label)
        if aircraft is not None:
            return aircraft.id
        return uuid5(NAMESPACE_URL, f"atc-sim/unknown/{label}")


def _fix_ref(fix: Waypoint) -> v1.FixRef:
    loc = fix.location
    return v1.FixRef(identifier=fix.identifier, lat_deg=loc.latitude, lon_deg=loc.longitude, alt_ft=loc.altitude)


class OutsideContract(Exception):
    """A command class the message contract has no kind for."""


class CommandCodec:
    """Legacy command objects <-> v1.Command (lossless for the 14 command types)."""

    def __init__(self, labels: AircraftLabels):
        self.labels = labels

    # -- encode ----------------------------------------------------------

    def body(self, command) -> v1.CommandBody:
        name = type(command).__name__
        if name == "HeadingCommand":
            if command.turn_direction not in TURN_KINDS:
                raise ValueError("Turn direction must be 'L', 'R' or None.")     # as the command's own check
            return v1.CommandBody(heading=v1.HeadingParams(
                heading_deg=command.heading, turn_direction=TURN_KINDS[command.turn_direction]))
        if name == "AltitudeCommand":
            return v1.CommandBody(altitude=v1.AltitudeParams(altitude_ft=command.altitude))
        if name == "SpeedCommand":
            return v1.CommandBody(speed=v1.SpeedParams(ground_speed_kt=command.ground_speed, mach=command.mach))
        if name == "VerticalSpeedCommand":
            return v1.CommandBody(vertical_speed=v1.VerticalSpeedParams(vertical_speed_fpm=command.vertical_speed))
        if name == "DirectToCommand":
            return v1.CommandBody(direct_to=v1.DirectToParams(fix=_fix_ref(command.fix)))
        if name == "HoldCommand":
            return v1.CommandBody(hold=v1.HoldParams(
                fix=_fix_ref(command.fix), inbound_course_deg=command.inbound_course, leg_s=command.leg_seconds,
                right_turns=command.right_turns, speed_kt=command.speed))
        if name == "OfferHandoffCommand":
            return v1.CommandBody(offer_handoff=v1.OfferHandoffParams(to_position=command.to_position))
        if name == "ReassignMOACommand":
            return v1.CommandBody(reassign_moa=v1.ReassignMoaParams(
                moa_id=command.moa_id, reason=command.reason, expected_wait_s=command.expected_wait_s))
        if name == "CommitCommand":
            target = command.target_id if isinstance(command.target_id, UUID) else UUID(str(command.target_id))
            return v1.CommandBody(commit=v1.CommitParams(target=self.labels.label(target)))
        if name == "SetIdentityCommand":
            return v1.CommandBody(set_identity=v1.SetIdentityParams(code=command.code))
        kind = {
            "ResumeCruiseCommand": K.CMD_RESUME_CRUISE, "ResumeNavigationCommand": K.CMD_RESUME_NAV,
            "AcceptHandoffCommand": K.CMD_ACCEPT_HANDOFF, "CancelCommitCommand": K.CMD_CANCEL_COMMIT,
        }.get(name)
        if kind is None:
            raise OutsideContract(name)
        return v1.CommandBody(discriminator=kind, value=v1.NoParams(reserved=0))

    def command(self, command) -> v1.Command:
        return v1.Command(callsign=self.labels.label(command.aircraft_id), body=self.body(command))

    def control_input(self, command, stamp: v1.Stamp, input_id: str) -> v1.ControlInput:
        agent = getattr(command, "origin", None)
        origin = (v1.Origin.ORIGIN_SYSTEM if agent is None
                  else v1.Origin.ORIGIN_HUMAN if agent == "HUMAN" else v1.Origin.ORIGIN_AI)
        return v1.ControlInput(
            stamp=stamp, input_id=input_id, issuer=command.issuer or "", origin=origin, decision=[],
            commands=[self.command(command)], agent=agent, decision_ref=getattr(command, "decision_id", None),
        )

    # -- decode ----------------------------------------------------------

    def decode(self, message: v1.ControlInput) -> list:
        issuer = message.issuer or None
        out = []
        for cmd in message.commands:
            command = self.legacy(cmd, issuer)
            if message.agent is not None:
                command.origin = message.agent
            if message.decision_ref is not None:
                command.decision_id = message.decision_ref
            out.append(command)
        return out

    def legacy(self, cmd: v1.Command, issuer: str | None):
        aircraft_id = self.labels.resolve(cmd.callsign)
        kind = cmd.body.discriminator
        p = cmd.body.value
        if kind == K.CMD_HEADING:
            return HeadingCommand(aircraft_id=aircraft_id, heading=p.heading_deg,
                                  turn_direction=TURN_DIRECTIONS[p.turn_direction], issuer=issuer)
        if kind == K.CMD_ALTITUDE:
            return AltitudeCommand(aircraft_id=aircraft_id, altitude=p.altitude_ft, issuer=issuer)
        if kind == K.CMD_SPEED:
            return SpeedCommand(aircraft_id=aircraft_id, ground_speed=p.ground_speed_kt, mach=p.mach, issuer=issuer)
        if kind == K.CMD_RESUME_CRUISE:
            return ResumeCruiseCommand(aircraft_id=aircraft_id, issuer=issuer)
        if kind == K.CMD_VERTICAL_SPEED:
            return VerticalSpeedCommand(aircraft_id=aircraft_id, vertical_speed=p.vertical_speed_fpm, issuer=issuer)
        if kind == K.CMD_DIRECT_TO:
            return DirectToCommand(aircraft_id=aircraft_id, fix=waypoint(p.fix), issuer=issuer)
        if kind == K.CMD_HOLD:
            return HoldCommand(aircraft_id=aircraft_id, fix=waypoint(p.fix), inbound_course=p.inbound_course_deg,
                               leg_seconds=p.leg_s, right_turns=p.right_turns, speed=p.speed_kt, issuer=issuer)
        if kind == K.CMD_RESUME_NAV:
            return ResumeNavigationCommand(aircraft_id=aircraft_id, issuer=issuer)
        if kind == K.CMD_ACCEPT_HANDOFF:
            return AcceptHandoffCommand(aircraft_id=aircraft_id, issuer=issuer)
        if kind == K.CMD_OFFER_HANDOFF:
            return OfferHandoffCommand(aircraft_id=aircraft_id, to_position=p.to_position, issuer=issuer)
        if kind == K.CMD_REASSIGN_MOA:
            return ReassignMOACommand(aircraft_id=aircraft_id, moa_id=p.moa_id, reason=p.reason,
                                      expected_wait_s=p.expected_wait_s, issuer=issuer)
        if kind == K.CMD_COMMIT:
            return CommitCommand(aircraft_id=aircraft_id, target_id=self.labels.resolve(p.target), issuer=issuer)
        if kind == K.CMD_CANCEL_COMMIT:
            return CancelCommitCommand(aircraft_id=aircraft_id, issuer=issuer)
        if kind == K.CMD_SET_IDENTITY:
            return SetIdentityCommand(aircraft_id=aircraft_id, code=p.code, issuer=issuer)
        raise ValueError(f"unknown command kind {kind}")


def decision_of(message: v1.Decision, tick: int, time: float) -> Decision:
    """The decision record (runtime.decision) of a decision message."""
    try:
        situation = json.loads(message.situation_json or "{}")
    except ValueError:
        situation = {}
    return Decision(
        decision_id=message.decision_id, decision_maker=message.decision_maker, target=message.callsign or None,
        objective=message.objective.name.removeprefix("OBJ_"), rationale=message.rationale,
        observation_id=message.observation_id or None,
        candidates=[Candidate(c.option, c.feasible, c.score, c.note) for c in message.candidates],
        selected=list(message.selected), confidence=message.confidence,
        situation=situation if isinstance(situation, dict) else {}, tick=tick, time=time,
    )


@dataclass(slots=True)
class ExternalInput:
    """A ControlInput from outside the core, as taken at the start of a tick."""

    message: v1.ControlInput
    decision: Decision | None
    commands: list                                       # decoded (legacy command objects)
    outcomes: list = field(default_factory=list)          # v1.CommandOutcome, one per handled command
    error: str | None = None                              # the input could not be decoded
    decision_event_id: str = ""                           # DECISION_MADE of its decision


class ControlBoundary:
    """
    The engine's command path through the bus (in one process until slice F):
    receive() -> process() -> settle() for every queued command.
    """

    def __init__(self, world, bus, processor, registry, clock):
        self.world = world
        self.bus = bus
        self.processor = processor
        self.registry = registry
        self.clock = clock
        self.labels = AircraftLabels(world)
        self.codec = CommandCodec(self.labels)
        self._inputs = bus.reader(topics.CONTROL_INPUT)          # core side
        # id(decoded command) -> (input id, message, the outside input it came in or None)
        self._messages: dict[int, tuple[str, v1.Command, ExternalInput | None]] = {}
        self._backlog: list[v1.ControlInput] = []               # outside inputs that came during a tick
        self._refused: dict[int, str] = {}                       # id(command) -> why it could not be received
        self._own_ids: set[str] = set()                          # own inputs sent, not back yet
        self._seq = (-1, 0)
        self.stats: Counter = Counter()

    def close(self) -> None:
        """Stop reading the bus (the engine ended on a bus that outlives it, phase 0-4d2)."""
        self._inputs.close()

    def reset(self) -> None:
        self._inputs.take()
        self._messages.clear()
        self._refused.clear()
        self._backlog.clear()
        self._own_ids.clear()
        self._seq = (-1, 0)

    def _stamp(self) -> v1.Stamp:
        return v1.Stamp(tick=self.clock.tick, time_s=self.clock.time)

    def _input_id(self) -> str:
        tick, n = self._seq
        n = n + 1 if tick == self.clock.tick else 1
        self._seq = (self.clock.tick, n)
        return f"{self.clock.tick}.i{n}"

    def intake(self, observation_id: str | None = None) -> list[ExternalInput]:
        """
        The control inputs from outside the core (the console), in the
        order they came: each one's decision (with the observation the
        core had when it came, if the input names none) and its decoded
        commands. An input that cannot be decoded is answered rejected
        and handles nothing.
        """

        taken, self._backlog = self._backlog + self._outside(self._inputs.take()), []
        out = []
        seen = set()
        for message in taken:
            external = ExternalInput(message=message, decision=None, commands=[])
            try:
                if message.input_id in seen:
                    raise ValueError(f"input id {message.input_id} used twice")
                if message.decision:
                    decision = decision_of(message.decision[0], self.clock.tick, self.clock.time)
                    if decision.observation_id is None:
                        decision.observation_id = observation_id
                    external.decision = decision
                external.commands = self.codec.decode(message)
                if external.decision is not None:
                    # the input's commands come from its decision
                    for command in external.commands:
                        command.decision_id = external.decision.decision_id
            except Exception as exc:  # noqa: BLE001 - a bad input never aborts the tick
                external.decision, external.commands, external.error = None, [], str(exc)
            seen.add(message.input_id)
            for decoded, cmd in zip(external.commands, message.commands):
                self._messages[id(decoded)] = (message.input_id, cmd, external)
            self.stats["external"] += 1
            if not external.commands:
                self._answer(external)
            out.append(external)
        return out

    def receive(self, command):
        """The command as the core receives it: encoded, sent, decoded."""
        try:
            message = self.codec.control_input(command, self._stamp(), self._input_id())
            self._own_ids.add(message.input_id)
            self.bus.publish(topics.CONTROL_INPUT, message)
            received = self._own(message.input_id)
            (decoded,) = self.codec.decode(received)
        except OutsideContract:
            self.stats["outside"] += 1                           # not a command of the contract
            self._refused[id(command)] = "outside the command contract"
            return command
        except Exception as exc:  # noqa: BLE001 - e.g. a string longer than the contract allows
            self._own(None)
            self.stats["unencodable"] += 1                       # never abort the tick
            reason = str(exc) if isinstance(exc, ValueError) else f"not encodable: {exc}"
            self._refused[id(command)] = reason[:REASON_MAX]
            return command
        self._messages[id(decoded)] = (received.input_id, received.commands[0], None)
        self.stats["messages"] += 1
        return decoded

    def _outside(self, messages) -> list[v1.ControlInput]:
        """The inputs from outside the core: not a disposal, not one of our own (a late one is dropped)."""
        out = []
        for message in messages:
            if not isinstance(message, v1.ControlInput):
                continue
            if message.input_id in self._own_ids:
                self._own_ids.discard(message.input_id)
                continue
            out.append(message)
        return out

    def _own(self, input_id: str | None) -> v1.ControlInput | None:
        """Our own input back from the bus; an outside input that came meanwhile waits for the next tick."""
        own = None
        rest = []
        for message in self._inputs.take():
            if own is None and input_id is not None and getattr(message, "input_id", None) == input_id:
                own = message
                self._own_ids.discard(input_id)
            else:
                rest.append(message)
        self._backlog.extend(self._outside(rest))
        if input_id is not None and own is None:
            raise LookupError(f"control input {input_id} did not come back")
        return own

    def process(self, command) -> CommandResult:
        """Validate and authorize (core); a flight clearance goes out once recorded (issue_clearance)."""
        refused = self._refused.pop(id(command), None)
        if refused is not None:
            # a command the core cannot receive is rejected, never applied around the contract (phase 0-6b1, T10)
            return CommandResult(success=False, command=command, error=refused)
        entry = self._messages.get(id(command))
        try:
            if entry is None:
                raise LookupError("command did not come through the contract")
            message = entry[1]
            self.processor.check(command)
            if message.body.discriminator in FLIGHT_KINDS:
                # core flight data follows the clearance it issues (phase 0-3b)
                issued = getattr(self.world.operations, "issued_clearance", None)
                if callable(issued):
                    issued(command.aircraft_id, message)
                # the pseudo-pilot gets it once the core recorded it (issue_clearance)
            else:
                command.execute(self.world)
            return CommandResult(success=True, command=command)
        except Exception as exc:  # noqa: BLE001 - recorded like the legacy engine
            return CommandResult(success=False, command=command, error=str(exc))

    def issue_clearance(self, command, command_id: str, executed_event: str) -> None:
        """
        A flight clearance the core recorded (COMMAND_EXECUTED `executed_event`)
        goes to the simulator's pseudo-pilot (ClearanceIssued, phase 0-6c3c1:
        the event id is the cause of the motion it brings).
        """
        entry = self._messages.get(id(command))
        if entry is None or entry[1].body.discriminator not in FLIGHT_KINDS:
            return
        self.bus.publish(topics.CLEARANCE, v1.ClearanceIssued(
            stamp=self._stamp(), command_id=command_id, command=entry[1], executed_event=executed_event))

    def settle(self, submitted, handled, result: CommandResult) -> None:
        """After the core recorded the command: reply (ControlResult), mirror ids onto the submitted object."""
        if handled is not submitted:
            for name in ("command_id", "status"):
                if hasattr(handled, name):
                    setattr(submitted, name, getattr(handled, name))
        entry = self._messages.pop(id(handled), None)
        if entry is None:
            return
        input_id, message, external = entry
        outcome = v1.CommandOutcome(
            command_id=getattr(handled, "command_id", "") or "", kind=message.body.discriminator,
            callsign=message.callsign,
            status=v1.CommandStatus.CS_ACKNOWLEDGED if result.success else v1.CommandStatus.CS_REJECTED,
            reason=(result.error or "")[:REASON_MAX],
        )
        if external is None:
            self._publish_result(input_id, getattr(handled, "issuer", None) or "", "", [outcome])
            return
        external.outcomes.append(outcome)
        if len(external.outcomes) == len(external.commands):
            self._answer(external)

    def _answer(self, external: ExternalInput) -> None:
        """One ControlResult for a whole outside input (every command rejected if it could not be read)."""
        outcomes = external.outcomes
        if external.error is not None:
            outcomes = [
                v1.CommandOutcome(command_id="", kind=cmd.body.discriminator, callsign=cmd.callsign,
                                  status=v1.CommandStatus.CS_REJECTED, reason=external.error[:REASON_MAX])
                for cmd in external.message.commands
            ]
        self._publish_result(external.message.input_id, external.message.issuer, external.decision_event_id,
                             outcomes)

    def _publish_result(self, input_id: str, issuer: str, decision_event_id: str, outcomes: list) -> None:
        self.bus.publish(topics.CONTROL_RESULT, v1.ControlResult(
            stamp=self._stamp(), input_id=input_id, issuer=issuer, decision_event_id=decision_event_id,
            outcomes=outcomes,
        ))
