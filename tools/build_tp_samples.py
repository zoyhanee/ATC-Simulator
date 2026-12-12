"""
Build trajectory-prediction samples (ml.trajectory) from real ADS-B
reports exported by tools.export_dataset (table adsb_reports).

    python -m tools.build_tp_samples                                  # data/dataset/adsb_reports -> data/tp
    python -m tools.build_tp_samples data/dataset/adsb_reports --past 12 --future 60 --stride 3

Writes <out-dir>/tp_samples.parquet (.jsonl.gz without pyarrow) and
<out-dir>/tp_samples.json (parameters and counts).
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter

from ml.dataset.writer import write_table
from ml.trajectory.samples import TP_SAMPLES_SCHEMA, make_samples
from ml.trajectory.tracks import build_tracks, load_reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", default=["data/dataset/adsb_reports"],
                        help="adsb_reports tables or directories")
    parser.add_argument("--out-dir", default="data/tp")
    parser.add_argument("--dt", type=float, default=10.0, help="grid step, s")
    parser.add_argument("--past", type=int, default=12, help="past steps incl. t0 (12 x 10 s = 2 min)")
    parser.add_argument("--future", type=int, default=60, help="future steps (60 x 10 s = 10 min)")
    parser.add_argument("--stride", type=int, default=3, help="steps between reference times t0")
    parser.add_argument("--min-future", type=int, default=6, help="shortest future kept, steps")
    parser.add_argument("--max-gap", type=float, default=30.0, help="cut a track where reports stop longer, s")
    parser.add_argument("--format", default="auto", choices=["auto", "parquet", "jsonl"])
    args = parser.parse_args(argv)

    reports, load_stats = load_reports(args.inputs)
    tracks, track_stats = build_tracks(reports, dt_s=args.dt, max_gap_s=args.max_gap)
    rows = make_samples(tracks, past_steps=args.past, future_steps=args.future,
                        stride_steps=args.stride, min_future_steps=args.min_future)
    target = write_table(rows, os.path.join(args.out_dir, "tp_samples"), TP_SAMPLES_SCHEMA, args.format)

    full = sum(1 for r in rows if r["n_future"] == args.future)
    summary = {
        "inputs": args.inputs, "file": target,
        "params": {"dt_s": args.dt, "past_steps": args.past, "future_steps": args.future,
                   "stride_steps": args.stride, "min_future_steps": args.min_future, "max_gap_s": args.max_gap},
        "reports": load_stats, "tracks": track_stats,
        "samples": len(rows), "samples_full_horizon": full,
        "splits": dict(Counter(r["split"] for r in rows)),
    }
    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "tp_samples.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=1)
    print(f"reports {len(reports)} (files {load_stats['files']}, duplicates {load_stats['duplicates']}), "
          f"tracks {track_stats.get('tracks', 0)} of {track_stats.get('aircraft', 0)} aircraft "
          f"(outliers {track_stats.get('outliers', 0)})")
    print(f"samples {len(rows)} ({full} with the full {args.future * args.dt:.0f} s future) "
          f"{summary['splits']} -> {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
