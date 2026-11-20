"""
JSONL session recorder (dataset v1).

One JSON object per line:

  {"type": "header", ...}                       session metadata
  {"type": "event", "tick", "time", "kind", "source", "data"}
  {"type": "radar", "tick", "time", "tracks": [...], "moas": [...],
   "alerts": [...]}                              every radar sweep
  {"type": "footer", ...}                       final result

Timestamps are simulation seconds; the file is deterministic for a
given scenario, seed and command sequence (wall-clock values only
appear in the header).
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any, TextIO

SCHEMA_VERSION = "1.0"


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
    ) -> None:
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self.path = path
        self.radar_interval_s = radar_interval_s
        self._next_radar = 0.0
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
                "created_utc": datetime.now(timezone.utc).isoformat(),
                "metadata": metadata or {},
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
        tracks_info = observation.tracks if observation is not None else {}
        tracks = []

        for aircraft_id, state in step.aircraft_states.items():
            info = tracks_info.get(aircraft_id)
            tracks.append(
                {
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
            )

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
