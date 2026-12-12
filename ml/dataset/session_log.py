"""
Read-only view of a session JSONL log (recording.session_recorder).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any

# What the models behind the simulated truth were before schema 1.4
# recorded them in the header (they have not changed since).
LEGACY_MODELS = {
    "aircraft_performance": "PLACEHOLDER",
    "wind": "NONE",
    "pilot_response": "IMMEDIATE",
    "civil_traffic_truth": "ADSB_DEAD_RECKONED",
}


def schema_tuple(version: str | None) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in str(version or "0").split("."))
    except ValueError:
        return (0,)


@dataclass
class SessionLog:
    path: str
    header: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)
    radar: list[dict[str, Any]] = field(default_factory=list)
    checkpoints: list[dict[str, Any]] = field(default_factory=list)
    footer: dict[str, Any] | None = None

    def __post_init__(self) -> None:
        with open(self.path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                record = json.loads(line)
                kind = record.get("type")
                if kind == "header":
                    self.header = record
                elif kind == "event":
                    self.events.append(record)
                elif kind == "radar":
                    self.radar.append(record)
                elif kind == "checkpoint":
                    self.checkpoints.append(record)
                elif kind == "footer":
                    self.footer = record

    @property
    def session_id(self) -> str:
        return os.path.splitext(os.path.basename(self.path))[0]

    @property
    def schema(self) -> tuple[int, ...]:
        return schema_tuple(self.header.get("schema_version"))

    @property
    def models(self) -> dict[str, Any]:
        return dict(self.header.get("models") or LEGACY_MODELS)

    @property
    def has_live_traffic(self) -> bool:
        return any(e.get("kind") == "LIVE_TRAFFIC_SNAPSHOT" for e in self.events)

    def key(self) -> dict[str, Any]:
        """Columns that identify the session in every table."""
        return {
            "session_id": self.session_id,
            "scenario": self.header.get("scenario"),
            "seed": self.header.get("seed"),
        }

    def summary(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "path": self.path,
            "schema_version": self.header.get("schema_version"),
            "scenario": self.header.get("scenario"),
            "seed": self.header.get("seed"),
            "position": self.header.get("position"),
            "controller": self.header.get("controller"),
            "models": self.models,
            "duration_s": self.radar[-1]["time"] if self.radar else 0.0,
            "footer": self.footer,
        }
