"""
Event catalogue: the ontology name (04: PascalCase, past tense) and
category of every recorded event kind.

The log keeps the established UPPER_SNAKE kinds (stable dataset
format); this table maps them to the ontology and is written to the
session log header ("event_catalog").

Categories (ontology 04 §5): Lifecycle, Command, Decision,
StateChange, Operational, Safety, Environment, Observation.
"""

from __future__ import annotations

from runtime.sim_event import EventKind

#: kind -> (ontology name, category, meaning)
EVENT_CATALOG: dict[str, tuple[str, str, str]] = {
    EventKind.AIRCRAFT_SPAWNED: ("AircraftSpawned", "Lifecycle", "aircraft appeared (TCA exit, live track, occupant)"),
    EventKind.AIRCRAFT_REMOVED: ("AircraftRemoved", "Lifecycle", "aircraft left the simulation (landed, left sector, track lost)"),
    EventKind.MISSION_STARTED: ("MissionStarted", "Lifecycle", "sortie entered its MOA / test area"),
    EventKind.MISSION_COMPLETED: ("MissionCompleted", "Lifecycle", "sortie finished its mission"),
    EventKind.DECISION_MADE: ("DecisionMade", "Decision", "agent decision with objective, candidates, rationale"),
    EventKind.COMMAND_EXECUTED: ("CommandIssued", "Command", "command validated, issued (read back) and applied"),
    EventKind.COMMAND_REJECTED: ("CommandRejected", "Command", "command failed validation"),
    EventKind.COMMAND_COMPLETED: ("CommandCompleted", "Command", "command target reached / took effect"),
    EventKind.COMMAND_SUPERSEDED: ("CommandCancelled", "Command", "replaced by a newer command on the same axis"),
    EventKind.HANDOFF_OFFERED: ("HandoffOffered", "Operational", "control hand-off offered to a position"),
    EventKind.HANDOFF_ACCEPTED: ("HandoffAccepted", "Operational", "control hand-off accepted"),
    EventKind.MOA_DELAY_REPORTED: ("MoaDelayReported", "Operational", "MOA occupant overruns its slot"),
    EventKind.MOA_RELEASED: ("MoaReleased", "Operational", "MOA became free"),
    EventKind.MOA_REASSIGNED: ("MoaReassigned", "Operational", "sortie reassigned to another MOA"),
    EventKind.HOLDING_STARTED: ("HoldingEntered", "Operational", "sortie entered a holding pattern"),
    EventKind.TRACK_IDENTITY_CHANGED: ("TrackIdentified", "Operational", "track identity (F/J/C/...) changed"),
    EventKind.CONTROLLER_STAFFED: ("ControllerStaffed", "Operational", "agent (HUMAN / AI) took over a control position"),
    EventKind.CDCM: ("CommandMissionChanged", "Operational", "CDCM: mission symbol set (I divert-capable / A RTB)"),
    EventKind.CDCM_OVERDUE: ("CommandMissionOverdue", "Operational", "CDCM not done in time after airborne"),
    EventKind.COMMIT_ASSIGNED: ("CommitAssigned", "Operational", "divert-capable asset committed against a target"),
    EventKind.COMMIT_CANCELLED: ("CommitCancelled", "Operational", "commit cancelled (controller, CDCM change, track lost)"),
    EventKind.ACTIVE_RUNWAY_CHANGED: ("ActiveRunwayChanged", "Environment", "active runway of a base changed"),
    EventKind.WIND_CHANGED: ("WindChanged", "Environment", "surface wind of a base changed"),
    EventKind.TURN_STARTED: ("AircraftTurnStarted", "StateChange", "turn of 10 deg or more started"),
    EventKind.HEADING_CHANGED: ("HeadingChanged", "StateChange", "turn completed on the new heading"),
    EventKind.CLIMB_STARTED: ("ClimbStarted", "StateChange", "climb started"),
    EventKind.DESCENT_STARTED: ("DescentStarted", "StateChange", "descent started"),
    EventKind.ALTITUDE_CHANGED: ("AltitudeChanged", "StateChange", "levelled off at the new altitude"),
    EventKind.SPEED_CHANGED: ("SpeedChanged", "StateChange", "new speed reached"),
    EventKind.CONFLICT_PREDICTED: ("ConflictDetected", "Safety", "STCA: loss of separation predicted"),
    EventKind.LOSS_OF_SEPARATION: ("SeparationLost", "Safety", "separation minima infringed"),
    EventKind.SEPARATION_RESTORED: ("SeparationRestored", "Safety", "separation regained (conflict resolved)"),
    EventKind.LIVE_TRAFFIC_SNAPSHOT: ("LiveTrafficReceived", "Observation", "real ADS-B traffic snapshot applied"),
}


def ontology_name(kind: str) -> str:
    return EVENT_CATALOG.get(kind, (kind, "", ""))[0]


def catalog_record() -> dict[str, dict[str, str]]:
    return {kind: {"name": name, "category": category} for kind, (name, category, _m) in EVENT_CATALOG.items()}
