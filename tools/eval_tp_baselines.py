"""
Evaluate the baseline trajectory predictors (ml.trajectory.baselines)
on tp_samples: the errors every learned predictor has to beat.

    python -m tools.eval_tp_baselines                         # data/tp/tp_samples.parquet, all splits
    python -m tools.eval_tp_baselines --split test --out data/tp/baseline_test.json
"""

from __future__ import annotations

import argparse
import json
import os

from ml.trajectory.evaluate import evaluate, format_report
from ml.trajectory.samples import load_samples, split_counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("samples", nargs="?", default=None, help="tp_samples file (default data/tp/tp_samples.*)")
    parser.add_argument("--split", default=None, choices=["train", "val", "test"])
    parser.add_argument("--out", default=None, help="report JSON (default <samples dir>/baseline_<split|all>.json)")
    args = parser.parse_args(argv)

    path = args.samples or next(
        (p for p in ("data/tp/tp_samples.parquet", "data/tp/tp_samples.jsonl.gz") if os.path.exists(p)), None)
    if path is None or not os.path.exists(path):
        parser.error("no tp_samples file: run python -m tools.build_tp_samples first")
    samples = load_samples(path, split=args.split)
    if len(samples["gs0"]) == 0:
        print(f"no samples in split '{args.split or 'all'}' (samples per split: {split_counts(path)}).")
        print("Splits are whole UTC hours of t0 (train:val:test = 8:1:1): collect over more hours, "
              "or evaluate without --split.")
        return 0
    report = evaluate(samples)
    report.update(samples_file=path, split=args.split or "all")
    out = args.out or os.path.join(os.path.dirname(path), f"baseline_{args.split or 'all'}.json")
    with open(out, "w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=1)
    print(format_report(report))
    print(f"\n-> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
