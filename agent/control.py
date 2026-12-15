"""
What the agent sends: each decision and the commands that came from it as
one ControlInput naming its flights by callsign (phase 0-5a).

The rule-based agent writes the engine's command objects with the flight
ids of its observation (agent.observation.flight_id); `contract_command`
turns one into a `v1.Command` with the flight's callsign, built with the
console's command builders (console.control), and `decision_message`
turns its decision record into a `v1.Decision`. The core resolves the
callsigns, checks authority and answers with a ControlResult, as for the
console's inputs.
"""

from __future__ import annotations

import json
import logging
from uuid import UUID

from bus import topics, v1
from console import control

log = logging.getLogger(__name__)

CANDIDATE_OPTION_MAX = 48        # interfaces/atc.idl Candidate.option
CANDIDATE_NOTE_MAX = 128         # Candidate.note
REASON_MAX = 64                  # ReassignMoaParams.reason
# the command objects the contract carries (runtime.control_boundary.CommandCodec's 14 kinds)
CONTRACT = frozenset({
    "HeadingCommand", "AltitudeCommand", "SpeedCommand", "ResumeCruiseCommand", "VerticalSpeedCommand",
    "DirectToCommand", "HoldCommand", "ResumeNavigationCommand", "AcceptHandoffCommand", "OfferHandoffCommand",
    "ReassignMOACommand", "CommitCommand", "CancelCommitCommand", "SetIdentityCommand",
})


def contract_command(command, callsign_of) -> v1.Command:
    """
    One command object as a contract command; `callsign_of(flight id)`
    names its flight. ValueError: no such command in the contract
    (CONTRACT); KeyError: a flight `callsign_of` does not know.
    """

    name = type(command).__name__
    if name not in CONTRACT:
        raise ValueError(f"{name} is not in the contract")
    callsign = callsign_of(command.aircraft_id)
    if name == "HeadingCommand":
        return control.heading(callsign, command.heading, command.turn_direction)
    if name == "AltitudeCommand":
        return control.altitude(callsign, command.altitude)
    if name == "SpeedCommand":
        return control.speed(callsign, command.ground_speed, command.mach)
    if name == "ResumeCruiseCommand":
        return control.resume_cruise(callsign)
    if name == "VerticalSpeedCommand":
        return control.vertical_speed(callsign, command.vertical_speed)
    if name == "DirectToCommand":
        return control.direct_to(callsign, command.fix)
    if name == "HoldCommand":
        return control.hold(callsign, command.fix, command.inbound_course, command.leg_seconds,
                            command.right_turns, command.speed)
    if name == "ResumeNavigationCommand":
        return control.resume_navigation(callsign)
    if name == "AcceptHandoffCommand":
        return control.accept_handoff(callsign)
    if name == "OfferHandoffCommand":
        return control.offer_handoff(callsign, command.to_position)
    if name == "ReassignMOACommand":
        return control.reassign_moa(callsign, command.moa_id, (command.reason or "")[:REASON_MAX],
                                    command.expected_wait_s)
    if name == "CommitCommand":
        target = command.target_id
        return control.commit(callsign, callsign_of(target if isinstance(target, UUID) else UUID(str(target))))
    if name == "CancelCommitCommand":
        return control.cancel_commit(callsign)
    if name == "SetIdentityCommand":
        return control.set_identity(callsign, command.code)
    raise ValueError(f"{name} is not in the contract")


def decision_message(decision) -> v1.Decision:
    """A decision record (runtime.decision.Decision) as the contract's Decision (runtime.control_boundary.decision_of reads it back)."""

    return v1.Decision(
        decision_id=decision.decision_id,
        decision_maker=decision.decision_maker,
        callsign=decision.target or "",
        objective=v1.Objective[f"OBJ_{decision.objective}"],
        rationale=(decision.rationale or "")[:control.RATIONALE_MAX],
        observation_id=decision.observation_id or "",
        candidates=[
            v1.Candidate(option=c.option[:CANDIDATE_OPTION_MAX], feasible=bool(c.feasible),
                         score=None if c.score is None else float(c.score), note=(c.note or "")[:CANDIDATE_NOTE_MAX])
            for c in decision.candidates
        ],
        selected=[s[:control.SELECTED_MAX] for s in decision.selected],
        confidence=None if decision.confidence is None else float(decision.confidence),
        situation_json=json.dumps(decision.situation, default=str),
    )


def control_inputs(decisions, commands, callsign_of, position: str, agent: str, stamp: v1.Stamp,
                   input_id) -> list[v1.ControlInput]:
    """
    One ControlInput per decision with its commands, in the order the
    agent decided; `input_id()` gives each input's id. A command the
    contract does not carry, or of a flight the agent cannot name, is left
    out (logged), and so is a decision left with none.
    """

    by_decision: dict[str | None, list[v1.Command]] = {}
    for command in commands:
        try:
            message = contract_command(command, callsign_of)
        except (KeyError, ValueError) as exc:
            log.warning("agent command left out: %s (%s)", type(command).__name__, exc)
            continue
        by_decision.setdefault(getattr(command, "decision_id", None), []).append(message)
    inputs = []
    for decision in decisions:
        sent = by_decision.pop(decision.decision_id, [])
        if not sent:
            continue
        inputs.append(v1.ControlInput(
            stamp=stamp, input_id=input_id(), issuer=position, origin=v1.Origin.ORIGIN_AI,
            decision=[decision_message(decision)], commands=sent, agent=agent,
            decision_ref=decision.decision_id,
        ))
    for decision_id, sent in by_decision.items():        # commands outside a decision
        inputs.append(v1.ControlInput(
            stamp=stamp, input_id=input_id(), issuer=position, origin=v1.Origin.ORIGIN_AI,
            decision=[], commands=sent, agent=agent, decision_ref=decision_id,
        ))
    return inputs


def send(bus, inputs: list[v1.ControlInput]) -> list[v1.ControlInput]:
    """Publish the inputs; one the bus cannot carry (e.g. a string over its bound) is logged and the rest go. Returns those that went."""
    sent = []
    for message in inputs:
        try:
            bus.publish(topics.CONTROL_INPUT, message)
        except Exception:
            log.warning("agent input %s not sent", message.input_id, exc_info=True)
            continue
        sent.append(message)
    return sent
