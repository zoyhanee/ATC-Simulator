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

The recorder is two recorders joined live (phase 0-6a,
recording.parts): the core's part (what the controller saw and the
core knew and did) and the simulator's truth part. With parts=True it
also writes the two parts beside the log; recording.merge joins them
back into the same log, record for record.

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
from recording.merge import merge_batch, merge_checkpoint
from recording.parts import (
    CORE,
    TRUTH,
    CoreRecorder,
    TruthRecorder,
    catalog_record,
    core_checkpoint,
    event_origin,
    part_paths,
    truth_checkpoint,
    truth_header,
)
from runtime.event_catalog import catalog_record as event_catalog_record

__all__ = ["SCHEMA_VERSION", "SessionRecorder", "TruthPartRecorder", "catalog_record", "checkpoint_record",
           "model_record", "session_header"]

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


def session_header(*, scenario: str, seed: int | None, position: str | None, controller: str,
                   radar_interval_s: float = 4.0, checkpoint_interval_s: float = 300.0,
                   metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    A session log's header. A simulator whose core runs in a process of its own announces it with the session
    (SessionInfo.record_json, phase 0-6c6f), so that both parts carry the same header and merge.
    """
    return {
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


def _cadence(header: dict[str, Any]) -> dict[str, float]:
    return {"radar_interval_s": header["radar_interval_s"], "checkpoint_interval_s": header["checkpoint_interval_s"]}


class SessionRecorder:
    def __init__(
        self,
        path: str,
        *,
        scenario: str | None = None,
        seed: int | None = None,
        position: str | None = None,
        controller: str = "HUMAN",
        radar_interval_s: float = 4.0,
        metadata: dict[str, Any] | None = None,
        checkpoint_interval_s: float = 300.0,
        parts: bool = False,
        header: dict[str, Any] | None = None,
    ) -> None:
        """`header`: one made beforehand (session_header), in place of the one the other arguments make."""
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        self.path = path
        if header is None:
            if scenario is None:
                raise TypeError("SessionRecorder needs a scenario or a header")
            header = session_header(scenario=scenario, seed=seed, position=position, controller=controller,
                                    radar_interval_s=radar_interval_s, checkpoint_interval_s=checkpoint_interval_s,
                                    metadata=metadata)
        self.header = header
        cadence = _cadence(header)
        self.radar_interval_s = cadence["radar_interval_s"]
        self.checkpoint_interval_s = cadence["checkpoint_interval_s"]
        # the parts beside the log (parts=True), e.g. to check recording.merge
        self.part_paths = part_paths(path) if parts else None
        core_path, truth_path = self.part_paths or (None, None)
        self.core = CoreRecorder(core_path, header=header, **cadence)
        self.truth = TruthRecorder(truth_path, header=truth_header(header), **cadence)
        self._file: TextIO | None = open(path, "w", encoding="utf-8")
        self._write(header)

    def _write(self, record: dict[str, Any]) -> None:
        if self._file is None:
            return
        self._file.write(json.dumps(record, ensure_ascii=False, default=str))
        self._file.write("\n")

    def _write_batch(self, phase: str, core: list[dict[str, Any]], truth: list[dict[str, Any]],
                     events: list[dict[str, Any]] | None = None) -> None:
        if self._file is None or not (core or truth):
            return
        for record in merge_batch(phase, self.core.tick, core, truth, events=events):
            self._write(record)

    def __call__(self, step) -> None:
        # each part from its side's part of the result (phase 0-6c5f; a result built by hand: the whole)
        core = self.core(step.core if getattr(step, "core", None) is not None else step)
        truth = self.truth(step.truth if getattr(step, "truth", None) is not None else step)
        # the events in the engine's order (recording.merge puts the parts' events in id order)
        queues = {CORE: iter(core), TRUTH: iter(truth)}
        events = [next(queues[event_origin(e)]) for e in step.events if callable(getattr(e, "to_record", None))]
        self._write_batch("step", core, truth, events=events)

    def checkpoint_due(self, time: float) -> bool:
        """Whether a checkpoint is recorded at `time` (both parts keep the same cadence)."""
        return self.core.checkpoint_due(time)

    def maybe_checkpoint(self, engine) -> None:
        """
        Full world snapshot (aircraft state incl. targets / modes and
        the operational state) every checkpoint_interval_s: each part from
        its side's engine (phase 0-6c5e).
        """

        truth = self.truth.maybe_checkpoint(engine.simulator)
        self._write_batch("checkpoint", self.core.maybe_checkpoint(engine.core), truth)

    def note(self, kind: str, time: float, **data: Any) -> None:
        """
        Record a console/session annotation (e.g. AI toggled).
        """

        self._write_batch("note", self.core.note(kind, time, **data), [])

    def close(self, result: Any | None = None) -> None:
        if self._file is None:
            return
        self._write_batch("footer", self.core.close(result), self.truth.close(result))
        self._file.close()
        self._file = None


class TruthPartRecorder:
    """
    The simulator's part of a session whose core runs in a process of its own (phase 0-6c6f, user decision "코어가
    자기 부분을 씀"): the truth part at `<stem>.truth.ndjson` beside the session log `path` it stands for, with the
    console's notes; the core writes the core part under the same name (python -m corehost) and recording.merge
    joins the two into the log. Its header is the one the session announced (SessionInfo.record_json).
    """

    def __init__(self, path: str, *, header: dict[str, Any]) -> None:
        self.path = path
        self.header = header
        cadence = _cadence(header)
        self.radar_interval_s = cadence["radar_interval_s"]
        self.checkpoint_interval_s = cadence["checkpoint_interval_s"]
        self.part_path = part_paths(path)[1]
        self.truth = TruthRecorder(self.part_path, header=truth_header(header), **cadence)

    def __call__(self, step) -> None:
        self.truth(step.truth if getattr(step, "truth", None) is not None else step)

    def checkpoint_due(self, time: float) -> bool:
        """Whether a checkpoint is recorded at `time` (the core's part keeps the same cadence)."""
        return self.truth.checkpoint_due(time)

    def maybe_checkpoint(self, engine) -> None:
        """The checkpoint of the simulator's engine (the core's part takes its own, in its process)."""
        self.truth.maybe_checkpoint(engine.simulator)

    def note(self, kind: str, time: float, **data: Any) -> None:
        """A console / session annotation: in this part, as the core's process does not see the console's notes."""
        self.truth.note(kind, time, **data)

    def close(self, result: Any | None = None) -> None:
        self.truth.close(result)


def checkpoint_record(engine) -> dict[str, Any]:
    """
    A full checkpoint record (both parts), e.g. to compare a replay with
    its log: both relationship graphs brought up to this tick first, as
    at a recorded checkpoint (SimulationEngine.refresh_relationships).
    """
    engine.refresh_relationships()
    truth = truth_checkpoint(engine.simulator)
    return merge_checkpoint(core_checkpoint(engine.core), truth)
