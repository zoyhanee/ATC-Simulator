"""
Golden-output regression check for the phase-0 refactor
(docs/architecture/21_phase0_engine_split.md).

The simulation is deterministic: the same scenario, seed and inputs give
the same session log, record for record. `record` re-runs a fixed set of
sessions with the current code and writes their logs; `compare` checks
that two such sets are identical (only the header's wall-clock
created_utc and the date stamp of a generated day plan are ignored, and random aircraft ids of the legacy demo
scenarios are compared by order of first appearance). Stricter than
`replay --verify`, which allows position tolerances and does not compare
events one by one.

    python -m tools.golden_check record /tmp/golden_before          # before a change
    python -m tools.golden_check record /tmp/golden_after           # after it
    python -m tools.golden_check compare /tmp/golden_before /tmp/golden_after

`record` appends each finished case to manifest.jsonl; if it is
interrupted, the same command resumes with the cases still missing.

Cases: every log under logs/ re-simulated from its recorded inputs
(replay), plus headless rule-based runs (every WAO position with
encounters, a SURGE run, an open-loop run, the fixed WAO1 script).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

IGNORED_HEADER_KEYS = {"created_utc"}

HEADLESS_CASES = [
    *({"name": f"headless_{p}_HARD_enc_s1", "position": p, "difficulty": "HARD", "seed": 1,
       "duration": 60.0, "encounters": True} for p in ("WAO1", "WAO2", "WAO3", "WAO5", "WAO6")),
    {"name": "headless_WAO1_SURGE_s2", "position": "WAO1", "difficulty": "SURGE", "seed": 2, "duration": 90.0},
    {"name": "headless_WAO6_SURGE_open_s3", "position": "WAO6", "difficulty": "SURGE", "seed": 3, "duration": 60.0,
     "no_separation": True},
    {"name": "headless_script_s7", "script": True, "seed": 7},
    # afternoon: KT-1 VFR returns through WAO6 to Sacheon approach (transit hand-offs, landing)
    {"name": "headless_WAO6_HARD_pm_s1", "position": "WAO6", "difficulty": "HARD", "seed": 1, "start": "15:00",
     "duration": 120.0},
]


def _replay_case(log: str, out: str) -> dict:
    from recording.session_recorder import SessionRecorder
    from replay.replay_session import ReplaySession

    session = ReplaySession(log)
    engine = session.build_engine()
    header = session.header
    engine.recorder = SessionRecorder(
        out, scenario=session.scenario_name, seed=header.get("seed"), position=header.get("position"),
        controller=f"REPLAY:{header.get('controller')}", metadata=header.get("metadata"),
    )
    while not engine.is_finished():
        session.step()
    engine.recorder.close(engine.result())
    return {"sim_time": engine.time}


def _headless_case(case: dict, out: str) -> dict:
    from tools.run_headless import run

    args = argparse.Namespace(
        position=case.get("position", "WAO1"), difficulty=case.get("difficulty", "NORMAL"),
        start=case.get("start", "09:00"),
        duration=case.get("duration", 60.0), script=case.get("script", False), plan=None, observation="RADAR_NET",
        civil=None, civil_start=0.0, no_separation=case.get("no_separation", False),
        encounters=case.get("encounters", False), scoring=False,
    )
    result = run(args, case["seed"], out, verbose=False)
    return {"success": result.success}


def _run_case(case: dict, out_dir: str) -> dict:
    out = os.path.join(out_dir, case["name"] + ".jsonl")
    part = out + ".part"
    start = time.perf_counter()
    try:
        info = _replay_case(case["log"], part) if "log" in case else _headless_case(case, part)
        os.replace(part, out)
        status = {"status": "ok", **info}
    except Exception as exc:  # recorded, compared like any other outcome
        status = {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                  "trace": traceback.format_exc(limit=3)}
    status["seconds"] = round(time.perf_counter() - start, 1)
    return {"name": case["name"], **status}


def cases(logs_dir: str) -> list[dict]:
    """Every case, the longest first (log size; headless runs last)."""
    found = sorted(Path(logs_dir).rglob("*.jsonl"), key=lambda p: (-p.stat().st_size, str(p)))
    replays = [{"name": "replay_" + str(p.relative_to(logs_dir)).replace(os.sep, "__")[:-6], "log": str(p)}
               for p in found]
    return replays + HEADLESS_CASES


def manifest(out_dir: str) -> dict[str, dict]:
    """Finished cases: manifest.jsonl (one line per case, appended as they finish)."""
    entries = {}
    path = Path(out_dir, "manifest.jsonl")
    if path.exists():
        for line in path.read_text().splitlines():
            if line.strip():
                entry = json.loads(line)
                entries[entry["name"]] = entry
    return entries


def record(out_dir: str, logs_dir: str, workers: int) -> None:
    """
    Run every case not finished yet. Finished cases are appended to
    manifest.jsonl at once, so an interrupted run resumes where it stopped
    (run the same command again).
    """

    os.makedirs(out_dir, exist_ok=True)
    done = manifest(out_dir)
    todo = [c for c in cases(logs_dir) if c["name"] not in done]
    print(f"{len(done)} cases already recorded, {len(todo)} to run", flush=True)
    with ProcessPoolExecutor(max_workers=workers) as pool, Path(out_dir, "manifest.jsonl").open("a") as log:
        futures = [pool.submit(_run_case, case, out_dir) for case in todo]
        for future in as_completed(futures):
            r = future.result()
            log.write(json.dumps(r) + "\n")
            log.flush()
            print(f"{r['status']:5s} {r['seconds']:7.1f}s {r['name']}" + (f"  {r['error']}" if r.get("error") else ""),
                  flush=True)
    results = manifest(out_dir)
    ok = sum(r["status"] == "ok" for r in results.values())
    print(f"{ok}/{len(results)} cases ran ({len(cases(logs_dir))} defined), logs in {out_dir}")


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _canonical_ids(line: str, ids: dict) -> str:
    """
    The legacy demo scenarios (ARRIVAL / CONFLICT) give aircraft random
    uuid4 ids and derive the callsign from the id's first 8 hex digits, so
    their logs differ run to run. Replace every id (and its 8-digit
    callsign) by its order of first appearance in the file.
    """

    for uid in _UUID.findall(line):
        if uid not in ids:
            ids[uid] = f"ID{len(ids)}"
    for uid, token in ids.items():
        if uid in line:
            line = line.replace(uid, token)
        short = f'"{uid[:8]}"'
        if short in line:
            line = line.replace(short, f'"{token}"')
    return line


def _records(path: Path):
    ids: dict = {}
    with path.open() as f:
        for n, line in enumerate(f, 1):
            rec = json.loads(_canonical_ids(line, ids))
            if rec.get("type") == "header":
                rec = {k: v for k, v in rec.items() if k not in IGNORED_HEADER_KEYS}
                # a generated day plan is stamped with the day it was made
                plan = ((rec.get("metadata") or {}).get("session") or {}).get("day_plan")
                if isinstance(plan, dict):
                    plan.pop("date", None)
            yield n, rec


def _first_difference(a: Path, b: Path) -> str | None:
    ia, ib = _records(a), _records(b)
    while True:
        ra, rb = next(ia, None), next(ib, None)
        if ra is None and rb is None:
            return None
        if ra is None or rb is None:
            return f"length differs at line {(ra or rb)[0]}"
        if ra[1] != rb[1]:
            rec_a, rec_b = ra[1], rb[1]
            keys = sorted(k for k in set(rec_a) | set(rec_b) if rec_a.get(k) != rec_b.get(k))
            return (f"line {ra[0]} ({rec_a.get('type')} t={rec_a.get('time')}): keys {keys[:6]}; "
                    f"{json.dumps({k: rec_a.get(k) for k in keys[:2]})[:300]} != "
                    f"{json.dumps({k: rec_b.get(k) for k in keys[:2]})[:300]}")


def _load_manifest(out_dir: str) -> dict[str, dict]:
    old = Path(out_dir, "manifest.json")          # first format: one JSON list
    if old.exists() and not Path(out_dir, "manifest.jsonl").exists():
        return {r["name"]: r for r in json.loads(old.read_text())}
    return manifest(out_dir)


def compare(dir_a: str, dir_b: str) -> int:
    man_a = _load_manifest(dir_a)
    man_b = _load_manifest(dir_b)
    same, differ = 0, 0
    for name in sorted(set(man_a) | set(man_b)):
        a, b = man_a.get(name), man_b.get(name)
        if a is None or b is None:
            differ += 1
            print(f"DIFF {name}: only in {'B' if a is None else 'A'}")
            continue
        if a["status"] != b["status"] or (a["status"] == "error" and a["error"] != b["error"]):
            differ += 1
            print(f"DIFF {name}: status {a['status']} ({a.get('error', '')}) vs {b['status']} ({b.get('error', '')})")
            continue
        if a["status"] == "error":
            same += 1
            continue
        diff = _first_difference(Path(dir_a, name + ".jsonl"), Path(dir_b, name + ".jsonl"))
        if diff is None:
            same += 1
        else:
            differ += 1
            print(f"DIFF {name}: {diff}")
    print(f"identical {same}, different {differ}")
    return 1 if differ else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    rec = sub.add_parser("record")
    rec.add_argument("out_dir")
    rec.add_argument("--logs", default="logs")
    rec.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    rec.add_argument("--bus", choices=("inproc", "dds"), default="inproc",
                     help="message bus of the engines (dds: Cyclone DDS, one partition per case)")
    cmp_ = sub.add_parser("compare")
    cmp_.add_argument("dir_a")
    cmp_.add_argument("dir_b")
    args = parser.parse_args()
    if args.cmd == "record":
        os.environ["ATC_BUS"] = args.bus
        record(args.out_dir, args.logs, args.workers)
    else:
        sys.exit(compare(args.dir_a, args.dir_b))


if __name__ == "__main__":
    main()
