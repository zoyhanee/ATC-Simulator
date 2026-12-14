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

Plots are associated with tracks by their Mode S address. Each new track
gets a system track number (1, 2, ... in initiation order), and is
correlated with a flight plan by its Mode 3/A code (phase 0-3,
docs/architecture/21 5.3): the flight-plan codes come from the core's
flight data (set_flight_plans), a track whose code matches none - or
without a code - stays uncorrelated (callsign "").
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
    track_number: int = 0         # system track number
    mode3a: int = 0               # last Mode 3/A code (0: none)
    callsign: str = ""            # correlated flight plan ("": uncorrelated)
    sac: int = 0                  # site of the last plot
    sic: int = 0


@dataclass
class RadarTracker:
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    max_coast_s: float = 36.0             # three rotations without a plot
    vs_baseline_s: float = 8.0
    altitude_window_s: float = 20.0
    tracks: dict = field(default_factory=dict)      # Mode S address -> SystemTrack
    _sites: dict = field(default_factory=dict)      # (SAC, SIC) -> site code
    # Mode 3/A code -> callsign of the flight plans (core flight data)
    flight_plans: dict = field(default_factory=dict)
    _next_number: int = 1
    _rotation_s: float = 0.0

    def reset(self) -> None:
        self.tracks.clear()
        self._next_number = 1

    def set_flight_plans(self, codes: dict) -> None:
        """Flight-plan SSR codes {code: callsign} used for correlation (a live mapping may be passed)."""
        self.flight_plans = codes

    def set_sensors(self, statuses: list) -> None:
        for status in statuses:
            self._sites[(status.sac, status.sic)] = status.code
            self._rotation_s = max(self._rotation_s, status.rotation_s)

    def in_coverage(self, track: SystemTrack, time: float) -> bool:
        """Plotted within the last antenna rotation (the slowest site's)."""
        return time - track.plot_time <= self._rotation_s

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
        if previous is not None:
            number = previous.track_number
        else:
            number = self._next_number
            self._next_number = self._next_number % 9999 + 1
        mode3a = batch.mode3a[i] if batch.valid[i] & v1.PLOT_MODE3A_VALID else 0
        if not mode3a and previous is not None:
            mode3a = previous.mode3a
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
            track_number=number,
            mode3a=mode3a,
            callsign=self.flight_plans.get(mode3a, "") if mode3a else "",
            sac=batch.sac[i],
            sic=batch.sic[i],
        )

    def batch(self, tick: int, time: float) -> v1.SystemTrackBatch:
        """The system tracks as a SystemTrackBatch message (interfaces/atc.idl)."""
        tracks = list(self.tracks.values())
        return v1.SystemTrackBatch(
            stamp=v1.Stamp(tick=tick, time_s=time),
            track_number=[t.track_number for t in tracks],
            callsign=[t.callsign for t in tracks],
            mode3a=[t.mode3a for t in tracks],
            mode_s=[t.address for t in tracks],
            lat_deg=[t.latitude for t in tracks],
            lon_deg=[t.longitude for t in tracks],
            altitude_ft=[t.altitude_ft for t in tracks],
            heading_deg=[t.heading_deg for t in tracks],
            ground_speed_kt=[t.ground_speed_kt for t in tracks],
            vertical_speed_fpm=[t.vertical_speed_fpm for t in tracks],
            source=[v1.TrackSource.TRACK_RADAR.value for _ in tracks],
            plot_age_s=[time - t.plot_time for t in tracks],
            sigma_nm=[t.sigma_nm for t in tracks],
            last_sac=[t.sac for t in tracks],
            last_sic=[t.sic for t in tracks],
            coast_s=[max(0.0, time - t.plot_time) for t in tracks],
        )

    def retain(self, addresses: set) -> None:
        """Keep only these tracks (truth bridge T4: aircraft removed from the simulation)."""
        for address in [a for a in self.tracks if a not in addresses]:
            del self.tracks[address]
