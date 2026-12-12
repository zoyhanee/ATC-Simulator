"""
Evaluate conflict probes around the trainee's own military aircraft
(ml.encounters) on session logs.

    python -m tools.run_headless --position WAO1 --civil data/adsb/adsb_20261212.jsonl --no-separation --seeds 1-5 --out-dir logs/encounters
    python -m tools.eval_conflicts logs/encounters
    python -m tools.eval_conflicts logs/session_WAO6_x.jsonl --lookahead 180

Sessions in which conflicts were resolved (the rule-based agent with
separation, or a human) are evaluated too but flagged: there, a warning
that led to a resolution counts as a false alarm.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import sys

from ml.dataset.session_log import SessionLog
from ml.dataset.tables import track_points
from ml.encounters import SessionGrid, evaluate_session, format_summary, summarize


def _inputs(paths: list[str]) -> list[str]:
    files: list[str] = []
    for path in paths:
        files += sorted(glob.glob(os.path.join(path, "*.jsonl"))) if os.path.isdir(path) else [path]
    return files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="+", help="session logs or directories")
    parser.add_argument("--lookahead", type=float, default=120.0, help="s (the STCA uses 120 s)")
    parser.add_argument("--range", type=float, default=40.0, help="pairs closer than this, NM")
    parser.add_argument("--out", default="data/conflicts/conflict_eval.json")
    args = parser.parse_args(argv)

    results, sessions = [], []
    for path in _inputs(args.inputs):
        log = SessionLog(path)
        if log.schema < (1, 3):
            print(f"skip {path}: schema {log.header.get('schema_version')} < 1.3", file=sys.stderr)
            continue
        agent = (log.header.get("metadata") or {}).get("agent") or {}
        open_loop = agent.get("resolve_conflicts") is False
        # schema >= 1.4 radar records carry everything needed (ids, owner,
        # seen, cleared level): no replay; older logs are replayed for ids
        rows, info = track_points(log, replay=log.schema < (1, 4))
        grid = SessionGrid(rows, log.header.get("position"))
        result = evaluate_session(grid, lookahead_s=args.lookahead, max_range_nm=args.range)
        results.append(result)
        own_losses = len(result["losses"]["stca_cv"])
        sessions.append({"session_id": log.session_id, "position": log.header.get("position"),
                         "open_loop": open_loop, "intent_source": info["intent_source"], "losses": own_losses})
        print(f"{log.session_id}: {'open-loop' if open_loop else 'CLOSED-LOOP'}, own-aircraft losses {own_losses}")

    summary = summarize(results)
    summary["sessions"] = sessions
    if any(not s["open_loop"] for s in sessions):
        print("note: closed-loop sessions included - resolved warnings count as false alarms", file=sys.stderr)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    print()
    print(format_summary(summary))
    print(f"\n-> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
