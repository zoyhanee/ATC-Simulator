"""
Conflict-probe evaluation around the trainee's own military aircraft.

At every radar sweep, every pair (own aircraft, other track) closer than
max_range_nm and max_dalt_ft is predicted from what the controller saw
(radar plots and flight data): the pair is "predicted in conflict" when
the predicted tracks come closer than the separation minima (5 NM and
1 000 ft, 2 000 ft above FL410) within the look-ahead. The recorded
ground truth over the same window says whether they really did.

Own aircraft = military tracks owned by the trainee position at that
sweep (radar "owner" == the session's position).

Evaluate open-loop sessions (tools.run_headless --no-separation): when
the agent resolves the conflicts it is warned about, a correct warning
looks like a false one.

Results per predictor, overall and by intruder (CIVIL / MILITARY):
  pair-sweeps  precision and recall of "conflict within the look-ahead"
  losses       onsets of separation loss of own aircraft; warned = the
               predictor flagged the pair at the sweep before; warning_s
               = how long the flag had stood without a break
  appeared     pairs already in conflict when the own aircraft first came
               under the trainee's control (e.g. a sortie handed over by
               departure inside another aircraft's separation): nothing
               to predict, counted apart
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Callable

import numpy as np

from ml.trajectory.geo import aeq_xy

H_SEP_NM = 5.0
V_SEP_FT = 1000.0
V_SEP_HIGH_FT = 2000.0
HIGH_FT = 41000.0


def _column(rows: list[dict], name: str) -> np.ndarray:
    return np.array([np.nan if r.get(name) is None else r[name] for r in rows], dtype=float)


class SessionGrid:
    """Track points of one session as [sweep, track] arrays in a local plane (NM)."""

    def __init__(self, rows: list[dict[str, Any]], position: str | None) -> None:
        times = sorted({r["t"] for r in rows})
        self.ids = sorted({r["track_id"] for r in rows if r.get("track_id")})
        rows = [r for r in rows if r.get("track_id")]
        self.t = np.array(times, dtype=float)
        shape = (len(times), len(self.ids))
        t_index = {t: i for i, t in enumerate(times)}
        a_index = {a: i for i, a in enumerate(self.ids)}
        s_idx = np.array([t_index[r["t"]] for r in rows], dtype=int)
        a_idx = np.array([a_index[r["track_id"]] for r in rows], dtype=int)

        def grid(values, fill=np.nan, dtype=float):
            out = np.full(shape, fill, dtype=dtype)
            out[s_idx, a_idx] = values
            return out

        lat, lon = _column(rows, "lat"), _column(rows, "lon")
        self.lat0, self.lon0 = float(np.mean(lat)), float(np.mean(lon))
        x, y = aeq_xy(self.lat0, self.lon0, lat, lon)
        self.x, self.y, self.alt = grid(x), grid(y), grid(_column(rows, "alt_ft"))
        seen = np.array([bool(r.get("seen")) for r in rows])
        slat = np.where(seen, _column(rows, "seen_lat"), np.nan)
        slon = np.where(seen, _column(rows, "seen_lon"), np.nan)
        sx, sy = aeq_xy(self.lat0, self.lon0, slat, slon)
        self.sx, self.sy = grid(sx), grid(sy)
        self.salt = grid(np.where(seen, _column(rows, "seen_alt_ft"), np.nan))
        self.sgs = grid(_column(rows, "seen_gs_kt"))
        self.strk = grid(_column(rows, "seen_hdg_deg"))
        self.svs = grid(_column(rows, "seen_vs_fpm"))
        self.sage = grid(_column(rows, "seen_age_s"))
        self.cfl = grid(_column(rows, "cfl_ft"))
        own = np.array([r.get("category") == "MILITARY" and position is not None and r.get("owner") == position
                        for r in rows])
        self.own = grid(own, fill=False, dtype=bool)
        military = {}
        for r in rows:
            military[r["track_id"]] = r.get("category") == "MILITARY"
        self.military = np.array([military[a] for a in self.ids], dtype=bool)
        callsigns = {}
        for r in rows:
            callsigns[r["track_id"]] = r.get("callsign")
        self.callsign = [callsigns[a] for a in self.ids]

    @property
    def dt(self) -> float:
        return float(np.median(np.diff(self.t))) if len(self.t) > 1 else 4.0


def stca_cv(grid: SessionGrid, s: int, idx: np.ndarray, offsets: np.ndarray):
    """
    The simulator's STCA: a straight line at the seen track, ground speed
    and vertical rate from the radar plot time, stopping at the cleared
    level (conflict.prediction.system_tracks / ConflictPredictor).
    """

    tt = np.nan_to_num(grid.sage[s, idx])[:, None] + offsets[None, :]
    d = grid.sgs[s, idx][:, None] / 3600.0 * tt
    psi = np.radians(grid.strk[s, idx])[:, None]
    x = grid.sx[s, idx][:, None] + d * np.sin(psi)
    y = grid.sy[s, idx][:, None] + d * np.cos(psi)
    alt0 = grid.salt[s, idx][:, None]
    vs = grid.svs[s, idx][:, None]
    cfl = grid.cfl[s, idx][:, None]
    alt = alt0 + vs / 60.0 * tt
    has_cfl = ~np.isnan(cfl)
    alt = np.where(has_cfl & (vs > 0), np.minimum(alt, np.maximum(cfl, alt0)), alt)
    alt = np.where(has_cfl & (vs < 0), np.maximum(alt, np.minimum(cfl, alt0)), alt)
    return x, y, alt


PREDICTORS: dict[str, Callable] = {"stca_cv": stca_cv}


def in_conflict(dx, dy, alt_a, alt_b) -> np.ndarray:
    with np.errstate(invalid="ignore"):
        vmin = np.where(np.maximum(alt_a, alt_b) > HIGH_FT, V_SEP_HIGH_FT, V_SEP_FT)
        return (np.hypot(dx, dy) < H_SEP_NM) & (np.abs(alt_a - alt_b) < vmin)


def evaluate_session(
    grid: SessionGrid,
    predictors: dict[str, Callable] | None = None,
    lookahead_s: float = 120.0,
    max_range_nm: float = 40.0,
    max_dalt_ft: float = 10000.0,
) -> dict[str, Any]:
    predictors = predictors or PREDICTORS
    dt = grid.dt
    k_steps = int(round(lookahead_s / dt))
    offsets = dt * np.arange(1, k_steps + 1)
    n_sweeps = len(grid.t)
    counts = {name: {"CIVIL": Counter(), "MILITARY": Counter()} for name in predictors}
    flags: dict[str, dict[tuple, dict[int, bool]]] = {name: {} for name in predictors}
    truth_now: dict[tuple, dict[int, bool]] = {}
    intruder: dict[tuple, str] = {}

    for s in range(n_sweeps):
        own = np.flatnonzero(grid.own[s] & ~np.isnan(grid.sx[s]))
        if own.size == 0:
            continue
        present = np.flatnonzero(~np.isnan(grid.x[s]))
        mm, oo = (a.ravel() for a in np.meshgrid(own, present, indexing="ij"))
        keep = (mm != oo) & ~(grid.own[s, oo] & (oo < mm))      # own-own pairs once
        mm, oo = mm[keep], oo[keep]
        dx, dy = grid.x[s, mm] - grid.x[s, oo], grid.y[s, mm] - grid.y[s, oo]
        near = (np.hypot(dx, dy) <= max_range_nm) & (np.abs(grid.alt[s, mm] - grid.alt[s, oo]) <= max_dalt_ft)
        mm, oo, dx, dy = mm[near], oo[near], dx[near], dy[near]
        if mm.size == 0:
            continue
        now = in_conflict(dx, dy, grid.alt[s, mm], grid.alt[s, oo])
        cats = np.where(grid.military[oo], "MILITARY", "CIVIL")
        keys = [(grid.ids[m], grid.ids[o]) for m, o in zip(mm, oo)]
        for key, value, cat in zip(keys, now, cats):
            truth_now.setdefault(key, {})[s] = bool(value)
            intruder[key] = str(cat)

        if s + k_steps >= n_sweeps:
            continue
        seen = ~np.isnan(grid.sx[s, oo])
        evaluate = ~now & seen
        if not evaluate.any():
            continue
        me, oe, ce = mm[evaluate], oo[evaluate], cats[evaluate]
        ke = [k for k, e in zip(keys, evaluate) if e]
        future = slice(s + 1, s + 1 + k_steps)
        actual = in_conflict(grid.x[future][:, me] - grid.x[future][:, oe],
                             grid.y[future][:, me] - grid.y[future][:, oe],
                             grid.alt[future][:, me], grid.alt[future][:, oe]).any(axis=0)
        idx = np.unique(np.concatenate([me, oe]))
        pm, po = np.searchsorted(idx, me), np.searchsorted(idx, oe)
        for name, predictor in predictors.items():
            px, py, palt = predictor(grid, s, idx, offsets)
            predicted = in_conflict(px[pm] - px[po], py[pm] - py[po], palt[pm], palt[po]).any(axis=1)
            for cat in ("CIVIL", "MILITARY"):
                sel = ce == cat
                c = counts[name][cat]
                c["tp"] += int(np.sum(predicted & actual & sel))
                c["fp"] += int(np.sum(predicted & ~actual & sel))
                c["fn"] += int(np.sum(~predicted & actual & sel))
                c["tn"] += int(np.sum(~predicted & ~actual & sel))
            pair_flags = flags[name]
            for key, value in zip(ke, predicted):
                pair_flags.setdefault(key, {})[s] = bool(value)

    losses = {name: [] for name in predictors}
    appeared = []
    for key, series in truth_now.items():
        first = min(series)
        if series[first]:
            appeared.append({"pair": [grid.callsign[grid.ids.index(key[0])], grid.callsign[grid.ids.index(key[1])]],
                             "t": float(grid.t[first]), "intruder": intruder[key]})
        for s, value in series.items():
            if not value or series.get(s - 1) is not False:
                continue                 # an onset: in conflict now, separated at the sweep before
            for name in predictors:
                pair_flags = flags[name].get(key, {})
                run, back = 0, s - 1
                while pair_flags.get(back):
                    run += 1
                    back -= 1
                losses[name].append({"pair": [grid.callsign[grid.ids.index(key[0])],
                                              grid.callsign[grid.ids.index(key[1])]],
                                     "t": float(grid.t[s]), "intruder": intruder[key],
                                     "warned": bool(pair_flags.get(s - 1)), "warning_s": run * dt})
    return {"dt_s": dt, "lookahead_s": lookahead_s,
            "counts": {n: {c: dict(v) for c, v in by.items()} for n, by in counts.items()},
            "losses": losses, "appeared_in_conflict": appeared}


def _rates(c: Counter | dict) -> dict[str, Any]:
    tp, fp, fn, tn = (int(c.get(k, 0)) for k in ("tp", "fp", "fn", "tn"))
    return {"pair_sweeps": tp + fp + fn + tn, "conflicts": tp + fn, "tp": tp, "fp": fp, "fn": fn,
            "precision": round(tp / (tp + fp), 3) if tp + fp else None,
            "recall": round(tp / (tp + fn), 3) if tp + fn else None}


def summarize(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate evaluate_session results of several sessions."""
    if not results:
        return {"predictors": {}}
    names = list(results[0]["counts"])
    out: dict[str, Any] = {"lookahead_s": results[0]["lookahead_s"], "predictors": {},
                           "appeared_in_conflict": [x for r in results for x in r.get("appeared_in_conflict", [])]}
    for name in names:
        by_cat = {cat: Counter() for cat in ("CIVIL", "MILITARY")}
        losses = []
        for r in results:
            for cat, c in r["counts"][name].items():
                by_cat[cat].update(c)
            losses += r["losses"][name]
        total = by_cat["CIVIL"] + by_cat["MILITARY"]
        loss_summary = {}
        for cat in ("all", "CIVIL", "MILITARY"):
            sel = [x for x in losses if cat == "all" or x["intruder"] == cat]
            warnings = np.array([x["warning_s"] for x in sel if x["warned"]], dtype=float)
            loss_summary[cat] = {
                "onsets": len(sel), "warned": int(sum(x["warned"] for x in sel)),
                "warning_median_s": float(np.median(warnings)) if warnings.size else None,
                "warning_p10_s": float(np.percentile(warnings, 10)) if warnings.size else None,
                "warned_60s": int(sum(1 for x in sel if x["warned"] and x["warning_s"] >= 60.0)),
            }
        out["predictors"][name] = {
            "pair_sweeps": {"all": _rates(total), "CIVIL": _rates(by_cat["CIVIL"]),
                            "MILITARY": _rates(by_cat["MILITARY"])},
            "losses": loss_summary,
        }
    return out


def format_summary(summary: dict[str, Any]) -> str:
    lines = [f"look-ahead {summary.get('lookahead_s')} s", "",
             "| predictor | intruder | pair-sweeps | conflicts | precision | recall | "
             "losses | warned | warning median s | warned >= 60 s |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for name, p in summary["predictors"].items():
        for cat in ("all", "CIVIL", "MILITARY"):
            r, l = p["pair_sweeps"][cat], p["losses"][cat]
            lines.append(f"| {name} | {cat} | {r['pair_sweeps']} | {r['conflicts']} | {r['precision']} | "
                         f"{r['recall']} | {l['onsets']} | {l['warned']} | {l['warning_median_s']} | "
                         f"{l['warned_60s']} |")
    appeared = summary.get("appeared_in_conflict") or []
    lines += ["", f"already in conflict when taken over (not predictable): {len(appeared)}"]
    lines += [f"  {' / '.join(a['pair'])} at {a['t']:.0f} s ({a['intruder']})" for a in appeared[:10]]
    return "\n".join(lines)
