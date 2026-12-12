"""
Real ADS-B reports -> clean, regularly sampled tracks.

Reports come from adsb_reports tables (ml.dataset) of any number of
session logs and collector files; the same report seen by two files
(a console session and the collector running together) is kept once.
Per aircraft the reports are time-ordered, implausible jumps are
dropped, the sequence is cut where reports stop for more than
max_gap_s, and each segment is resampled on a fixed grid of dt_s
(aligned to whole multiples of dt_s, so the grid does not depend on
which file a report came from). Nothing is extrapolated.
"""

from __future__ import annotations

import glob
import math
import os
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

from ml.dataset.writer import read_table
from ml.trajectory.geo import haversine_nm


@dataclass
class Track:
    hex: str
    callsign: str | None
    type: str | None
    source: str
    t: np.ndarray        # epoch s, regular grid
    lat: np.ndarray
    lon: np.ndarray
    alt: np.ndarray      # ft
    gs: np.ndarray       # kt
    trk: np.ndarray      # deg true [0, 360)
    vs: np.ndarray       # ft/min


def _table_files(paths: list[str]) -> list[str]:
    files: list[str] = []
    for path in paths:
        if os.path.isdir(path):
            files += glob.glob(os.path.join(path, "*.parquet")) + glob.glob(os.path.join(path, "*.jsonl.gz"))
        else:
            files.append(path)
    return sorted(files)


def load_reports(paths: list[str]) -> tuple[list[dict], dict]:
    """adsb_reports rows of all files, without duplicates across files."""
    rows: list[dict] = []
    keys: set[tuple[str, float]] = set()
    stats = Counter(files=0, rows=0, duplicates=0, no_time=0)
    for path in _table_files(paths):
        stats["files"] += 1
        for row in read_table(path):
            stats["rows"] += 1
            t = row.get("t_report_epoch")
            if t is None or row.get("lat") is None or row.get("lon") is None or row.get("alt_ft") is None:
                stats["no_time"] += 1
                continue
            key = (row["hex"], round(t, 1))
            if key in keys:
                stats["duplicates"] += 1
                continue
            keys.add(key)
            rows.append(row)
    return rows, dict(stats)


def _implausible(prev: dict, row: dict, dt: float, max_speed_kt: float, max_vrate_fpm: float) -> bool:
    """
    A jump no aircraft makes, or a distance that does not fit the
    reported ground speed (a wrong position or a wrong report time:
    0.5 NM or 30 % off, whichever is larger).
    """

    distance = haversine_nm(prev["lat"], prev["lon"], row["lat"], row["lon"])
    if distance / dt * 3600.0 > max_speed_kt:
        return True
    if abs(row["alt_ft"] - prev["alt_ft"]) / dt * 60.0 > max_vrate_fpm:
        return True
    gs = [v for v in (prev.get("gs_kt"), row.get("gs_kt")) if v is not None]
    if gs:
        expected = sum(gs) / len(gs) * dt / 3600.0
        return abs(distance - expected) > max(0.5, 0.3 * expected)
    return False


def _segments(points: list[dict], max_gap_s: float, max_speed_kt: float, max_vrate_fpm: float,
              stats: Counter) -> list[list[dict]]:
    segments: list[list[dict]] = []
    current: list[dict] = []
    rejects = 0
    for row in points:
        if not current:
            current = [row]
            continue
        dt = row["t_report_epoch"] - current[-1]["t_report_epoch"]
        if dt < 0.5:
            stats["same_time"] += 1
            continue
        if dt > max_gap_s:
            segments.append(current)
            current, rejects = [row], 0
            continue
        if _implausible(current[-1], row, dt, max_speed_kt, max_vrate_fpm):
            stats["outliers"] += 1
            rejects += 1
            if rejects >= 3:        # the earlier points were the bad ones
                segments.append(current)
                current, rejects = [row], 0
            continue
        rejects = 0
        current.append(row)
    if current:
        segments.append(current)
    return segments


def _resample(segment: list[dict], dt_s: float) -> dict[str, np.ndarray] | None:
    t = np.array([r["t_report_epoch"] for r in segment], dtype=float)
    start = math.ceil(t[0] / dt_s - 1e-9) * dt_s
    # count the steps instead of np.arange(start, end): epoch seconds are
    # too large for a tiny tolerance to keep the last grid point
    count = int(math.floor((t[-1] - start) / dt_s + 1e-6)) + 1
    grid = start + dt_s * np.arange(count)
    if len(grid) < 2:
        return None

    def column(name, default=0.0):
        return np.array([default if r.get(name) is None else r[name] for r in segment], dtype=float)

    trk = np.degrees(np.unwrap(np.radians(column("trk_deg"))))
    return {
        "t": grid,
        "lat": np.interp(grid, t, column("lat")),
        "lon": np.interp(grid, t, column("lon")),
        "alt": np.interp(grid, t, column("alt_ft")),
        "gs": np.interp(grid, t, column("gs_kt")),
        "trk": np.interp(grid, t, trk) % 360.0,
        "vs": np.interp(grid, t, column("vs_fpm")),
    }


def build_tracks(
    rows: list[dict],
    dt_s: float = 10.0,
    max_gap_s: float = 30.0,
    max_speed_kt: float = 900.0,
    max_vrate_fpm: float = 15000.0,
) -> tuple[list[Track], dict]:
    by_hex: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_hex[row["hex"]].append(row)
    stats: Counter = Counter(aircraft=len(by_hex))
    tracks: list[Track] = []
    for hex_id in sorted(by_hex):
        points = sorted(by_hex[hex_id], key=lambda r: (r["t_report_epoch"], r.get("age_s") or 0.0))
        callsign = next((r.get("callsign") for r in reversed(points) if r.get("callsign")), None)
        aircraft_type = next((r.get("type") for r in reversed(points) if r.get("type")), None)
        for segment in _segments(points, max_gap_s, max_speed_kt, max_vrate_fpm, stats):
            grid = _resample(segment, dt_s)
            if grid is None:
                stats["short_segments"] += 1
                continue
            tracks.append(Track(hex=hex_id, callsign=callsign, type=aircraft_type,
                                source=segment[0].get("source") or "", **grid))
    stats["tracks"] = len(tracks)
    stats["track_points"] = int(sum(len(t.t) for t in tracks))
    return tracks, dict(stats)
