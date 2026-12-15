"""
Join the core and truth parts of a session (recording.parts, phase
0-6a) into one session log (schema 1.5), tick by tick.

    python -m recording.merge CORE.ndjson TRUTH.ndjson -o session.jsonl
    python -m recording.merge CORE.ndjson TRUTH.ndjson --check session.jsonl
    python -m recording.merge CORE.ndjson TRUTH.ndjson -o session.jsonl --partial   # killed session

Within a tick: the events of both parts in id order, then the radar
record (each track: the simulator's aircraft with what the core saw and
knew of it), then the catalog and the checkpoint (its relationships:
both parts' in key order); a console note
follows the tick it was made after. The header is the core part's, the
footer the truth part's. A radar record or checkpoint found in only one
part is an error (both parts keep the same cadence). The parts are
written to disk at every checkpoint, so the parts of a killed session
merge (--partial) up to the last checkpoint both parts have.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterable, Iterator
from itertools import pairwise
from typing import Any

from recording.parts import CORE, KINEMATICS, PART_FORMAT, TRUTH


class MergeError(ValueError):
    pass


# ----------------------------------------------------------------------
# records
# ----------------------------------------------------------------------

def merge_track(truth: dict[str, Any], core: dict[str, Any]) -> dict[str, Any]:
    track_id = truth["id"]
    track = {
        "id": track_id,
        "src": truth.get("src", "SIM"),
        "seen": core.get("seen"),
        "callsign": truth.get("callsign", track_id[:8]),
        "category": truth.get("category"),
        "type": truth.get("type"),
        **{key: truth[key] for key in KINEMATICS},
        "owner": core.get("owner"),
        "offered_to": core.get("offered_to"),
        "nav_mode": truth.get("nav_mode"),
        "assigned_moa": core.get("assigned_moa"),
        # an aircraft the core neither sees nor holds: unidentified, as its data block would read
        "identity": core.get("identity", "U"),
        "destination": truth.get("destination"),
        "planned_moa": core.get("planned_moa"),
    }
    if "rpt_age_s" in truth:
        track["hex"] = truth.get("hex")
        track["rpt_age_s"] = truth["rpt_age_s"]
    return track


def merge_radar(core: dict[str, Any], truth: dict[str, Any]) -> dict[str, Any]:
    """One radar record: the simulator's aircraft, each with the core's track and flight data."""
    if core["tick"] != truth["tick"]:
        raise MergeError(f"radar of tick {core['tick']} (core) and {truth['tick']} (truth)")
    core_tracks = {t["id"]: t for t in core["tracks"]}
    names = dict(truth.get("callsigns") or {})
    names.update((t["id"], t.get("callsign")) for t in truth["tracks"])
    alerts = []
    for alert in core["alerts"]:
        # the pair as the simulator calls it (the record's callsigns)
        pair = [names.get(i) for i in alert["ids"]]
        alerts.append({"ids": alert["ids"], "pair": pair, "time_to_los_s": alert["time_to_los_s"],
                       "cpa_nm": alert["cpa_nm"]})
    return {
        "type": "radar",
        "tick": core["tick"],
        "time": core["time"],
        "score": truth.get("score"),
        "tracks": [merge_track(t, core_tracks.get(t["id"], {})) for t in truth["tracks"]],
        "moas": core["moas"],
        "alerts": alerts,
    }


def merge_checkpoint(core: dict[str, Any], truth: dict[str, Any]) -> dict[str, Any]:
    if core["tick"] != truth["tick"]:
        raise MergeError(f"checkpoint of tick {core['tick']} (core) and {truth['tick']} (truth)")
    return {
        "type": "checkpoint",
        "tick": core["tick"],
        "time": core["time"],
        "aircraft": truth["aircraft"],
        "operations": core["operations"],
        "flights": core["flights"],
        "relationships": merge_relationships(core["relationships"], truth.get("relationships", [])),
    }


def merge_relationships(core: list[dict[str, Any]], truth: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    The core's and the simulated world's relationships (T18) in key
    order, as one graph records them. Their keys never overlap.
    """

    def key(record):
        return record["s"], record["p"], record["o"]

    merged = sorted([*core, *truth], key=key)
    for a, b in pairwise(merged):
        if key(a) == key(b):
            raise MergeError(f"relationship {key(a)} in both parts")
    return merged


def _event_order(record: dict[str, Any]) -> tuple[int, int]:
    tick, _, n = str(record.get("id", "")).partition(".")
    try:
        return int(tick), int(n)
    except ValueError:
        return record.get("tick", 0), 0


def _split(records: list[dict[str, Any]], tick: int) -> tuple[list, dict | None, dict | None, dict | None]:
    events, radar, checkpoint, catalog = [], None, None, None
    for record in records:
        kind = record.get("type")
        if kind == "radar":
            radar = record
        elif kind == "checkpoint":
            checkpoint = record
        elif kind == "catalog":
            catalog = record
        else:
            events.append(record)         # events (and any other record an event writes)
    return events, radar, checkpoint, catalog


def merge_batch(phase: str, tick: int, core: list[dict[str, Any]], truth: list[dict[str, Any]],
                events: list[dict[str, Any]] | None = None) -> list[dict]:
    """
    The log records of one batch of both parts (same phase and tick).
    The events of both parts go in id order, unless `events` gives them
    in the order they were made (SessionRecorder: the engine's order).
    """
    if phase in ("note", "footer"):
        return [*core, *truth]
    core_events, core_radar, core_checkpoint, catalog = _split(core, tick)
    truth_events, truth_radar, truth_checkpoint, truth_catalog = _split(truth, tick)
    if truth_catalog is not None:
        raise MergeError(f"catalog in the truth part (tick {tick})")
    out = list(events) if events is not None else sorted([*core_events, *truth_events], key=_event_order)
    if (core_radar is None) != (truth_radar is None):
        raise MergeError(f"radar of tick {tick} only in the {CORE if truth_radar is None else TRUTH} part")
    if core_radar is not None:
        out.append(merge_radar(core_radar, truth_radar))
    if catalog is not None:
        out.append(catalog)
    if (core_checkpoint is None) != (truth_checkpoint is None):
        raise MergeError(f"checkpoint of tick {tick} only in the {CORE if truth_checkpoint is None else TRUTH} part")
    if core_checkpoint is not None:
        out.append(merge_checkpoint(core_checkpoint, truth_checkpoint))
    return out


# ----------------------------------------------------------------------
# part files
# ----------------------------------------------------------------------

_RANK = {"step": 0, "checkpoint": 1, "note": 2, "footer": 3}


def _values(lines: Iterable[str], expected: str) -> list[dict[str, Any]]:
    """JSON lines; a cut last line (a session that was killed) is left out."""
    text = [line for line in lines if line.strip()]
    values = []
    for n, line in enumerate(text, 1):
        try:
            values.append(json.loads(line))
        except json.JSONDecodeError as exc:
            if n == len(text) and n > 1:
                break
            raise MergeError(f"{expected} part line {n}: {exc}") from exc
    return values


def read_part(lines: Iterable[str], expected: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    values = _values(lines, expected)
    first = values[0] if values else None
    if not isinstance(first, dict) or first.get("part") != expected:
        raise MergeError(f"not a {expected} part")
    if first.get("format") != PART_FORMAT:
        raise MergeError(f"{expected} part format {first.get('format')}, expected {PART_FORMAT}")
    batches = values[1:]
    last = (-1, -1)
    for batch in batches:
        if not isinstance(batch, dict) or not {"tick", "records"} <= set(batch):
            raise MergeError(f"a {expected} part line is not a batch")
        if batch.get("phase") not in _RANK:
            raise MergeError(f"unknown phase {batch.get('phase')!r} in the {expected} part")
        order = (batch["tick"], _RANK[batch["phase"]])
        if order < last:
            raise MergeError(f"{expected} part goes back to tick {batch['tick']}")
        last = order
    return first["header"], batches


def _complete(batches: list[dict[str, Any]], tick: int) -> list[dict[str, Any]]:
    return [b for b in batches if b["phase"] != "footer" and b["tick"] <= tick]


def merge_parts(core_lines: Iterable[str], truth_lines: Iterable[str], *,
                partial: bool = False) -> Iterator[dict[str, Any]]:
    """
    The session log records of a core part and a truth part. partial:
    the parts of a session that did not end (killed): merged up to the
    last tick both parts finished, a checkpoint at most behind.
    """
    header, core = read_part(core_lines, CORE)
    truth_header, truth = read_part(truth_lines, TRUTH)
    for key, value in truth_header.items():
        if header.get(key) != value:
            raise MergeError(f"parts of different sessions ({key}: {header.get(key)!r} / {value!r})")
    if partial and not any(b["phase"] == "footer" for b in truth):
        ends = [max((b["tick"] for b in batches if b["phase"] == "checkpoint"), default=-1)
                for batches in (core, truth)]
        core, truth = _complete(core, min(ends)), _complete(truth, min(ends))
    yield header

    def key(batch: dict[str, Any]) -> tuple[int, int]:
        rank = _RANK[batch["phase"]]
        return (1 << 62, rank) if batch["phase"] == "footer" else (batch["tick"], rank)

    i = j = 0
    while i < len(core) or j < len(truth):
        a = core[i] if i < len(core) else None
        b = truth[j] if j < len(truth) else None
        ka = key(a) if a is not None else None
        kb = key(b) if b is not None else None
        if kb is None or (ka is not None and ka < kb):
            yield from merge_batch(a["phase"], a["tick"], a["records"], [])
            i += 1
        elif ka is None or kb < ka:
            yield from merge_batch(b["phase"], b["tick"], [], b["records"])
            j += 1
        else:
            yield from merge_batch(a["phase"], a["tick"], a["records"], b["records"])
            i += 1
            j += 1


def merge_files(core_path: str, truth_path: str, out_path: str, *, partial: bool = False) -> int:
    """Write the merged log (all or nothing: written beside it, then renamed)."""
    count = 0
    temporary = f"{out_path}.merging"
    try:
        with open(core_path, encoding="utf-8") as core, open(truth_path, encoding="utf-8") as truth, \
                open(temporary, "w", encoding="utf-8") as out:
            for record in merge_parts(core, truth, partial=partial):
                out.write(json.dumps(record, ensure_ascii=False, default=str))
                out.write("\n")
                count += 1
        os.replace(temporary, out_path)
    finally:
        if os.path.exists(temporary):
            os.remove(temporary)
    return count


def first_difference(core_path: str, truth_path: str, log_path: str) -> str | None:
    """Where the merged parts differ from a session log (None: same, record for record)."""
    with open(core_path, encoding="utf-8") as core, open(truth_path, encoding="utf-8") as truth, \
            open(log_path, encoding="utf-8") as log:
        merged = merge_parts(core, truth)
        for n, line in enumerate(log, 1):
            record = next(merged, None)
            if record is None:
                return f"merged parts end before line {n}"
            if record != json.loads(line):
                return f"line {n} ({record.get('type')} tick {record.get('tick')})"
        if next(merged, None) is not None:
            return "merged parts are longer than the log"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m recording.merge", description=__doc__.split("\n\n")[0])
    parser.add_argument("core", help="core part (.core.ndjson)")
    parser.add_argument("truth", help="truth part (.truth.ndjson)")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("-o", "--out", help="session log to write (.jsonl)")
    target.add_argument("--check", metavar="LOG", help="compare the merged parts with this session log")
    parser.add_argument("--partial", action="store_true",
                        help="parts of a session that did not end: merge up to the last checkpoint both have")
    args = parser.parse_args(argv)
    try:
        if args.out:
            count = merge_files(args.core, args.truth, args.out, partial=args.partial)
            print(f"{count} records -> {args.out}")
            return 0
        diff = first_difference(args.core, args.truth, args.check)
    except (MergeError, OSError) as exc:
        print(f"cannot merge: {exc}", file=sys.stderr)
        return 2
    print("identical" if diff is None else f"different: {diff}")
    return 0 if diff is None else 1


if __name__ == "__main__":
    sys.exit(main())
