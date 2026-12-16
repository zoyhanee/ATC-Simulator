"""
Table extractors. Each returns (rows, info): rows are flat dicts with
exactly the columns of the table's schema (missing values None), info
is a small dict for the export manifest.

Ground-truth quality (track_points.truth_quality):

  SIM_PLACEHOLDER     simulated dynamics with placeholder performance and
                      no wind: fine for training control policies, NOT a
                      label for real-world trajectory prediction
  ADSB_DEAD_RECKONED  a real civil track between ADS-B reports: use the
                      adsb_reports table (the real reports) as labels
"""

from __future__ import annotations

import json
import os
from typing import Any

from ml.dataset.session_log import SessionLog

LOS_HORIZON_S = 300.0

# (column, type) - types: string, float, int, bool
TRACK_POINTS_SCHEMA = [
    ("session_id", "string"), ("scenario", "string"), ("seed", "int"),
    ("t", "float"), ("tick", "int"),
    ("track_id", "string"), ("callsign", "string"), ("category", "string"), ("type", "string"),
    ("formation", "int"),
    ("src", "string"), ("hex", "string"), ("truth_quality", "string"),
    # ground truth
    ("lat", "float"), ("lon", "float"), ("alt_ft", "float"),
    ("gs_kt", "float"), ("hdg_deg", "float"), ("vs_fpm", "float"),
    # what the controller saw (observation model)
    ("seen", "bool"), ("seen_lat", "float"), ("seen_lon", "float"), ("seen_alt_ft", "float"),
    ("seen_hdg_deg", "float"), ("seen_gs_kt", "float"), ("seen_vs_fpm", "float"), ("seen_age_s", "float"),
    ("seen_site", "string"),
    # ADS-B: seconds of dead reckoning since the last real report
    ("rpt_age_s", "float"),
    # flight data / intent
    ("cfl_ft", "float"), ("sel_hdg_deg", "float"), ("target_spd_kt", "float"), ("target_mach", "float"),
    ("cruise_speed", "bool"), ("turn_dir", "string"),
    ("nav_mode", "string"), ("nav_fix", "string"), ("hold_fix", "string"), ("phase", "string"),
    # operations
    ("owner", "string"), ("offered_to", "string"), ("assigned_moa", "string"), ("planned_moa", "string"),
    ("sortie_status", "string"), ("identity", "string"), ("fuel_min", "float"),
]

ADSB_REPORTS_SCHEMA = [
    ("source", "string"), ("provider", "string"),
    ("fetched_at", "float"), ("sim_time", "float"), ("delay_s", "float"),
    # when the reported position was valid (epoch s; sim s for session logs)
    ("t_report_epoch", "float"), ("t_report_sim", "float"),
    ("hex", "string"), ("callsign", "string"),
    ("lat", "float"), ("lon", "float"), ("alt_ft", "float"),
    ("gs_kt", "float"), ("trk_deg", "float"), ("vs_fpm", "float"),
    ("type", "string"), ("reg", "string"), ("age_s", "float"), ("squawk", "string"),
    ("military", "bool"),
]

DECISIONS_SCHEMA = [
    ("session_id", "string"), ("scenario", "string"), ("seed", "int"),
    ("event_id", "string"), ("tick", "int"), ("t", "float"),
    ("decision_id", "string"), ("decision_maker", "string"), ("maker_kind", "string"),
    ("callsign", "string"), ("track_id", "string"),
    ("objective", "string"), ("rationale", "string"),
    ("observation_id", "string"), ("obs_tick", "int"), ("confidence", "float"),
    ("n_candidates", "int"), ("candidates_json", "string"),
    ("selected_json", "string"), ("situation_json", "string"),
    # outcome
    ("commands_json", "string"), ("n_commands", "int"), ("n_rejected", "int"),
    ("all_completed", "bool"), ("max_time_to_complete_s", "float"),
    ("los_within_horizon", "bool"), ("los_horizon_s", "float"),
]

EVENTS_SCHEMA = [
    ("session_id", "string"), ("event_id", "string"), ("tick", "int"), ("t", "float"),
    ("kind", "string"), ("ontology", "string"), ("category", "string"),
    ("source", "string"), ("target", "string"), ("cause", "string"), ("data_json", "string"),
]

SCHEMAS = {
    "track_points": TRACK_POINTS_SCHEMA,
    "adsb_reports": ADSB_REPORTS_SCHEMA,
    "decisions": DECISIONS_SCHEMA,
    "events": EVENTS_SCHEMA,
}


def _f(value: Any) -> float | None:
    return None if value is None else float(value)


def _row(schema: list[tuple[str, str]], **values: Any) -> dict[str, Any]:
    return {name: values.get(name) for name, _ in schema}


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


def truth_quality(src: str | None, models: dict[str, Any]) -> str:
    if src == "ADSB":
        return "ADSB_DEAD_RECKONED"
    if src == "SIM":
        return f"SIM_{models.get('aircraft_performance', 'PLACEHOLDER')}"
    return "UNKNOWN"


# ----------------------------------------------------------------------
# track_points
# ----------------------------------------------------------------------

def track_points(log: SessionLog, replay: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    One row per track per recorded radar sweep.

    replay=True re-simulates the session (replay.ReplaySession) to add
    the flight data the log only keeps in 5-minute checkpoints (target
    speed / Mach, turn direction, next fix, holding fix, flight phase)
    and checks that the replay reproduces the logged truth. Falls back
    to the log alone when the replay is not possible (schema < 1.3).
    """

    info: dict[str, Any] = {"intent_source": "LOG", "replay_error": None,
                            "replay_max_error_nm": None, "replay_unmatched": None}
    if replay and log.schema >= (1, 3) and log.radar:
        try:
            rows, max_error, unmatched = _track_points_replay(log)
            info.update(intent_source="REPLAY", replay_max_error_nm=round(max_error, 6), replay_unmatched=unmatched)
            return rows, info
        except Exception as exc:  # noqa: BLE001 - fall back to the log
            info["replay_error"] = f"{type(exc).__name__}: {exc}"
    return _track_points_log(log), info


def _seen_columns(seen: dict[str, Any] | None) -> dict[str, Any]:
    if not seen:
        return {"seen": False}
    return {
        "seen": True,
        "seen_lat": _f(seen.get("lat")), "seen_lon": _f(seen.get("lon")), "seen_alt_ft": _f(seen.get("alt_ft")),
        "seen_hdg_deg": _f(seen.get("hdg")), "seen_gs_kt": _f(seen.get("gs_kt")),
        "seen_vs_fpm": _f(seen.get("vs_fpm")), "seen_age_s": _f(seen.get("age_s")),
        "seen_site": seen.get("site"),
    }


def _track_points_log(log: SessionLog) -> list[dict[str, Any]]:
    models = log.models
    rows = []
    for sweep in log.radar:
        for track in sweep["tracks"]:
            src = track.get("src")
            rows.append(_row(
                TRACK_POINTS_SCHEMA, **log.key(),
                t=float(sweep["time"]), tick=sweep["tick"],
                track_id=track.get("id"), callsign=track.get("callsign"),
                category=track.get("category"), type=track.get("type"),
                src=src, hex=track.get("hex"), truth_quality=truth_quality(src, models),
                lat=_f(track["lat"]), lon=_f(track["lon"]), alt_ft=_f(track["alt_ft"]),
                gs_kt=_f(track.get("gs_kt")), hdg_deg=_f(track.get("hdg")), vs_fpm=_f(track.get("vs_fpm")),
                **_seen_columns(track.get("seen")),
                rpt_age_s=_f(track.get("rpt_age_s")),
                cfl_ft=_f(track.get("cfl_ft")), sel_hdg_deg=_f(track.get("sel_hdg")),
                nav_mode=track.get("nav_mode"),
                owner=track.get("owner"), offered_to=track.get("offered_to"),
                assigned_moa=track.get("assigned_moa"), planned_moa=track.get("planned_moa"),
                identity=track.get("identity"), fuel_min=_f(track.get("fuel_min")),
            ))
    return rows


def _next_fix(aircraft) -> str | None:
    navigation = getattr(aircraft, "navigation", None)
    if navigation is None or not hasattr(navigation, "current_leg") or navigation.completed():
        return None
    leg = navigation.current_leg()
    return getattr(getattr(leg, "end", None), "identifier", None) if leg is not None else None


def _track_points_replay(log: SessionLog) -> tuple[list[dict[str, Any]], float, int]:
    from knowledge.aircraft import Aircraft
    from knowledge.geodesy import distance_nm
    from knowledge.location import Location
    from recording.track_info import recorded_track_info
    from replay.replay_session import ReplaySession

    sweeps = {round(r["time"], 3): r for r in log.radar}
    models = log.models
    rows: list[dict[str, Any]] = []
    max_error = [0.0]
    unmatched = [0]

    def on_step(engine, result) -> None:
        t = round(engine.time, 3)
        sweep = sweeps.get(t)
        if sweep is None:
            return
        logged = {}
        for track in sweep["tracks"]:
            logged[track.get("id") or track["callsign"]] = track
        world = engine.world
        # the core's operations and catalog (its own world in a session, phase 0-6c5b)
        operations = engine.operations
        core_world = getattr(engine, "core_world", None)
        catalog = getattr(world if core_world is None else core_world, "catalog", None)
        observation = engine.last_observation
        seen_states = observation.aircraft_states if observation is not None else {}
        quality = (observation.quality or {}) if observation is not None else {}
        for aircraft in world.aircraft():
            if not isinstance(aircraft, Aircraft):
                continue
            state = aircraft.state
            recorded = logged.get(str(aircraft.id)) or logged.get(aircraft.callsign)
            if recorded is None:
                unmatched[0] += 1
            else:
                error = distance_nm(state.location, Location(recorded["lat"], recorded["lon"]))
                max_error[0] = max(max_error[0], error)
            info = recorded_track_info(operations, aircraft) if operations is not None else None
            src = getattr(info, "track_source", "SIM")
            seen = seen_states.get(aircraft.id)
            seen_columns = {"seen": False}
            if seen is not None:
                seen_columns = {
                    "seen": True,
                    "seen_lat": seen.location.latitude, "seen_lon": seen.location.longitude,
                    "seen_alt_ft": float(seen.location.altitude), "seen_hdg_deg": float(seen.heading),
                    "seen_gs_kt": float(seen.ground_speed), "seen_vs_fpm": float(seen.vertical_speed),
                    "seen_age_s": float(getattr(quality.get(aircraft.id), "age_s", 0.0)),
                    "seen_site": getattr(quality.get(aircraft.id), "site", None),
                }
            report_time = getattr(info, "report_time", None)
            flight = catalog.flight_for(aircraft.id) if catalog is not None and hasattr(catalog, "flight_for") else None
            rows.append(_row(
                TRACK_POINTS_SCHEMA, **log.key(),
                t=float(engine.time), tick=engine.clock.tick,
                track_id=str(aircraft.id), callsign=aircraft.callsign,
                category=aircraft.category.value, type=aircraft.aircraft_type,
                formation=aircraft.formation_size,
                src=src, hex=getattr(info, "adsb_hex", None), truth_quality=truth_quality(src, models),
                lat=state.location.latitude, lon=state.location.longitude, alt_ft=float(state.location.altitude),
                gs_kt=float(state.ground_speed), hdg_deg=float(state.heading), vs_fpm=float(state.vertical_speed),
                **seen_columns,
                rpt_age_s=None if src != "ADSB" or report_time is None else max(0.0, engine.time - report_time),
                cfl_ft=_f(state.target_altitude), sel_hdg_deg=_f(state.target_heading),
                target_spd_kt=_f(state.target_speed), target_mach=_f(state.target_mach),
                cruise_speed=bool(state.cruise_speed), turn_dir=state.turn_direction,
                nav_mode=aircraft.nav_mode.value, nav_fix=_next_fix(aircraft),
                hold_fix=aircraft.holding.fix_id if getattr(aircraft, "holding", None) else None,
                phase=flight.phase.value if flight is not None else None,
                owner=getattr(info, "owner", None), offered_to=getattr(info, "offered_to", None),
                assigned_moa=getattr(info, "assigned_moa", None), planned_moa=getattr(info, "planned_moa", None),
                sortie_status=getattr(info, "sortie_status", None), identity=getattr(info, "identity", None),
                fuel_min=_f(state.fuel_minutes),
            ))

    session = ReplaySession(log.path)
    session.run(until_time=max(sweeps) + 1e-6, on_step=on_step)
    return rows, max_error[0], unmatched[0]


# ----------------------------------------------------------------------
# adsb_reports
# ----------------------------------------------------------------------

def _iter_records(path: str):
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                yield json.loads(line)


def adsb_reports(source: SessionLog | str, civil_only: bool = True) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    Real ADS-B reports from a session log (LIVE_TRAFFIC_SNAPSHOT events)
    or a collector file (tools.collect_adsb). A report repeated by
    later snapshots (same aircraft, same report time) is kept once.
    """

    from traffic.reports import TrafficReport, is_civil

    path = source.path if isinstance(source, SessionLog) else source
    name = os.path.splitext(os.path.basename(path))[0]
    rows: list[dict[str, Any]] = []
    keys: set[tuple[str, float]] = set()
    info = {"raw": 0, "duplicates": 0, "excluded_non_civil": 0, "snapshots": 0}
    for record in _iter_records(path):
        if record.get("type") == "event" and record.get("kind") == "LIVE_TRAFFIC_SNAPSHOT":
            data, sim_time = record.get("data") or {}, record.get("time")
        elif record.get("type") == "snapshot":
            data, sim_time = record, None
        else:
            continue
        info["snapshots"] += 1
        fetched = data.get("fetched_at")
        delay = data.get("delay_s") or 0.0
        for raw in data.get("aircraft") or []:
            info["raw"] += 1
            report = TrafficReport.from_row(raw)
            if civil_only and not is_civil(report):
                info["excluded_non_civil"] += 1
                continue
            t_epoch = None if fetched is None else fetched - report.age_s
            key = (report.hex, round(t_epoch if t_epoch is not None else (sim_time or 0.0) - report.age_s, 1))
            if key in keys:
                info["duplicates"] += 1
                continue
            keys.add(key)
            rows.append(_row(
                ADSB_REPORTS_SCHEMA,
                source=name, provider=data.get("provider"),
                fetched_at=_f(fetched), sim_time=_f(sim_time), delay_s=_f(delay),
                t_report_epoch=_f(t_epoch),
                t_report_sim=None if sim_time is None else sim_time - delay - report.age_s,
                hex=report.hex, callsign=report.callsign or None,
                lat=_f(report.latitude), lon=_f(report.longitude), alt_ft=_f(report.altitude_ft),
                gs_kt=_f(report.ground_speed_kt), trk_deg=_f(report.track_deg), vs_fpm=_f(report.vertical_rate_fpm),
                type=report.aircraft_type or None, reg=report.registration or None,
                age_s=_f(report.age_s), squawk=report.squawk or None,
                military=report.military if len(raw) > 12 else None,
            ))
    rows.sort(key=lambda r: (r["hex"], r["t_report_epoch"] if r["t_report_epoch"] is not None else r["t_report_sim"]))
    return rows, info


# ----------------------------------------------------------------------
# decisions
# ----------------------------------------------------------------------

def _maker_kind(maker: str | None) -> str | None:
    if not maker:
        return None
    if maker.startswith("HUMAN"):
        return "HUMAN"
    if maker.startswith("RuleBased"):
        return "RULE"
    return "AGENT"


def _track_ids_by_callsign(log: SessionLog) -> dict[str, str]:
    ids: dict[str, str] = {}
    for checkpoint in log.checkpoints:
        for aircraft in checkpoint.get("aircraft") or []:
            if aircraft.get("id"):
                ids[aircraft["callsign"]] = aircraft["id"]
    for sweep in log.radar:
        for track in sweep["tracks"]:
            if track.get("id"):
                ids[track["callsign"]] = track["id"]
    return ids


def decisions(log: SessionLog, los_horizon_s: float = LOS_HORIZON_S) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """
    One row per DECISION_MADE: the observation it used, the candidates,
    the commands it produced (COMMAND_EXECUTED / REJECTED naming the
    decision) with their final status, and whether the target lost
    separation within los_horizon_s.
    """

    commands_by_decision: dict[str, list[dict[str, Any]]] = {}
    final_by_command: dict[str, dict[str, Any]] = {}
    losses: list[tuple[float, set[str]]] = []
    for event in log.events:
        kind = event.get("kind")
        data = event.get("data") or {}
        if kind in ("COMMAND_EXECUTED", "COMMAND_REJECTED") and data.get("decision"):
            commands_by_decision.setdefault(data["decision"], []).append(event)
        elif kind in ("COMMAND_COMPLETED", "COMMAND_SUPERSEDED") and data.get("command_id"):
            final_by_command.setdefault(data["command_id"], event)
        elif kind == "LOSS_OF_SEPARATION":
            losses.append((event["time"], set(data.get("callsigns") or [])))

    track_ids = _track_ids_by_callsign(log)
    rows = []
    for event in log.events:
        if event.get("kind") != "DECISION_MADE":
            continue
        data = event.get("data") or {}
        t = float(event["time"])
        callsign = data.get("callsign")
        commands = []
        for command in commands_by_decision.get(data.get("decision_id"), []):
            cdata = command.get("data") or {}
            final = final_by_command.get(cdata.get("command_id"))
            if command["kind"] == "COMMAND_REJECTED":
                status = "REJECTED"
            elif final is None:
                status = "OPEN"
            else:
                status = "COMPLETED" if final["kind"] == "COMMAND_COMPLETED" else "CANCELLED"
            commands.append({
                "command_id": cdata.get("command_id"), "command": cdata.get("command"),
                "params": cdata.get("params"), "status": status,
                "t_issued": command["time"], "t_final": final["time"] if final else None,
            })
        durations = [c["t_final"] - c["t_issued"] for c in commands if c["status"] == "COMPLETED"]
        observation_id = data.get("observation_id")
        obs_tick = None
        if observation_id and str(observation_id).split(":")[0].isdigit():
            obs_tick = int(str(observation_id).split(":")[0])
        rows.append(_row(
            DECISIONS_SCHEMA, **log.key(),
            event_id=event.get("id"), tick=event.get("tick"), t=t,
            decision_id=data.get("decision_id"), decision_maker=data.get("decision_maker"),
            maker_kind=_maker_kind(data.get("decision_maker")),
            callsign=callsign, track_id=track_ids.get(callsign),
            objective=data.get("objective"), rationale=data.get("rationale"),
            observation_id=observation_id, obs_tick=obs_tick, confidence=_f(data.get("confidence")),
            n_candidates=len(data.get("candidates") or []),
            candidates_json=_dumps(data.get("candidates") or []),
            selected_json=_dumps(data.get("selected") or []),
            situation_json=_dumps(data.get("situation") or {}),
            commands_json=_dumps(commands), n_commands=len(commands),
            n_rejected=sum(1 for c in commands if c["status"] == "REJECTED"),
            all_completed=bool(commands) and all(c["status"] == "COMPLETED" for c in commands),
            max_time_to_complete_s=max(durations) if durations else None,
            los_within_horizon=any(t < lt <= t + los_horizon_s and callsign in names for lt, names in losses),
            los_horizon_s=los_horizon_s,
        ))
    return rows, {"decisions": len(rows)}


# ----------------------------------------------------------------------
# events
# ----------------------------------------------------------------------

def events(log: SessionLog) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    catalog = log.header.get("event_catalog") or {}
    rows = []
    for event in log.events:
        kind = event.get("kind")
        data = event.get("data") or {}
        if kind == "LIVE_TRAFFIC_SNAPSHOT":
            # the reports themselves are in adsb_reports
            data = {"provider": data.get("provider"), "fetched_at": data.get("fetched_at"),
                    "delay_s": data.get("delay_s"), "aircraft": len(data.get("aircraft") or [])}
        entry = catalog.get(kind) or {}
        rows.append(_row(
            EVENTS_SCHEMA, session_id=log.session_id,
            event_id=event.get("id"), tick=event.get("tick"), t=_f(event.get("time")),
            kind=kind, ontology=entry.get("name"), category=entry.get("category"),
            source=event.get("source"), target=event.get("target"), cause=event.get("cause"),
            data_json=_dumps(data),
        ))
    return rows, {"events": len(rows)}
