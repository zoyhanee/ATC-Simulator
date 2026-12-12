"""
Evaluation of trajectory predictors on tp_samples.

At each horizon h: FDE (horizontal error at h, NM), ADE (mean
horizontal error over (0, h]), vertical error at h (ft), over the
samples whose future reaches h, overall and by the situation at t0:

  LEVEL / CLIMB / DESCENT   vertical rate at t0 (|vs| < 300 ft/min = LEVEL)
  TURNING / STRAIGHT        track change over the last 30 s > 5 deg
  TURN_AHEAD / NO_TURN_AHEAD  track changes > 15 deg before h

TURN_AHEAD is where extrapolation cannot know what comes - the part a
learned, intent-aware predictor has to win.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np

from ml.trajectory.baselines import BASELINES
from ml.trajectory.geo import wrap_deg

HORIZONS_S = (60, 120, 300, 600)
GROUPS = ("all", "LEVEL", "CLIMB", "DESCENT", "TURNING", "STRAIGHT", "TURN_AHEAD", "NO_TURN_AHEAD")


def _stats(errors: np.ndarray) -> dict[str, float | int]:
    if errors.size == 0:
        return {"n": 0}
    return {
        "n": int(errors.size),
        "mean": round(float(errors.mean()), 3),
        "median": round(float(np.median(errors)), 3),
        "p90": round(float(np.percentile(errors, 90)), 3),
        "p95": round(float(np.percentile(errors, 95)), 3),
    }


def evaluate(
    s: dict[str, np.ndarray],
    predictors: dict[str, Callable] | None = None,
    horizons_s: tuple[int, ...] = HORIZONS_S,
) -> dict[str, Any]:
    predictors = predictors or BASELINES
    n = len(s["gs0"])
    report: dict[str, Any] = {"n_samples": n, "horizons_s": list(horizons_s), "results": {}}
    if n == 0:
        return report
    dt = float(s["dt_s"][0])
    steps = s["future_x"].shape[1]
    t = dt * np.arange(1, steps + 1)
    fx, fy, falt, mask = s["future_x"], s["future_y"], s["future_alt"], s["future_mask"]

    vertical = np.where(s["vs0"] >= 300, "CLIMB", np.where(s["vs0"] <= -300, "DESCENT", "LEVEL"))
    window = min(3, s["past_trk"].shape[1] - 1)
    turning = np.abs(wrap_deg(s["past_trk"][:, -1] - s["past_trk"][:, -1 - window])) > 5.0
    heading_change = np.abs(wrap_deg(s["future_trk"] - s["trk0"][:, None]))
    heading_change = np.where(mask, heading_change, 0.0)
    turn_by_step = np.maximum.accumulate(heading_change, axis=1) > 15.0

    for name, predictor in predictors.items():
        px, py, palt = predictor(s, t)
        horizontal = np.hypot(px - fx, py - fy)
        vertical_error = np.abs(palt - falt)
        per_horizon = {}
        for h in horizons_s:
            k = int(round(h / dt)) - 1
            if k < 0 or k >= steps:
                continue
            valid = mask[:, k]
            groups = {
                "all": valid,
                "LEVEL": valid & (vertical == "LEVEL"), "CLIMB": valid & (vertical == "CLIMB"),
                "DESCENT": valid & (vertical == "DESCENT"),
                "TURNING": valid & turning, "STRAIGHT": valid & ~turning,
                "TURN_AHEAD": valid & turn_by_step[:, k], "NO_TURN_AHEAD": valid & ~turn_by_step[:, k],
            }
            per_group = {}
            for group, selected in groups.items():
                entry = {"fde_nm": _stats(horizontal[selected, k])}
                if selected.any():
                    entry["ade_nm"] = round(float(horizontal[selected, : k + 1].mean(axis=1).mean()), 3)
                    entry["alt_err_ft"] = _stats(vertical_error[selected, k])
                per_group[group] = entry
            per_horizon[str(h)] = per_group
        report["results"][name] = per_horizon
    return report


def format_report(report: dict[str, Any], detail: str = "cv") -> str:
    """Markdown tables: every predictor overall, then `detail` by situation (median FDE)."""
    lines = [f"samples: {report['n_samples']}", "",
             "| predictor | horizon s | n | FDE mean NM | FDE median NM | FDE p90 NM | ADE NM | alt err mean ft |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, per_horizon in report["results"].items():
        for h, groups in per_horizon.items():
            g = groups["all"]
            f = g["fde_nm"]
            if not f.get("n"):
                continue
            lines.append(f"| {name} | {h} | {f['n']} | {f['mean']} | {f['median']} | {f['p90']} | "
                         f"{g.get('ade_nm')} | {g['alt_err_ft']['mean']} |")
    if detail in report["results"]:
        per_horizon = report["results"][detail]
        horizons = list(per_horizon)
        lines += ["", f"{detail}: FDE median NM (n) by situation at t0", "",
                  "| situation | " + " | ".join(f"{h} s" for h in horizons) + " |",
                  "| --- |" + " --- |" * len(horizons)]
        for group in GROUPS[1:]:
            cells = []
            for h in horizons:
                f = per_horizon[h][group]["fde_nm"]
                cells.append(f"{f['median']} ({f['n']})" if f.get("n") else "-")
            lines.append(f"| {group} | " + " | ".join(cells) + " |")
    return "\n".join(lines)
