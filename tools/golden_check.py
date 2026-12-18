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
    python -m tools.golden_check compare --tolerant /tmp/golden_before /tmp/golden_after
    python -m tools.golden_check metrics /tmp/golden_before /tmp/golden_after

`compare --tolerant` is the comparison rule of the reform
(docs/architecture/20_system_reform.md section 7, phase 0-6c1): the
events must match exactly (kind, source, target, cause, order, tick and
their non-numeric data), measured numbers (positions, levels, headings,
speeds, distances, ages) may differ within a tolerance per field
(NUMERIC_TOLERANCES; clock times are exact), and the cases
named in tools/golden_borderline.json, whose outcome turns on a
threshold, are listed apart (BORDERLINE) instead of failing. Event ids
are compared by their order of appearance, so a process split may
number them by origin.

`metrics` compares what a change that is meant to alter the results
(phase 0-3d) did to them, case by case: counts per event kind, losses
of separation (count, seconds), STCA alerts and their warning time
before each loss, and the outcome of the AI's separation actions.

`record` appends each finished case to manifest.jsonl; if it is
interrupted, the same command resumes with the cases still missing.

Cases: every log under logs/ re-simulated from its recorded inputs
(replay), plus headless rule-based runs (every WAO position with
encounters, a SURGE run, an open-loop run, the fixed WAO1 script, an
afternoon run, a run with synthetic civil ADS-B traffic).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import tempfile
import time
import traceback
from collections import Counter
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
    # civil ADS-B traffic (tools.synthetic_adsb): the live-traffic path without the recorded logs
    {"name": "headless_WAO1_HARD_adsb_s1", "position": "WAO1", "difficulty": "HARD", "seed": 1, "duration": 40.0,
     "synthetic_adsb": True},
]


def _replay_case(log: str, out: str) -> dict:
    from recording.session_recorder import SessionRecorder
    from replay.replay_session import ReplaySession

    session = ReplaySession(log)
    engine = session.build_engine(recorded=True)
    header = session.header
    engine.recorder = SessionRecorder(
        out, scenario=session.scenario_name, seed=header.get("seed"), position=header.get("position"),
        controller=f"REPLAY:{header.get('controller')}", metadata=header.get("metadata"), parts=True,
    )
    while not engine.is_finished():
        session.step()
    engine.recorder.close(engine.result())
    return {"sim_time": engine.time}


def _headless_case(case: dict, out: str) -> dict:
    from tools.run_headless import run

    civil = None
    if case.get("synthetic_adsb"):
        civil = _synthetic_adsb(case.get("duration", 60.0), case["seed"])
    args = argparse.Namespace(
        position=case.get("position", "WAO1"), difficulty=case.get("difficulty", "NORMAL"),
        start=case.get("start", "09:00"),
        duration=case.get("duration", 60.0), script=case.get("script", False), plan=None,
        civil=civil, civil_start=0.0, no_separation=case.get("no_separation", False),
        encounters=case.get("encounters", False), scoring=False, parts=True,
    )
    result = run(args, case["seed"], out, verbose=False)
    return {"success": result.success}


def _synthetic_adsb(minutes: float, seed: int) -> str:
    """The synthetic ADS-B recording, at a fixed path (the session header records the path)."""
    from tools.synthetic_adsb import write

    path = os.path.join(tempfile.gettempdir(), f"atc_golden_synthetic_adsb_{minutes:g}min_s{seed}.jsonl")
    part = f"{path}.{os.getpid()}"
    write(part, minutes=minutes, seed=seed)
    os.replace(part, path)
    return path


def _run_case(case: dict, out_dir: str) -> dict:
    out = os.path.join(out_dir, case["name"] + ".jsonl")
    part = out + ".part"
    start = time.perf_counter()
    try:
        info = _replay_case(case["log"], part) if "log" in case else _headless_case(case, part)
        info["parts"] = _check_parts(part, out)
        os.replace(part, out)
        status = {"status": "ok", **info}
    except Exception as exc:  # recorded, compared like any other outcome
        status = {"status": "error", "error": f"{type(exc).__name__}: {exc}",
                  "trace": traceback.format_exc(limit=3)}
        _remove_parts(part)
    status["seconds"] = round(time.perf_counter() - start, 1)
    return {"name": case["name"], **status}


def _check_parts(log: str, out: str) -> str:
    """
    The core and truth parts (phase 0-6a) merged back: the same log,
    record for record? Identical parts are removed; others are kept
    beside the case's log (`out`) to look at.
    """
    from recording.merge import MergeError, first_difference
    from recording.parts import part_paths

    paths = part_paths(log)
    try:
        diff = first_difference(*paths, log)
    except MergeError as exc:
        diff = f"merge error: {exc}"
    for path, kept in zip(paths, part_paths(out), strict=True):
        if diff is None:
            os.remove(path)
        else:
            os.replace(path, kept)
    return "identical" if diff is None else f"different: {diff}"


def _remove_parts(log: str) -> None:
    from recording.parts import part_paths

    for path in part_paths(log):
        if os.path.exists(path):
            os.remove(path)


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
            print(f"{r['status']:5s} {r['seconds']:7.1f}s {r['name']}" + (f"  {r['error']}" if r.get("error") else "")
                  + (f"  parts {r['parts']}" if r.get("parts", "identical") != "identical" else ""), flush=True)
    results = manifest(out_dir)
    ok = sum(r["status"] == "ok" for r in results.values())
    parts = sum(r.get("parts") == "identical" for r in results.values())
    print(f"{ok}/{len(results)} cases ran ({len(cases(logs_dir))} defined), logs in {out_dir}; "
          f"core + truth parts merged to the same log: {parts}/{ok}")


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _canonical_ids(line: str, ids: dict) -> str:
    """
    Aircraft get random uuid4 ids; the retired demo scenarios (ARRIVAL /
    CONFLICT, phase 0-3e) also derived the callsign from the id's first 8
    hex digits, so their logs differed run to run. Replace every id (and its 8-digit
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


def compare(dir_a: str, dir_b: str, tolerant: bool = False) -> int:
    man_a = _load_manifest(dir_a)
    man_b = _load_manifest(dir_b)
    difference = _tolerant_difference if tolerant else _first_difference
    borderline = _borderline() if tolerant else {}
    same, differ, near = 0, 0, 0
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
        diff = difference(Path(dir_a, name + ".jsonl"), Path(dir_b, name + ".jsonl"))
        if diff is None and b.get("parts", "identical") != "identical":
            diff = f"core + truth parts merged: {b['parts']}"      # phase 0-6a (B's own logs)
        if diff is None:
            same += 1
        elif name in borderline:
            near += 1
            print(f"BORDERLINE {name} ({borderline[name]}): {diff}")
        else:
            differ += 1
            print(f"DIFF {name}: {diff}")
    if tolerant:
        print(f"match {same}, borderline {near}, different {differ}")
    else:
        print(f"identical {same}, different {differ}")
    return 1 if differ else 0


# --tolerant: the largest difference of a number per field name, one and a half steps of the log's rounding
# (recording.parts: positions 5 decimals, headings / speeds / fuel / ages 0.1, distances 0.01, levels and
# times to loss of separation whole); other numbers must be equal within DEFAULT_TOLERANCE (relative to
# their size), whole numbers and other values exactly. Clock times (`time`, release times) are exact.
NUMERIC_TOLERANCES = {
    "lat": 1.5e-5, "lon": 1.5e-5,                                              # about 1.5 m
    "alt_ft": 1.5, "target_alt": 1.5, "cfl_ft": 1.5, "altitude_ft": 1.5, "target_altitude": 1.5,
    "other_level_ft": 1.5, "vertical_ft": 1.5,
    "hdg": 0.15, "heading": 0.15, "target_hdg": 0.15, "sel_hdg": 0.15, "target_heading": 0.15,
    "gs_kt": 0.15, "target_spd": 0.15, "speed": 0.15, "speed_kt": 0.15,
    "vs_fpm": 1.5,
    "fuel_min": 0.15,
    "distance_nm": 0.015, "cpa_nm": 0.015, "horizontal_nm": 0.015, "range_nm": 0.015,
    "time_to_los_s": 1.5, "age_s": 0.15, "rpt_age_s": 0.15,
}
ANGLES = frozenset({"hdg", "heading", "target_hdg", "sel_hdg", "target_heading"})     # 359.9 and 0.0 are 0.1 apart
DEFAULT_TOLERANCE = 1e-9
BORDERLINE_FILE = Path(__file__).with_name("golden_borderline.json")
_EVENT_REF_KEYS = ("id", "cause", "superseded_by")


def _numbers_close(key: str, a, b) -> bool:
    tolerance = NUMERIC_TOLERANCES.get(key)
    if tolerance is None:
        if isinstance(a, int) and isinstance(b, int):
            return a == b
        tolerance = 0.0
    difference = abs(a - b)
    if key in ANGLES:
        difference = min(difference, abs(360.0 - difference))
    return difference <= tolerance + DEFAULT_TOLERANCE * max(1.0, abs(a), abs(b))


def _value_difference(a, b, path: str = "", key: str = "") -> str | None:
    """The first place where `a` and `b` differ beyond the tolerances (None: they match)."""
    if isinstance(a, bool) or isinstance(b, bool):
        return None if type(a) is type(b) and a == b else f"{path}: {a} != {b}"
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return None if _numbers_close(key, a, b) else f"{path}: {a} != {b}"
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return f"{path}: keys {sorted(set(a) ^ set(b))[:6]}"
        for k in a:
            diff = _value_difference(a[k], b[k], f"{path}.{k}" if path else k, k)
            if diff is not None:
                return diff
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return f"{path}: {len(a)} != {len(b)} items"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            diff = _value_difference(x, y, f"{path}[{i}]", key)
            if diff is not None:
                return diff
        return None
    return None if a == b else f"{path}: {json.dumps(a)[:120]} != {json.dumps(b)[:120]}"


def _event_refs(path: Path) -> dict[str, str]:
    """Event id -> its order of appearance in the log ("E<n>")."""
    refs = {}
    for _n, rec in _records(path):
        if rec.get("type") == "event" and rec.get("id") is not None:
            refs.setdefault(rec["id"], f"E{len(refs)}")
    return refs


def _by_order(rec: dict, refs: dict[str, str]) -> dict:
    """An event with the event ids it names replaced by their order of appearance."""
    rec = dict(rec)
    for key in _EVENT_REF_KEYS:
        if isinstance(rec.get(key), str):
            rec[key] = refs.get(rec[key], rec[key])
    data = rec.get("data")
    if isinstance(data, dict) and any(isinstance(data.get(k), str) for k in _EVENT_REF_KEYS):
        rec["data"] = {k: (refs.get(v, v) if k in _EVENT_REF_KEYS and isinstance(v, str) else v)
                       for k, v in data.items()}
    return rec


def _tolerant_difference(a: Path, b: Path) -> str | None:
    """`_first_difference` with the reform's rule: events exactly (ids by order), numbers within tolerances."""
    refs_a, refs_b = _event_refs(a), _event_refs(b)
    ia, ib = _records(a), _records(b)
    while True:
        ra, rb = next(ia, None), next(ib, None)
        if ra is None and rb is None:
            return None
        if ra is None or rb is None:
            return f"length differs at line {(ra or rb)[0]}"
        rec_a, rec_b = ra[1], rb[1]
        what_a, what_b = (r.get("kind") or r.get("type") for r in (rec_a, rec_b))
        if what_a != what_b:
            return f"line {ra[0]} (t={rec_a.get('time')}): {what_a} != {what_b} (t={rec_b.get('time')})"
        if rec_a.get("type") == "event":
            rec_a, rec_b = _by_order(rec_a, refs_a), _by_order(rec_b, refs_b)
        diff = _value_difference(rec_a, rec_b)
        if diff is not None:
            return f"line {ra[0]} ({what_a} t={rec_a.get('time')}): {diff}"


def _borderline() -> dict[str, str]:
    """Cases whose outcome turns on a threshold: name -> why (tools/golden_borderline.json)."""
    if not BORDERLINE_FILE.exists():
        return {}
    return json.loads(BORDERLINE_FILE.read_text())["cases"]


LEAD_WINDOW_S = 300.0      # an alert counts for a loss / an action for its pair within this long


def _pair(callsigns) -> frozenset:
    return frozenset(callsigns or ())


def case_metrics(path: Path) -> dict:
    """
    Result metrics of one session log:

    * events: count per event kind;
    * los: LOSS_OF_SEPARATION count and seconds until SEPARATION_RESTORED
      (or the end of the log);
    * alerts: CONFLICT_PREDICTED count; alerted_los: losses with an
      alert for the pair in the LEAD_WINDOW_S before; late_alerted_los:
      losses whose pair was alerted only while separation was lost (the
      STCA alerts pairs in loss of separation from 0-3d); unalerted_los:
      neither; lead_s: warning time of each alerted loss (loss time minus
      the pair's first alert in the window); alert_in_los: alerts raised
      while the pair's separation was lost; alert_no_los: other alerts
      not followed by a loss of the pair within LEAD_WINDOW_S;
    * separation: the AI's SEPARATION decisions; separation_los: those
      followed by a loss of the decided pair within LEAD_WINDOW_S.
    """

    kinds: Counter = Counter()
    alerts: list[tuple[float, frozenset]] = []
    losses: list[tuple[float, frozenset]] = []
    intervals: list[tuple[float, float, frozenset]] = []
    open_losses: dict[frozenset, float] = {}
    decisions: list[tuple[float, frozenset]] = []
    end = 0.0
    for _n, rec in _records(path):
        end = max(end, rec.get("time") or 0.0)
        if rec.get("type") != "event":
            continue
        kind, t, data = rec["kind"], rec["time"], rec.get("data") or {}
        kinds[kind] += 1
        if kind == "CONFLICT_PREDICTED":
            alerts.append((t, _pair(data.get("callsigns"))))
        elif kind == "LOSS_OF_SEPARATION":
            pair = _pair(data.get("callsigns"))
            losses.append((t, pair))
            open_losses[pair] = t
        elif kind == "SEPARATION_RESTORED":
            pair = _pair(data.get("callsigns"))
            start = open_losses.pop(pair, None)
            if start is not None:
                intervals.append((start, t, pair))
        elif kind == "DECISION_MADE" and data.get("objective") == "SEPARATION":
            other = (data.get("situation") or {}).get("other")
            decisions.append((t, _pair((data.get("callsign"), other))))
    intervals += [(start, end, pair) for pair, start in open_losses.items()]
    los_seconds = sum(stop - start for start, stop, _pair_ in intervals)

    def in_loss(a: float, pair: frozenset) -> bool:
        return any(p == pair and start < a <= stop for start, stop, p in intervals)

    lead = []
    late = unalerted = 0
    for t, pair in losses:
        before = [a for a, p in alerts if p == pair and t - LEAD_WINDOW_S <= a <= t]
        stop = min((s for b, s, p in intervals if p == pair and b == t), default=end)
        if before:
            lead.append(t - min(before))
        elif any(p == pair and t < a <= stop for a, p in alerts):
            late += 1
        else:
            unalerted += 1
    alert_in_los = sum(1 for a, pair in alerts if in_loss(a, pair))
    alert_no_los = sum(
        1 for a, pair in alerts
        if not in_loss(a, pair) and not any(p == pair and a <= t <= a + LEAD_WINDOW_S for t, p in losses)
    )
    separation_los = sum(1 for d, pair in decisions if any(p == pair and d <= t <= d + LEAD_WINDOW_S for t, p in losses))
    return {
        "events": dict(kinds), "los": len(losses), "los_s": round(los_seconds, 1), "alerts": len(alerts),
        "alerted_los": len(lead), "late_alerted_los": late, "unalerted_los": unalerted, "lead_s": sorted(lead),
        "alert_in_los": alert_in_los, "alert_no_los": alert_no_los,
        "separation": len(decisions), "separation_los": separation_los,
    }


def _lead(values: list) -> str:
    if not values:
        return "-"
    return f"{statistics.median(values):.0f}/{min(values):.0f}"


def metrics(dir_a: str, dir_b: str, as_json: bool = False) -> int:
    """Per-case result metrics of two recorded sets (B against A), and the totals."""

    man_a, man_b = _load_manifest(dir_a), _load_manifest(dir_b)
    rows = {}
    skipped = sorted(set(man_a) ^ set(man_b))
    for name in sorted(set(man_a) & set(man_b)):
        if man_a[name]["status"] != "ok" or man_b[name]["status"] != "ok":
            skipped.append(name)
            continue
        rows[name] = (case_metrics(Path(dir_a, name + ".jsonl")), case_metrics(Path(dir_b, name + ".jsonl")))
    if as_json:
        print(json.dumps({n: {"a": a, "b": b} for n, (a, b) in rows.items()}, indent=1))
        return 0
    fields = (
        "los", "los_s", "alerts", "alerted_los", "late_alerted_los", "unalerted_los", "alert_in_los", "alert_no_los",
        "separation", "separation_los",
    )
    print(f"{'case':38s} " + " ".join(f"{f:>15s}" for f in fields) + f" {'lead med/min s':>16s}")
    total = {f: [0, 0] for f in fields}
    leads: tuple[list, list] = ([], [])
    for name, (a, b) in rows.items():
        cells = []
        for f in fields:
            total[f][0] += a[f]
            total[f][1] += b[f]
            cells.append(f"{a[f]:g}" if a[f] == b[f] else f"{a[f]:g}->{b[f]:g}")
        leads[0].extend(a["lead_s"])
        leads[1].extend(b["lead_s"])
        lead = _lead(a["lead_s"]) if a["lead_s"] == b["lead_s"] else f"{_lead(a['lead_s'])}->{_lead(b['lead_s'])}"
        print(f"{name[:38]:38s} " + " ".join(f"{c:>15s}" for c in cells) + f" {lead:>16s}")
    cells = [f"{round(x, 1):g}" if x == y else f"{round(x, 1):g}->{round(y, 1):g}" for x, y in total.values()]
    lead = _lead(leads[0]) if leads[0] == leads[1] else f"{_lead(leads[0])}->{_lead(leads[1])}"
    print(f"{'TOTAL':38s} " + " ".join(f"{c:>15s}" for c in cells) + f" {lead:>16s}")
    print("\nevent counts that changed (A -> B, summed over the cases):")
    kinds_a: dict = {}
    kinds_b: dict = {}
    for a, b in rows.values():
        for k, v in a["events"].items():
            kinds_a[k] = kinds_a.get(k, 0) + v
        for k, v in b["events"].items():
            kinds_b[k] = kinds_b.get(k, 0) + v
    changed = [k for k in sorted(set(kinds_a) | set(kinds_b)) if kinds_a.get(k, 0) != kinds_b.get(k, 0)]
    for k in changed:
        print(f"  {k:28s} {kinds_a.get(k, 0):6d} -> {kinds_b.get(k, 0):6d}")
    if not changed:
        print("  none")
    if skipped:
        print(f"\nnot compared (missing from one set or not ok): {', '.join(skipped)}")
    return 0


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
    cmp_.add_argument("--tolerant", action="store_true",
                      help="events exactly, numbers within tolerances, borderline cases apart (phase 0-6c1)")
    cmp_.add_argument("dir_a")
    cmp_.add_argument("dir_b")
    met = sub.add_parser("metrics")
    met.add_argument("dir_a")
    met.add_argument("dir_b")
    met.add_argument("--json", action="store_true", help="every metric of every case as JSON")
    args = parser.parse_args()
    if args.cmd == "record":
        os.environ["ATC_BUS"] = args.bus
        record(args.out_dir, args.logs, args.workers)
    elif args.cmd == "metrics":
        sys.exit(metrics(args.dir_a, args.dir_b, args.json))
    else:
        sys.exit(compare(args.dir_a, args.dir_b, args.tolerant))


if __name__ == "__main__":
    main()
