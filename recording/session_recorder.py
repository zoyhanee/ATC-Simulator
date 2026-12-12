"""
JSONL session recorder (dataset v1).

One JSON object per line:

  {"type": "header", ...}                       session metadata
  {"type": "event", "tick", "time", "kind", "source", "data"}
  {"type": "radar", "tick", "time", "tracks": [...], "moas": [...],
   "alerts": [...]}                              every radar sweep; a
                                                 track holds the ground
                                                 truth and "seen" (what
                                                 the controller saw);
                                                 "id" = stable track key,
                                                 "src" = SIM / ADSB (ADSB:
                                                 "hex", "rpt_age_s" since
                                                 the last real report);
                                                 seen "site" = radar site
                                                 of the last plot
                                                 (RADAR_NET, schema 1.5)
  {"type": "catalog", "entities": [...], "relationships": [...]}
                                                 static entities and
                                                 structural relationships
                                                 (once, before the first
                                                 checkpoint)
  {"type": "checkpoint", "tick", "time", "aircraft": [...],
   "operations": {...}, "flights": [...],
   "relationships": [...]}                       full snapshot every
                                                 checkpoint_interval_s
  {"type": "footer", ...}                       final result

Events carry a deterministic id ("<tick>.<n>"), a target and, when
caused by another event (e.g. a command), its id in "cause".
Command events also carry command_id, receiver, objective, priority
and status (runtime.command_registry). The header's "event_catalog"
maps every event kind to its ontology name and category
(runtime.event_catalog).

A RADAR_NET session keeps its radar sites (position, range,
rotation, phase) in metadata.session.radar_sites, so a replay sees
the same radars even after the site list changes.

The header's "models" states the fidelity of the simulated truth
(placeholder aircraft performance, no wind): train trajectory
predictors on real reports, not on simulated tracks.

Timestamps are simulation seconds; the file is deterministic for a
given scenario, seed and command sequence (wall-clock values only
appear in the header).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, TextIO

from knowledge.aircraft_performance import MODEL_STATUS as PERFORMANCE_MODEL_STATUS
from knowledge.atmosphere import WIND_MODEL
from runtime.event_catalog import catalog_record as event_catalog_record

SCHEMA_VERSION = "1.5"


def model_record() -> dict[str, Any]:
    """
    Fidelity of the models behind the recorded ground truth (header
    "models"), so dataset tools can tell simulated truth from real
    measurements: simulated tracks follow placeholder performance with
    no wind; civil tracks are real ADS-B reports dead-reckoned between
    snapshots; pilots respond on the tick a command is issued.
    """

    return {
        "aircraft_performance": PERFORMANCE_MODEL_STATUS,
        "wind": WIND_MODEL,
        "pilot_response": "IMMEDIATE",
        "civil_traffic_truth": "ADSB_DEAD_RECKONED",
    }


class SessionRecorder:
    def __init__(
        self,
        path: str,
        *,
        scenario: str,
        seed: int | None,
        position: str | None,
        controller: str,
        radar_interval_s: float = 4.0,
        metadata: dict[str, Any] | None = None,
        checkpoint_interval_s: float = 300.0,
    ) -> None:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self.path = path
        self.radar_interval_s = radar_interval_s
        self._next_radar = 0.0
        self.checkpoint_interval_s = checkpoint_interval_s
        self._next_checkpoint = 0.0
        self._catalog_written = False
        self._file: TextIO | None = open(path, "w", encoding="utf-8")
        self._write(
            {
                "type": "header",
                "schema_version": SCHEMA_VERSION,
                "scenario": scenario,
                "seed": seed,
                "position": position,
                "controller": controller,
                "radar_interval_s": radar_interval_s,
                "checkpoint_interval_s": checkpoint_interval_s,
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "models": model_record(),
                "metadata": metadata or {},
                "event_catalog": event_catalog_record(),
            }
        )

    def _write(self, record: dict[str, Any]) -> None:
        if self._file is None:
            return
        self._file.write(json.dumps(record, ensure_ascii=False, default=str))
        self._file.write("\n")

    def __call__(self, step) -> None:
        for event in step.events:
            to_record = getattr(event, "to_record", None)
            if callable(to_record):
                self._write(to_record())

        observation = step.observation
        time = observation.time if observation is not None else float(step.tick)

        if time + 1e-9 >= self._next_radar:
            self._next_radar = time + self.radar_interval_s
            self._write(self._radar_record(step, time))

    def maybe_checkpoint(self, engine) -> None:
        """
        Full world snapshot (aircraft state incl. targets / modes and
        the operational state) every checkpoint_interval_s.
        """

        time = engine.time
        if time + 1e-9 < self._next_checkpoint:
            return
        self._next_checkpoint = time + self.checkpoint_interval_s
        if not self._catalog_written and engine.world.catalog.built:
            self._catalog_written = True
            self._write(catalog_record(engine))
        self._write(checkpoint_record(engine))

    def note(self, kind: str, time: float, **data: Any) -> None:
        """
        Record a console/session annotation (e.g. AI toggled).
        """

        self._write(
            {
                "type": "note",
                "time": round(time, 3),
                "kind": kind,
                "data": data,
            }
        )

    def _radar_record(self, step, time: float) -> dict[str, Any]:
        observation = step.observation
        tracks_info = getattr(step, "track_info", None) or (observation.tracks if observation is not None else {})
        seen_states = observation.aircraft_states if observation is not None else {}
        quality = observation.quality if observation is not None else {}
        tracks = []

        for aircraft_id, state in step.aircraft_states.items():
            info = tracks_info.get(aircraft_id)
            seen = seen_states.get(aircraft_id)
            q = quality.get(aircraft_id)
            source = getattr(info, "track_source", "SIM")
            track = {
                # stable track key (aircraft UUID; deterministic for
                # scenario aircraft and ADS-B hex) and truth source
                "id": str(aircraft_id),
                "src": source,
                # what the controller saw (observation model)
                "seen": None if seen is None else {
                    "lat": round(seen.location.latitude, 5),
                    "lon": round(seen.location.longitude, 5),
                    "alt_ft": round(seen.location.altitude),
                    "hdg": round(seen.heading, 1),
                    "gs_kt": round(seen.ground_speed, 1),
                    "vs_fpm": round(seen.vertical_speed),
                    "age_s": round(getattr(q, "age_s", 0.0), 1),
                    **({"site": q.site} if getattr(q, "site", None) else {}),
                },
                "callsign": getattr(info, "callsign", str(aircraft_id)[:8]),
                "category": getattr(info, "category", None),
                "type": getattr(info, "aircraft_type", None),
                "lat": round(state.location.latitude, 5),
                "lon": round(state.location.longitude, 5),
                "alt_ft": round(state.location.altitude),
                "hdg": round(state.heading, 1),
                "gs_kt": round(state.ground_speed, 1),
                "vs_fpm": round(state.vertical_speed),
                "cfl_ft": state.target_altitude,
                "sel_hdg": state.target_heading,
                "fuel_min": (
                    round(state.fuel_minutes, 1)
                    if state.fuel_minutes is not None
                    else None
                ),
                "owner": getattr(info, "owner", None),
                "offered_to": getattr(info, "offered_to", None),
                "nav_mode": getattr(info, "nav_mode", None),
                "assigned_moa": getattr(info, "assigned_moa", None),
                "identity": getattr(info, "identity", None),
                "destination": getattr(info, "destination", None),
                "planned_moa": getattr(info, "planned_moa", None),
            }
            if source == "ADSB":
                # the truth above is dead reckoning for rpt_age_s seconds
                # since the last real report (labels: LIVE_TRAFFIC_SNAPSHOT)
                report_time = getattr(info, "report_time", None)
                track["hex"] = getattr(info, "adsb_hex", None)
                track["rpt_age_s"] = None if report_time is None else round(max(0.0, time - report_time), 1)
            tracks.append(track)

        moas = []
        alerts = []
        if observation is not None:
            for status in observation.moa_status.values():
                moas.append(
                    {
                        "moa": status.moa_id,
                        "active": status.active,
                        "occupant": status.occupant,
                        "release_time": status.expected_release_time,
                        "reserved_by": status.reserved_by,
                    }
                )
            for alert in observation.alerts:
                first = tracks_info.get(alert.first_aircraft_id)
                second = tracks_info.get(alert.second_aircraft_id)
                alerts.append(
                    {
                        "ids": [str(alert.first_aircraft_id), str(alert.second_aircraft_id)],
                        "pair": [
                            getattr(first, "callsign", None),
                            getattr(second, "callsign", None),
                        ],
                        "time_to_los_s": round(alert.time_to_los_s),
                        "cpa_nm": round(alert.cpa_distance_nm, 2),
                    }
                )

        score = step.score_result.current_score if step.score_result else None

        return {
            "type": "radar",
            "tick": step.tick,
            "time": round(time, 3),
            "score": score,
            "tracks": tracks,
            "moas": moas,
            "alerts": alerts,
        }

    def close(self, result: Any | None = None) -> None:
        if self._file is None:
            return
        if result is not None:
            self._write(
                {
                    "type": "footer",
                    "final_score": getattr(result, "final_score", None),
                    "completed": getattr(result, "completed", None),
                    "success": getattr(result, "success", None),
                    "reason": getattr(result, "reason", None),
                }
            )
        self._file.close()
        self._file = None


def checkpoint_record(engine) -> dict[str, Any]:
    world = engine.world
    operations = world.operations
    aircraft = []
    for a in world.aircraft():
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
    ops = None
    if operations is not None:
        ops = {
            "trainee_position": operations.trainee_position,
            "handoff": {
                operations.callsign_for(a.id): {
                    "owner": operations.handoff.owner(a.id),
                    "offered_to": operations.handoff.offered_to(a.id),
                }
                for a in world.aircraft()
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
        graph.update(engine)
    return {
        "type": "checkpoint",
        "tick": engine.clock.tick,
        "time": round(engine.time, 3),
        "aircraft": aircraft,
        "operations": ops,
        "flights": world.catalog.flight_records(),
        "relationships": graph.records(static=False),
    }


def catalog_record(engine) -> dict[str, Any]:
    """Static entities and structural relationships (written once)."""
    world = engine.world
    return {
        "type": "catalog",
        "tick": engine.clock.tick,
        "time": round(engine.time, 3),
        "entities": world.catalog.static_records(),
        "relationships": world.relationships.records(static=True),
    }
