"""
Trajectory-prediction samples (tp_samples): one row per aircraft per
reference time t0, with the past and the future around it.

  past_*    T_obs steps ending at t0 (inclusive), positions relative to t0
  future_*  T_pred steps after t0; future_mask False where the track
            ended (NaN in the arrays)

x / y are NM east / north in an azimuthal equidistant projection
centred on the aircraft position at t0; altitude ft, speed kt, track
deg true, vertical rate ft/min. The split (train / val / test, 8:1:1)
is by UTC hour of t0, so neighbouring samples of one flight never sit
on both sides of a split.
"""

from __future__ import annotations

import zlib
from typing import Any

import numpy as np

from ml.trajectory.geo import aeq_xy
from ml.trajectory.tracks import Track

TP_SAMPLES_SCHEMA = [
    ("sample_id", "string"), ("source", "string"), ("split", "string"),
    ("hex", "string"), ("callsign", "string"), ("type", "string"),
    ("t0", "float"), ("dt_s", "float"),
    ("lat0", "float"), ("lon0", "float"), ("alt0", "float"),
    ("gs0", "float"), ("trk0", "float"), ("vs0", "float"),
    ("n_future", "int"),
    ("past_x", "list_float"), ("past_y", "list_float"), ("past_alt", "list_float"),
    ("past_gs", "list_float"), ("past_trk", "list_float"), ("past_vs", "list_float"),
    ("future_x", "list_float"), ("future_y", "list_float"), ("future_alt", "list_float"),
    ("future_trk", "list_float"), ("future_mask", "list_bool"),
]


def split_for(t0: float) -> str:
    bucket = zlib.crc32(str(int(t0 // 3600)).encode()) % 10
    return "train" if bucket < 8 else ("val" if bucket == 8 else "test")


def _pad(values: np.ndarray, length: int) -> list[float]:
    out = np.full(length, np.nan)
    out[: len(values)] = values
    return out.tolist()


def make_samples(
    tracks: list[Track],
    past_steps: int = 12,
    future_steps: int = 60,
    stride_steps: int = 3,
    min_future_steps: int = 6,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for track in tracks:
        n = len(track.t)
        if n < past_steps + min_future_steps:
            continue
        dt = float(track.t[1] - track.t[0])
        for i in range(past_steps - 1, n - min_future_steps, stride_steps):
            past = slice(i - past_steps + 1, i + 1)
            end = min(n, i + 1 + future_steps)
            future = slice(i + 1, end)
            lat0, lon0 = float(track.lat[i]), float(track.lon[i])
            px, py = aeq_xy(lat0, lon0, track.lat[past], track.lon[past])
            fx, fy = aeq_xy(lat0, lon0, track.lat[future], track.lon[future])
            t0 = float(track.t[i])
            rows.append({
                "sample_id": f"{track.hex}-{int(t0)}", "source": track.source, "split": split_for(t0),
                "hex": track.hex, "callsign": track.callsign, "type": track.type,
                "t0": t0, "dt_s": dt, "lat0": lat0, "lon0": lon0,
                "alt0": float(track.alt[i]), "gs0": float(track.gs[i]),
                "trk0": float(track.trk[i]), "vs0": float(track.vs[i]),
                "n_future": end - (i + 1),
                "past_x": px.tolist(), "past_y": py.tolist(), "past_alt": track.alt[past].tolist(),
                "past_gs": track.gs[past].tolist(), "past_trk": track.trk[past].tolist(),
                "past_vs": track.vs[past].tolist(),
                "future_x": _pad(fx, future_steps), "future_y": _pad(fy, future_steps),
                "future_alt": _pad(track.alt[future], future_steps),
                "future_trk": _pad(track.trk[future], future_steps),
                "future_mask": [k < end - (i + 1) for k in range(future_steps)],
            })
    return rows


ARRAY_COLUMNS = [name for name, kind in TP_SAMPLES_SCHEMA if kind.startswith("list_")]


def to_arrays(rows: list[dict[str, Any]], split: str | None = None) -> dict[str, np.ndarray]:
    """Sample rows -> numpy arrays ([N] scalars, [N, T] sequences)."""
    if split is not None:
        rows = [r for r in rows if r["split"] == split]
    arrays: dict[str, np.ndarray] = {}
    for name, kind in TP_SAMPLES_SCHEMA:
        values = [r[name] for r in rows]
        if kind in ("list_float", "list_bool"):
            dtype = float if kind == "list_float" else bool
            arrays[name] = (np.array(values, dtype=dtype).reshape(len(rows), -1) if rows
                            else np.zeros((0, 0), dtype=dtype))
        elif kind in ("float", "int"):
            arrays[name] = np.array(values, dtype=float)
        else:
            arrays[name] = np.array(values, dtype=object)
    return arrays


def load_samples(path: str, split: str | None = None) -> dict[str, np.ndarray]:
    from ml.dataset.writer import read_table

    return to_arrays(read_table(path), split)


def split_counts(path: str) -> dict[str, int]:
    from collections import Counter

    from ml.dataset.writer import read_table

    return dict(Counter(r["split"] for r in read_table(path)))
