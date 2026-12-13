"""
Radar tracker - operational-core side of the observation boundary
(docs/architecture/21_phase0_engine_split.md, slice A). First candidate
for the C++ port (phase 1).

Builds the system tracks from PlotBatch messages only: it imports
nothing from the simulator and never sees the ground truth.

* the system track takes the newest plot of any site: when several sites
  plot a target in the same tick, the nearest one (range rounded to
  0.01 NM, as plotted; the first on a tie);
* position accuracy (1 sigma) from the site's range and azimuth noise
  (ASSUMED 0.03 NM, 0.03 deg) at the unrounded range;
* vertical speed from the latest plot at least vs_baseline_s older
  (Mode C altitudes, 100 ft); without one, the plot's reported vertical
  rate, rounded to 100 ft/min;
* a track without a plot for max_coast_s is dropped.

Tracks are filed under the plot's Mode S address until phase 0-3 brings
system track numbers and flight-plan correlation.
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

from bus import v1


@dataclass
class SystemTrack:
    address: int
    latitude: float
    longitude: float
    altitude_ft: float
    heading_deg: float
    ground_speed_kt: float
    vertical_speed_fpm: float
    plot_time: float
    site: str | None              # code of the site of the last plot
    sigma_nm: float
    altitudes: deque              # (time, Mode C altitude) of recent plots


@dataclass
class RadarTracker:
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    max_coast_s: float = 36.0             # three rotations without a plot
    vs_baseline_s: float = 8.0
    altitude_window_s: float = 20.0
    tracks: dict = field(default_factory=dict)      # Mode S address -> SystemTrack
    _sites: dict = field(default_factory=dict)      # (SAC, SIC) -> site code

    def reset(self) -> None:
        self.tracks.clear()

    def set_sensors(self, statuses: list) -> None:
        for status in statuses:
            self._sites[(status.sac, status.sic)] = status.code

    def sigma_at(self, range_nm: float) -> float:
        cross = range_nm * math.radians(self.azimuth_sigma_deg)
        return math.hypot(self.range_sigma_nm, cross)

    def update(self, batch: v1.PlotBatch) -> None:
        """Apply one tick of plots, then drop the tracks that coasted out."""
        time = batch.stamp.time_s
        chosen: dict[int, tuple[float, int]] = {}
        for i, address in enumerate(batch.mode_s):
            if not batch.valid[i] & v1.PLOT_MODES_VALID:
                continue
            rounded = round(batch.rho_nm[i], 2)
            best = chosen.get(address)
            if best is None or rounded < best[0]:
                chosen[address] = (rounded, i)
        for address, (_rounded, i) in chosen.items():
            self.tracks[address] = self._updated(address, batch, i)
        for address in [a for a, track in self.tracks.items() if time - track.plot_time > self.max_coast_s]:
            del self.tracks[address]

    def _updated(self, address: int, batch: v1.PlotBatch, i: int) -> SystemTrack:
        time = batch.detect_time_s[i]
        altitude = float(batch.mode_c_ft[i])
        previous = self.tracks.get(address)
        altitudes = previous.altitudes if previous is not None else deque()
        altitudes.append((time, altitude))
        while altitudes and altitudes[0][0] < time - self.altitude_window_s:
            altitudes.popleft()
        vertical = round(batch.vertical_rate_fpm[i] / 100.0) * 100.0
        # the latest plot at least vs_baseline_s ago (short lag at level-off)
        base = None
        for entry in reversed(altitudes):
            if time - entry[0] >= self.vs_baseline_s:
                base = entry
                break
        if base is not None:
            vertical = (altitude - base[1]) / (time - base[0]) * 60.0
            vertical = round(vertical / 100.0) * 100.0
        return SystemTrack(
            address=address,
            latitude=batch.lat_deg[i],
            longitude=batch.lon_deg[i],
            altitude_ft=altitude,
            heading_deg=batch.heading_deg[i],
            ground_speed_kt=batch.ground_speed_kt[i],
            vertical_speed_fpm=vertical,
            plot_time=time,
            site=self._sites.get((batch.sac[i], batch.sic[i])),
            sigma_nm=self.sigma_at(batch.rho_nm[i]),
            altitudes=altitudes,
        )

    def retain(self, addresses: set) -> None:
        """Keep only these tracks (truth bridge T4: aircraft removed from the simulation)."""
        for address in [a for a in self.tracks if a not in addresses]:
            del self.tracks[address]
