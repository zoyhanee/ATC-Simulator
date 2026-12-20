"""
The session record in two parts (phase 0-6a; docs/architecture/20
5.4): what the operational core knows, and the simulator's ground truth.

* CoreRecorder: the core's events (operations, commands, decisions,
  STCA), what each track looked like to the controller ("seen"), the
  core's flight data on it (owner, hand-off offer, MOA, identity), the
  MOA board and the STCA alerts, the static catalog, the operational
  part of each checkpoint and the console's notes.
* TruthRecorder: the simulator's events (aircraft motion, separation
  evaluation, the ADS-B feed), the true state of each aircraft and its
  simulated data (callsign, type, nav mode, ADS-B report age), the
  score, the aircraft and the simulated world's relationships of each
  checkpoint (runtime.relationships.TruthRelationships) and the final
  result.

A core in a process of its own (python -m corehost, phase 0-6c6f, user
decision "코어가 자기 부분을 씀") writes the core part itself, under the
name and with the header the session announced (SessionInfo.record_json);
the simulator writes the truth part (recording.session_recorder.
TruthPartRecorder), the console's notes in it.

recording.merge joins the two parts tick by tick into the session log
(schema 1.5) that SessionRecorder writes; SessionRecorder itself is the
two recorders joined live, so the merged parts and the log are the
same, record for record (tools.golden_check checks it).

A part file is JSON lines: the first line names the part and holds its
header ({"part", "format", "header"}), every other line is a batch
{"phase", "tick", "records"}: phase "step" (one engine tick: events,
radar), "checkpoint" (catalog, checkpoint), "note" (a console note after
that tick) or "footer". Part files end in .core.ndjson / .truth.ndjson,
so the tools that read *.jsonl session logs pass them by.

What still reads across the line (one process for now): the truth
part's relationships name flights as the core's catalog does and take
the predicted conflicts from the core's STCA (runtime.relationships);
event ids ("<tick>.<n>") come from the core World's counter. Each part
reads its side's part of a tick's result (phase 0-6c5f:
runtime.simulation_step_result.CoreStepResult from the core's engine,
TruthStepResult from the simulator's): the radar record's two halves
come from the truth part's track_info (the simulator's data of each
aircraft) and the core part's flight_data (the core's flight data of
each track it sees and flight it holds), the checkpoint's hand-offs
from the flights the core holds (phase 0-6b2). Event origin is set where
the event is made (runtime.sim_event.SimEvent.origin); each side's part
keeps its own events. Each part's checkpoint is made from its side's
engine (phase 0-6c5e: CoreEngine, SimulatorEngine); the coordinator
brings both relationship graphs up to the checkpoint's tick inside the
tick.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable
from typing import Any, TextIO

from runtime.simulation_step_result import SIMULATOR_ORIGIN, is_simulator_event

PART_FORMAT = 1
CORE, TRUTH = "core", "truth"
TRUTH_ORIGIN = SIMULATOR_ORIGIN   # SimEvent.origin of the simulator's events

# track fields of each part (session schema 1.5)
KINEMATICS = ("lat", "lon", "alt_ft", "hdg", "gs_kt", "vs_fpm", "cfl_ft", "sel_hdg", "fuel_min")
CORE_TRACK = ("owner", "offered_to", "assigned_moa", "identity", "planned_moa")


def part_paths(path: str) -> tuple[str, str]:
    """The core and truth part files beside the session log `path`."""
    stem = path.removesuffix(".jsonl")
    return f"{stem}.core.ndjson", f"{stem}.truth.ndjson"


# the name a session's log goes by (a file name without its extension, as the simulator makes it: no directory, no
# "..", no name that Windows keeps for a device)
RECORD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_DEVICE = re.compile(r"(CON|PRN|AUX|NUL|COM\d|LPT\d)(\..*)?", re.IGNORECASE)


def _plain_name(name: Any) -> bool:
    return isinstance(name, str) and bool(RECORD_NAME.fullmatch(name)) and ".." not in name \
        and not _DEVICE.fullmatch(name)


def record_json(name: str, header: dict[str, Any]) -> str:
    """What a session announces of its log (SessionInfo.record_json, phase 0-6c6f): its name and header."""
    if not _plain_name(name):
        raise ValueError(f"session log name {name!r} is not a plain file name")
    return json.dumps({"name": name, "header": header}, ensure_ascii=False, default=str)


def announced_record(text: str) -> tuple[str, dict[str, Any]]:
    """
    The log name and header a session announced (SessionInfo.record_json). The name comes from the bus: only a
    plain file name is taken (no directory, nothing that starts with a dot), so a part goes nowhere but where its
    writer keeps its logs.
    """
    try:
        value = json.loads(text)
    except json.JSONDecodeError as error:
        raise ValueError(f"the session's record_json is not JSON: {error}") from None
    name = value.get("name") if isinstance(value, dict) else None
    header = value.get("header") if isinstance(value, dict) else None
    if not _plain_name(name):
        raise ValueError(f"the session's log name {name!r} is not a plain file name")
    if not isinstance(header, dict):
        raise ValueError("the session's record_json has no header")  # noqa: TRY004 - a bad message, as above
    return name, header


def core_part_recorder(directory: str) -> Callable[[Any], CoreRecorder]:
    """
    The core part's recorder of each recorded session a core in a process of its own opens (phase 0-6c6f):
    `<directory>/<name>.core.ndjson`, with the header and cadence the session announced
    (runtime.core_side.CoreSide's recorder_for).
    """

    def recorder_for(info) -> CoreRecorder:
        name, header = announced_record(info.record_json)
        path = part_paths(os.path.join(directory, f"{name}.jsonl"))[0]
        return CoreRecorder(path, header=header, radar_interval_s=float(header.get("radar_interval_s", 4.0)),
                            checkpoint_interval_s=float(info.checkpoint_interval_s))

    return recorder_for


def step_time(step) -> float:
    """A tick's time: its part's (phase 0-6c5f), else the observation's, else the tick."""
    time = getattr(step, "time", None)
    if time is not None:
        return time
    observation = getattr(step, "observation", None)
    return observation.time if observation is not None else float(step.tick)


def _track_info(step) -> dict:
    """The simulator's data of each aircraft (a step built by hand without it: the observation's track information)."""
    observation = getattr(step, "observation", None)
    return getattr(step, "track_info", None) or (observation.tracks if observation is not None else {})


def _flight_data(step) -> dict[Any, dict[str, Any]]:
    """The core's flight data by track id (without operations: the observation's track information)."""
    flight_data = getattr(step, "flight_data", None)
    if flight_data:
        return flight_data
    observation = step.observation
    tracks = observation.tracks if observation is not None else {}
    return {i: {key: getattr(info, key, None) for key in CORE_TRACK} for i, info in tracks.items()}


def event_origin(event) -> str:
    """TRUTH for the simulator's events (SimEvent.origin "sim"), CORE for every other event."""
    return TRUTH if is_simulator_event(event) else CORE


# ----------------------------------------------------------------------
# radar sweep
# ----------------------------------------------------------------------

def core_radar(step, time: float) -> dict[str, Any]:
    """The core's half of a radar record: seen tracks, flight data, MOA board, STCA alerts."""
    observation = step.observation
    data_by_id = _flight_data(step)
    seen_states = observation.aircraft_states if observation is not None else {}
    quality = observation.quality if observation is not None else {}
    tracks = []
    for aircraft_id in [*seen_states, *(i for i in data_by_id if i not in seen_states)]:
        seen = seen_states.get(aircraft_id)
        data = data_by_id.get(aircraft_id)
        q = quality.get(aircraft_id)
        flight_data = {key: data.get(key) for key in CORE_TRACK} if data is not None else {}
        if seen is None and not any(value is not None for value in flight_data.values()):
            continue                  # neither seen nor known to the core
        track: dict[str, Any] = {"id": str(aircraft_id)}
        if seen is not None:
            track["seen"] = {
                "lat": round(seen.location.latitude, 5),
                "lon": round(seen.location.longitude, 5),
                "alt_ft": round(seen.location.altitude),
                "hdg": round(seen.heading, 1),
                "gs_kt": round(seen.ground_speed, 1),
                "vs_fpm": round(seen.vertical_speed),
                "age_s": round(getattr(q, "age_s", 0.0), 1),
                **({"site": q.site} if getattr(q, "site", None) else {}),
            }
        track.update(flight_data)
        tracks.append(track)

    moas = []
    alerts = []
    if observation is not None:
        for status in observation.moa_status.values():
            moas.append({
                "moa": status.moa_id,
                "active": status.active,
                "occupant": status.occupant,
                "release_time": status.expected_release_time,
                "reserved_by": status.reserved_by,
            })
        for alert in observation.alerts:
            alerts.append({
                "ids": [str(alert.first_aircraft_id), str(alert.second_aircraft_id)],
                "time_to_los_s": round(alert.time_to_los_s),
                "cpa_nm": round(alert.cpa_distance_nm, 2),
            })
    return {"type": "radar", "tick": step.tick, "time": round(time, 3), "tracks": tracks,
            "moas": moas, "alerts": alerts}


def truth_radar(step, time: float) -> dict[str, Any]:
    """The simulator's half of a radar record: every aircraft's true state and simulated data, the score."""
    info_by_id = _track_info(step)
    tracks = []
    for aircraft_id, state in step.aircraft_states.items():
        info = info_by_id.get(aircraft_id)
        track: dict[str, Any] = {"id": str(aircraft_id)}
        source = getattr(info, "track_source", "SIM")
        if info is not None:
            track.update({
                "src": source,
                "callsign": getattr(info, "callsign", str(aircraft_id)[:8]),
                "category": getattr(info, "category", None),
                "type": getattr(info, "aircraft_type", None),
                "nav_mode": getattr(info, "nav_mode", None),
                "destination": getattr(info, "destination", None),
            })
        track.update({
            "lat": round(state.location.latitude, 5),
            "lon": round(state.location.longitude, 5),
            "alt_ft": round(state.location.altitude),
            "hdg": round(state.heading, 1),
            "gs_kt": round(state.ground_speed, 1),
            "vs_fpm": round(state.vertical_speed),
            "cfl_ft": state.target_altitude,
            "sel_hdg": state.target_heading,
            "fuel_min": round(state.fuel_minutes, 1) if state.fuel_minutes is not None else None,
        })
        if source == "ADSB":
            # the truth above is dead reckoning for rpt_age_s seconds
            # since the last real report (labels: LIVE_TRAFFIC_SNAPSHOT)
            report_time = getattr(info, "report_time", None)
            track["hex"] = getattr(info, "adsb_hex", None)
            track["rpt_age_s"] = None if report_time is None else round(max(0.0, time - report_time), 1)
        tracks.append(track)
    score = step.score_result.current_score if step.score_result else None
    record = {"type": "radar", "tick": step.tick, "time": round(time, 3), "score": score, "tracks": tracks}
    # simulated callsigns of info without an aircraft (an STCA alert may still name it)
    others = {str(i): getattr(info, "callsign", None) for i, info in info_by_id.items()
              if i not in step.aircraft_states}
    if others:
        record["callsigns"] = others
    return record


# ----------------------------------------------------------------------
# checkpoint and catalog
# ----------------------------------------------------------------------

def truth_checkpoint(simulator) -> dict[str, Any]:
    """
    The aircraft of a checkpoint (true state, targets, modes) and the
    relationships only the simulated world shows (T18), from the
    simulator's engine (sim.engine.SimulatorEngine, phase 0-6c5e). Its
    relationship graph is brought up to this tick first; it names the
    flights as the core's catalog does, from the core's state of the end
    of the tick (the coordinator brought the core's graph up to this tick
    before the core sent it: SimulationEngine.refresh_relationships).
    """
    aircraft = []
    for a in simulator.world.aircraft():
        s = a.state
        navigation = getattr(a, "navigation", None)
        fix = None
        if navigation is not None and hasattr(navigation, "current_leg") and not navigation.completed():
            leg = navigation.current_leg()
            fix = getattr(getattr(leg, "end", None), "identifier", None) if leg is not None else None
        aircraft.append({
            "id": str(a.id),
            "callsign": a.callsign,
            "type": a.aircraft_type,
            "category": a.category.value,
            "formation": a.formation_size,
            "lat": round(s.location.latitude, 6),
            "lon": round(s.location.longitude, 6),
            "alt_ft": round(s.location.altitude, 1),
            "hdg": round(s.heading, 2),
            "gs_kt": round(s.ground_speed, 2),
            "vs_fpm": round(s.vertical_speed, 1),
            "target_hdg": s.target_heading,
            "target_alt": s.target_altitude,
            "target_spd": None if s.target_speed is None else round(s.target_speed, 2),
            "target_mach": s.target_mach,
            "cruise_speed": s.cruise_speed,
            "turn_direction": s.turn_direction,
            "nav_mode": a.nav_mode.value,
            "nav_fix": fix,
            "hold_fix": a.holding.fix_id if getattr(a, "holding", None) else None,
            "fuel_min": None if s.fuel_minutes is None else round(s.fuel_minutes, 2),
        })
    record = {"type": "checkpoint", "tick": simulator.clock.tick, "time": round(simulator.time, 3),
              "aircraft": aircraft}
    if simulator.operations is not None:
        # the relationships only the simulated world shows (T18)
        truth = simulator.world.truth_relationships
        truth.update(simulator)
        record["relationships"] = truth.records(static=False)
    return record


def core_checkpoint(core) -> dict[str, Any]:
    """
    The operational state of a checkpoint (hand-offs, sorties, MOA board
    ...), flights, the core's relationships, from the core's engine
    (runtime.core_engine.CoreEngine, phase 0-6c5e).
    """
    world = core.world
    operations = world.operations
    ops = None
    if operations is not None:
        ops = {
            "trainee_position": operations.trainee_position,
            "handoff": {
                operations.callsign_for(flight_id): {
                    "owner": operations.handoff.owner(flight_id),
                    "offered_to": operations.handoff.offered_to(flight_id),
                }
                for flight_id in operations.flight_ids()
            },
            "sorties": {
                c: {"status": s.status.value, "assigned_moa": s.assigned_moa, "cdcm": s.cdcm_code}
                for c, s in operations.sorties.items()
            },
            "commits": {
                operations.callsign_for(a): operations.callsign_for(t) for a, t in operations.commits.items()
            },
            "moa_board": {
                m: {"occupant": st.occupant, "release_time": st.expected_release_time,
                    "reserved_by": st.reserved_by, "active": st.active}
                for m, st in operations.board.snapshot().items()
            },
            "identities": {operations.callsign_for(i): c for i, c in operations.identities.items()},
            "runways": {
                b: {"active": r.active.label if r.active else None, "manual": r.manual, "wind": r.wind.label()}
                for b, r in operations.runways.items()
            },
        }
    graph = world.relationships
    if operations is not None:
        graph.update(core)
    return {
        "type": "checkpoint",
        "tick": core.clock.tick,
        "time": round(core.time, 3),
        "operations": ops,
        "flights": world.catalog.flight_records(),
        "relationships": graph.records(static=False),
    }


def catalog_record(core) -> dict[str, Any]:
    """Static entities and structural relationships (written once), from the core's engine."""
    world = core.world
    return {
        "type": "catalog",
        "tick": core.clock.tick,
        "time": round(core.time, 3),
        "entities": world.catalog.static_records(),
        "relationships": world.relationships.records(static=True),
    }


# ----------------------------------------------------------------------
# the recorders
# ----------------------------------------------------------------------

class _PartRecorder:
    """Cadence and the part file (optional: without a path, it only returns its records)."""

    part = ""

    def __init__(self, path: str | None, *, header: dict[str, Any], radar_interval_s: float,
                 checkpoint_interval_s: float) -> None:
        self.path = path
        self.radar_interval_s = radar_interval_s
        self.checkpoint_interval_s = checkpoint_interval_s
        self._next_radar = 0.0
        self._next_checkpoint = 0.0
        self.tick = -1                    # last engine tick recorded
        self._file: TextIO | None = None
        if path is not None:
            directory = os.path.dirname(path)
            if directory:
                os.makedirs(directory, exist_ok=True)
            self._file = open(path, "w", encoding="utf-8")  # noqa: SIM115 - open for the session, closed in close()
            self._line({"part": self.part, "format": PART_FORMAT, "header": header})

    def _line(self, value: dict[str, Any]) -> None:
        if self._file is not None:
            self._file.write(json.dumps(value, ensure_ascii=False, default=str))
            self._file.write("\n")

    def _batch(self, phase: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if records:
            self._line({"phase": phase, "tick": self.tick, "records": records})
            if phase != "step" and self._file is not None:
                self._file.flush()        # a killed session still merges up to here (merge --partial)
        return records

    def _events(self, step) -> list[dict[str, Any]]:
        records = []
        for event in step.events:
            to_record = getattr(event, "to_record", None)
            if callable(to_record) and event_origin(event) == self.part:
                records.append(to_record())
        return records

    def _radar_due(self, time: float) -> bool:
        if time + 1e-9 < self._next_radar:
            return False
        self._next_radar = time + self.radar_interval_s
        return True

    def checkpoint_due(self, time: float) -> bool:
        """Whether a checkpoint is recorded at `time` (the coordinator asks before the end of the tick)."""
        return time + 1e-9 >= self._next_checkpoint

    def _checkpoint_due(self, engine) -> bool:
        if not self.checkpoint_due(engine.time):
            return False
        self._next_checkpoint = engine.time + self.checkpoint_interval_s
        return True

    def note(self, kind: str, time: float, **data: Any) -> list[dict[str, Any]]:
        """
        A console / session annotation (e.g. AI toggled), after the last recorded tick: in the core part, or in the
        truth part when the core runs in a process of its own (phase 0-6c6f; recording.merge takes a tick's notes
        from both parts).
        """
        return self._batch("note", [{"type": "note", "time": round(time, 3), "kind": kind, "data": data}])

    def _close(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None


class CoreRecorder(_PartRecorder):
    """What the operational core knows and did (no ground truth)."""

    part = CORE

    def __init__(self, path: str | None, *, header: dict[str, Any], radar_interval_s: float = 4.0,
                 checkpoint_interval_s: float = 300.0) -> None:
        super().__init__(path, header=header, radar_interval_s=radar_interval_s,
                         checkpoint_interval_s=checkpoint_interval_s)
        self._catalog_written = False

    def __call__(self, step) -> list[dict[str, Any]]:
        self.tick = step.tick
        records = self._events(step)
        time = step_time(step)
        if self._radar_due(time):
            records.append(core_radar(step, time))
        return self._batch("step", records)

    def maybe_checkpoint(self, core) -> list[dict[str, Any]]:
        """The checkpoint of the core's engine (runtime.core_engine.CoreEngine), when one is due."""
        if not self._checkpoint_due(core):
            return []
        records = []
        if not self._catalog_written and core.world.catalog.built:
            self._catalog_written = True
            records.append(catalog_record(core))
        records.append(core_checkpoint(core))
        return self._batch("checkpoint", records)

    def close(self, result: Any | None = None) -> list[dict[str, Any]]:
        self._close()
        return []


class TruthRecorder(_PartRecorder):
    """The simulator's ground truth and the session result."""

    part = TRUTH

    def __init__(self, path: str | None, *, header: dict[str, Any], radar_interval_s: float = 4.0,
                 checkpoint_interval_s: float = 300.0) -> None:
        super().__init__(path, header=header, radar_interval_s=radar_interval_s,
                         checkpoint_interval_s=checkpoint_interval_s)

    def __call__(self, step) -> list[dict[str, Any]]:
        self.tick = step.tick
        records = self._events(step)
        time = step_time(step)
        if self._radar_due(time):
            records.append(truth_radar(step, time))
        return self._batch("step", records)

    def maybe_checkpoint(self, simulator) -> list[dict[str, Any]]:
        """The checkpoint of the simulator's engine (sim.engine.SimulatorEngine), when one is due."""
        if not self._checkpoint_due(simulator):
            return []
        return self._batch("checkpoint", [truth_checkpoint(simulator)])

    def close(self, result: Any | None = None) -> list[dict[str, Any]]:
        records = []
        if result is not None:
            records = self._batch("footer", [{
                "type": "footer",
                "final_score": getattr(result, "final_score", None),
                "completed": getattr(result, "completed", None),
                "success": getattr(result, "success", None),
                "reason": getattr(result, "reason", None),
            }])
        self._close()
        return records


def truth_header(header: dict[str, Any]) -> dict[str, Any]:
    """The truth part's header: enough to pair it with its core part."""
    return {key: header.get(key) for key in ("schema_version", "scenario", "seed", "created_utc")}
