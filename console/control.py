"""
What the console sends: its commands and the trainee's decision as one
ControlInput (phase 0-4c, docs/architecture/21_phase0_engine_split.md
section 14.5).

A command names its flight by callsign; the core resolves it, checks
authority and validity, and answers with a ControlResult. One input is
one decision (ontology 06: objective, rationale, the situation it was
made in) and the commands that came from it. The decision is built from
the console picture only: the strip (assigned MOA, sortie) and the STCA
alerts. The core fills in the observation the decision was made on.

Command builders take plain values and static data (a fix is anything
with `identifier` and `location`, e.g. an airspace waypoint).
"""

from __future__ import annotations

import json

from bus import topics, v1

K = v1.CommandKind
TURN = {None: v1.TurnDirection.TURN_SHORTEST, "L": v1.TurnDirection.TURN_LEFT, "R": v1.TurnDirection.TURN_RIGHT}
NO_PARAMS = v1.NoParams(reserved=0)
RATIONALE_MAX = 256
SELECTED_MAX = 128

# the trainee's objective (and what the action is called) by the first command
OBJECTIVES = {
    K.CMD_HEADING: ("VECTOR", "clearance"),
    K.CMD_ALTITUDE: ("VECTOR", "clearance"),
    K.CMD_SPEED: ("VECTOR", "clearance"),
    K.CMD_RESUME_CRUISE: ("VECTOR", "clearance"),
    K.CMD_VERTICAL_SPEED: ("VECTOR", "clearance"),
    K.CMD_ACCEPT_HANDOFF: ("ACCEPT_HANDOFF", "accept hand-off"),
    K.CMD_OFFER_HANDOFF: ("HANDOFF", "hand off"),
    K.CMD_REASSIGN_MOA: ("MOA_REASSIGNMENT", "reassign MOA"),
    K.CMD_DIRECT_TO: ("TRANSIT", "direct"),
    K.CMD_HOLD: ("HOLD_FOR_MOA", "hold"),
    K.CMD_RESUME_NAV: ("TRANSIT", "resume own navigation"),
    K.CMD_SET_IDENTITY: ("IDENTIFICATION", "identify"),
    K.CMD_COMMIT: ("COMMIT", "commit"),
    K.CMD_CANCEL_COMMIT: ("COMMIT", "cancel commit"),
}

# command names in the decision's summaries (the legacy command classes')
NAMES = {
    K.CMD_HEADING: "Heading", K.CMD_ALTITUDE: "Altitude", K.CMD_SPEED: "Speed",
    K.CMD_RESUME_CRUISE: "ResumeCruise", K.CMD_VERTICAL_SPEED: "VerticalSpeed", K.CMD_DIRECT_TO: "DirectTo",
    K.CMD_HOLD: "Hold", K.CMD_RESUME_NAV: "ResumeNavigation", K.CMD_ACCEPT_HANDOFF: "AcceptHandoff",
    K.CMD_OFFER_HANDOFF: "OfferHandoff", K.CMD_REASSIGN_MOA: "ReassignMOA", K.CMD_COMMIT: "Commit",
    K.CMD_CANCEL_COMMIT: "CancelCommit", K.CMD_SET_IDENTITY: "SetIdentity",
}


# -- commands -------------------------------------------------------------

def fix_ref(fix) -> v1.FixRef:
    loc = fix.location
    return v1.FixRef(identifier=fix.identifier, lat_deg=loc.latitude, lon_deg=loc.longitude, alt_ft=loc.altitude)


def _command(callsign: str, kind, value=NO_PARAMS) -> v1.Command:
    return v1.Command(callsign=callsign, body=v1.CommandBody(discriminator=kind, value=value))


def heading(callsign: str, heading_deg: float, turn: str | None = None) -> v1.Command:
    return _command(callsign, K.CMD_HEADING, v1.HeadingParams(heading_deg=float(heading_deg), turn_direction=TURN[turn]))


def altitude(callsign: str, altitude_ft: float) -> v1.Command:
    return _command(callsign, K.CMD_ALTITUDE, v1.AltitudeParams(altitude_ft=float(altitude_ft)))


def speed(callsign: str, ground_speed_kt: float | None = None, mach: float | None = None) -> v1.Command:
    return _command(callsign, K.CMD_SPEED, v1.SpeedParams(
        ground_speed_kt=None if ground_speed_kt is None else float(ground_speed_kt),
        mach=None if mach is None else float(mach)))


def vertical_speed(callsign: str, vertical_speed_fpm: float) -> v1.Command:
    return _command(callsign, K.CMD_VERTICAL_SPEED, v1.VerticalSpeedParams(vertical_speed_fpm=float(vertical_speed_fpm)))


def resume_cruise(callsign: str) -> v1.Command:
    return _command(callsign, K.CMD_RESUME_CRUISE)


def direct_to(callsign: str, fix) -> v1.Command:
    return _command(callsign, K.CMD_DIRECT_TO, v1.DirectToParams(fix=fix_ref(fix)))


def hold(callsign: str, fix, inbound_course_deg: float | None = None, leg_s: float = 60.0,
         right_turns: bool = True, speed_kt: float | None = None) -> v1.Command:
    return _command(callsign, K.CMD_HOLD, v1.HoldParams(
        fix=fix_ref(fix), inbound_course_deg=inbound_course_deg, leg_s=leg_s, right_turns=right_turns,
        speed_kt=speed_kt))


def resume_navigation(callsign: str) -> v1.Command:
    return _command(callsign, K.CMD_RESUME_NAV)


def accept_handoff(callsign: str) -> v1.Command:
    return _command(callsign, K.CMD_ACCEPT_HANDOFF)


def offer_handoff(callsign: str, to_position: str) -> v1.Command:
    return _command(callsign, K.CMD_OFFER_HANDOFF, v1.OfferHandoffParams(to_position=to_position))


def reassign_moa(callsign: str, moa_id: str, reason: str = "", expected_wait_s: float | None = None) -> v1.Command:
    return _command(callsign, K.CMD_REASSIGN_MOA, v1.ReassignMoaParams(
        moa_id=moa_id, reason=reason, expected_wait_s=expected_wait_s))


def commit(callsign: str, target: str) -> v1.Command:
    return _command(callsign, K.CMD_COMMIT, v1.CommitParams(target=target))


def cancel_commit(callsign: str) -> v1.Command:
    return _command(callsign, K.CMD_CANCEL_COMMIT)


def set_identity(callsign: str, code: str) -> v1.Command:
    return _command(callsign, K.CMD_SET_IDENTITY, v1.SetIdentityParams(code=code))


def parameters(command: v1.Command) -> dict:
    """The command's parameters under the legacy command classes' names, in their order."""
    kind, p = command.body.discriminator, command.body.value
    if kind == K.CMD_HEADING:
        turn = {v1.TurnDirection.TURN_LEFT: "L", v1.TurnDirection.TURN_RIGHT: "R"}.get(p.turn_direction)
        return {"heading": p.heading_deg, "turn_direction": turn}
    if kind == K.CMD_ALTITUDE:
        return {"altitude": p.altitude_ft}
    if kind == K.CMD_SPEED:
        return {"ground_speed": p.ground_speed_kt, "mach": p.mach}
    if kind == K.CMD_VERTICAL_SPEED:
        return {"vertical_speed": p.vertical_speed_fpm}
    if kind == K.CMD_DIRECT_TO:
        return {"fix": p.fix.identifier}
    if kind == K.CMD_HOLD:
        return {"fix": p.fix.identifier, "inbound_course": p.inbound_course_deg, "leg_seconds": p.leg_s,
                "right_turns": p.right_turns, "speed": p.speed_kt}
    if kind == K.CMD_OFFER_HANDOFF:
        return {"to_position": p.to_position}
    if kind == K.CMD_REASSIGN_MOA:
        return {"moa_id": p.moa_id, "reason": p.reason, "expected_wait_s": p.expected_wait_s}
    if kind == K.CMD_COMMIT:
        return {"target_id": p.target}
    if kind == K.CMD_SET_IDENTITY:
        return {"code": p.code}
    return {}


def summary(command: v1.Command) -> str:
    """Short text of a command for the decision record (as runtime.decision.summarize writes it)."""
    parts = [f"{key}={value}" for key, value in parameters(command).items()
             if value is not None and key != "reason"]
    return f"{NAMES[command.body.discriminator]}({', '.join(parts)})"


# -- the decision ---------------------------------------------------------

def human_decision(picture, position: str | None, commands: list[v1.Command], decision_id: str,
                   objective: str | None = None, rationale: str | None = None) -> v1.Decision:
    """
    The trainee's decision (ontology 06) for commands sent from the
    console: objective (chosen or inferred from the first command),
    rationale (the R/T text or the action), the situation in the picture.
    """

    first = commands[0]
    callsign = first.callsign
    kind = first.body.discriminator
    default_objective, action = OBJECTIVES.get(kind, ("VECTOR", "clearance"))
    strip = picture.strip_of(callsign)
    if kind == K.CMD_SET_IDENTITY and first.body.value.code in ("I", "A") \
            and strip is not None and strip.category == v1.Category.CAT_MILITARY:
        default_objective, action = "CDCM", "CDCM"
    if kind == K.CMD_COMMIT:
        action = f"commit against {first.body.value.target}"
    stca_with = sorted(
        second if first_ == callsign else first_
        for first_, second in picture.alert_pairs() if callsign in (first_, second)
    )
    if objective is None:
        objective = "SEPARATION" if stca_with and default_objective == "VECTOR" else default_objective
    selected = [summary(c) for c in commands]
    text = rationale or f"{action}: {', '.join(selected)}"
    military = strip is not None and strip.category == v1.Category.CAT_MILITARY
    return v1.Decision(
        decision_id=decision_id,
        decision_maker=f"HUMAN@{position or 'CONSOLE'}",
        callsign=callsign,
        objective=v1.Objective[f"OBJ_{objective}"],
        rationale=text[:RATIONALE_MAX],
        observation_id="",                        # the core's observation of the tick it gets it
        candidates=[],
        selected=[s[:SELECTED_MAX] for s in selected],
        confidence=None,
        situation_json=json.dumps({
            "stca_with": stca_with,
            "assigned_moa": (strip.assigned_moa or None) if military else None,
        }),
    )


class ConsoleControl:
    """The console's way to the core: one ControlInput per transmission or action."""

    def __init__(self, bus, picture, position: str | None):
        self.bus = bus
        self.picture = picture
        self.position = position
        self._count = 0
        self._decisions = (-1, 0)          # (tick, n): decision ids of one tick

    def _decision_id(self) -> str:
        tick = self.picture.tick + 1       # the core's next tick takes the input
        last, n = self._decisions
        n = n + 1 if last == tick else 1
        self._decisions = (tick, n)
        return f"{self.position or 'CONSOLE'}-HUMAN-{tick}-{n}"

    def send(self, commands: list[v1.Command], objective: str | None = None,
             rationale: str | None = None, issuer: str | None = None) -> str | None:
        """
        Send the commands with the trainee's decision; returns the input
        id (None: nothing to send). `issuer` overrides the position (an
        identity or commit from a console without one acts as MCRC).
        """
        if not commands:
            return None
        self._count += 1
        input_id = f"{self.position or 'CONSOLE'}:{self._count}"
        decision = human_decision(self.picture, self.position, commands, self._decision_id(), objective, rationale)
        self.bus.publish(topics.CONTROL_INPUT, v1.ControlInput(
            stamp=v1.Stamp(tick=self.picture.tick, time_s=self.picture.time_s),
            input_id=input_id,
            issuer=issuer or self.position or "",
            origin=v1.Origin.ORIGIN_HUMAN,
            decision=[decision],
            commands=list(commands),
            agent="HUMAN",
            decision_ref=decision.decision_id,
        ))
        return input_id
