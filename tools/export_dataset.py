"""
Export session logs (and ADS-B collector files) as training tables
(ml.dataset): one file per table per session, plus manifest.json.

    python -m tools.export_dataset logs/batch --out-dir data/dataset
    python -m tools.export_dataset logs/session_WAO1_x.jsonl --tables track_points,decisions
    python -m tools.export_dataset data/adsb --out-dir data/dataset          # collector files

Layout: <out-dir>/<table>/<session>.parquet (.jsonl.gz without pyarrow).
Session logs older than --min-schema (default 1.3) lack the observation
("seen") and cannot always be replayed: only their real ADS-B reports
(adsb_reports) are exported.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from ml.dataset.session_log import SessionLog, schema_tuple
from ml.dataset.tables import SCHEMAS, adsb_reports, decisions, events, track_points
from ml.dataset.writer import parquet_available, write_table

SESSION_TABLES = ("track_points", "adsb_reports", "decisions", "events")


def _inputs(paths: list[str]) -> list[str]:
    files: list[str] = []
    for path in paths:
        if os.path.isdir(path):
            files += sorted(glob.glob(os.path.join(path, "*.jsonl")))
        else:
            files += sorted(glob.glob(path)) or [path]
    return files


def _first_record(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                return json.loads(line)
    return {}


def export_file(path: str, out_dir: str, tables: list[str], replay: bool, min_schema: tuple[int, ...],
                fmt: str = "auto") -> dict | None:
    first = _first_record(path)
    name = os.path.splitext(os.path.basename(path))[0]

    if str(first.get("schema", "")).startswith("adsb-raw/"):
        entry = {"session_id": name, "path": path, "kind": "adsb_collector", "tables": {}}
        if "adsb_reports" in tables:
            rows, info = adsb_reports(path)
            target = write_table(rows, os.path.join(out_dir, "adsb_reports", name), SCHEMAS["adsb_reports"], fmt)
            entry["tables"]["adsb_reports"] = {"rows": len(rows), "file": target, **info}
        return entry

    if first.get("type") != "header":
        print(f"skip {path}: not a session log", file=sys.stderr)
        return None
    log = SessionLog(path)
    if log.schema < min_schema:
        # the raw ADS-B snapshots of an old log are still real reports
        if "adsb_reports" in tables and log.has_live_traffic:
            rows, info = adsb_reports(log)
            target = write_table(rows, os.path.join(out_dir, "adsb_reports", log.session_id),
                                 SCHEMAS["adsb_reports"], fmt)
            return {**log.summary(), "kind": "session_adsb_only",
                    "tables": {"adsb_reports": {"rows": len(rows), "file": target, **info}}}
        print(f"skip {path}: schema {first.get('schema_version')} < {'.'.join(map(str, min_schema))}",
              file=sys.stderr)
        return None

    entry = {**log.summary(), "kind": "session", "tables": {}}
    extractors = {
        "track_points": lambda: track_points(log, replay=replay),
        "adsb_reports": lambda: adsb_reports(log),
        "decisions": lambda: decisions(log),
        "events": lambda: events(log),
    }
    for table in tables:
        rows, info = extractors[table]()
        target = write_table(rows, os.path.join(out_dir, table, log.session_id), SCHEMAS[table], fmt)
        entry["tables"][table] = {"rows": len(rows), "file": target, **info}
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", help="session logs, collector files, directories or globs")
    parser.add_argument("--out-dir", default="data/dataset")
    parser.add_argument("--tables", default=",".join(SESSION_TABLES),
                        help=f"comma separated subset of {','.join(SESSION_TABLES)}")
    parser.add_argument("--no-replay", action="store_true",
                        help="track_points from the log only (no flight-data enrichment)")
    parser.add_argument("--min-schema", default="1.3")
    parser.add_argument("--format", default="auto", choices=["auto", "parquet", "jsonl"])
    args = parser.parse_args(argv)

    tables = [t.strip() for t in args.tables.split(",") if t.strip()]
    unknown = [t for t in tables if t not in SESSION_TABLES]
    if unknown:
        parser.error(f"unknown tables: {unknown}")
    if args.format != "jsonl" and not parquet_available():
        print("pyarrow not installed: writing .jsonl.gz (pip install -r requirements-ml.txt for Parquet)",
              file=sys.stderr)

    manifest_path = os.path.join(args.out_dir, "manifest.json")
    manifest = {}
    if os.path.exists(manifest_path):
        with open(manifest_path, encoding="utf-8") as handle:
            manifest = json.load(handle)

    exported = 0
    for path in _inputs(args.inputs):
        entry = export_file(path, args.out_dir, tables, not args.no_replay, schema_tuple(args.min_schema),
                            args.format)
        if entry is None:
            continue
        manifest[entry["session_id"]] = entry
        exported += 1
        counts = ", ".join(f"{t} {v['rows']}" for t, v in entry["tables"].items())
        tp = entry["tables"].get("track_points") or {}
        replay = ""
        if tp.get("intent_source") == "REPLAY":
            replay = f" | replay max err {tp['replay_max_error_nm']} NM"
        elif tp.get("replay_error"):
            replay = f" | replay failed ({tp['replay_error']}), log only"
        print(f"{entry['session_id']}: {counts}{replay}")

    os.makedirs(args.out_dir, exist_ok=True)
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=1, sort_keys=True, default=str)
    print(f"{exported} file(s) exported -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
