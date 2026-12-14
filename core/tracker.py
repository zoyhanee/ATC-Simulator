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
* heading and ground speed from the plot positions (phase 0-3d, T7: a
  CAT048 plot carries neither): a weighted least-squares fit (weight
  1/sigma^2) of the plots of the last velocity_window_s, once they span
  at least velocity_min_span_s; until then the track keeps its previous
  estimate (a new track: none, 0 / 0);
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
from collections.abc import Iterable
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
    positions: deque = field(default_factory=deque)   # (time, lat, lon, weight) of recent plots
    velocity_known: bool = False  # heading / ground speed estimated from the plots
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
    velocity_window_s: float = 24.0      # two rotations of a 12 s site
    velocity_min_span_s: float = 10.0    # plots of overlapping sites a few seconds apart are too noisy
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
        sigma = self.sigma_at(batch.rho_nm[i])
        positions = previous.positions if previous is not None else deque()
        positions.append((time, batch.lat_deg[i], batch.lon_deg[i], 1.0 / max(sigma, 1e-3) ** 2))
        while positions and positions[0][0] < time - self.velocity_window_s:
            positions.popleft()
        velocity = self._velocity(positions)
        if velocity is not None:
            heading, speed, known = velocity[0], velocity[1], True
        elif previous is not None:
            heading, speed, known = previous.heading_deg, previous.ground_speed_kt, previous.velocity_known
        else:
            heading, speed, known = 0.0, 0.0, False
        return SystemTrack(
            address=address,
            latitude=batch.lat_deg[i],
            longitude=batch.lon_deg[i],
            altitude_ft=altitude,
            heading_deg=heading,
            ground_speed_kt=speed,
            vertical_speed_fpm=vertical,
            plot_time=time,
            site=self._sites.get((batch.sac[i], batch.sic[i])),
            sigma_nm=sigma,
            altitudes=altitudes,
            positions=positions,
            velocity_known=known,
            track_number=number,
            mode3a=mode3a,
            callsign=self.flight_plans.get(mode3a, "") if mode3a else "",
            sac=batch.sac[i],
            sic=batch.sic[i],
        )

    def _velocity(self, positions: deque) -> tuple[float, float] | None:
        """
        (heading deg, ground speed kt) of a weighted least-squares line
        through the plot positions (local flat frame, NM), or None while
        they span less than velocity_min_span_s.
        """

        if len(positions) < 2 or positions[-1][0] - positions[0][0] < self.velocity_min_span_s:
            return None
        t0, lat0, lon0, _w = positions[-1]
        east = math.cos(math.radians(lat0)) * 60.0
        sw = st = sx = sy = 0.0
        for t, lat, lon, w in positions:
            sw += w
            st += w * (t - t0)
            sx += w * (lon - lon0) * east
            sy += w * (lat - lat0) * 60.0
        mt, mx, my = st / sw, sx / sw, sy / sw
        stt = stx = sty = 0.0
        for t, lat, lon, w in positions:
            dt = t - t0 - mt
            stt += w * dt * dt
            stx += w * dt * ((lon - lon0) * east - mx)
            sty += w * dt * ((lat - lat0) * 60.0 - my)
        if stt <= 0.0:
            return None
        vx, vy = stx / stt, sty / stt                      # NM/s east, north
        return math.degrees(math.atan2(vx, vy)) % 360.0, math.hypot(vx, vy) * 3600.0

    def batch(self, tick: int, time: float, names: dict[int, str] | None = None) -> v1.SystemTrackBatch:
        """
        The system tracks as a SystemTrackBatch message (interfaces/atc.idl).
        `names`: the flight callsign of uncorrelated tracks identified
        otherwise, by Mode S address (a live ADS-B flight, phase 0-4).
        """
        tracks = list(self.tracks.values())
        names = names or {}
        return v1.SystemTrackBatch(
            stamp=v1.Stamp(tick=tick, time_s=time),
            track_number=[t.track_number for t in tracks],
            callsign=[t.callsign or names.get(t.address, "") for t in tracks],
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
            velocity_known=[t.velocity_known for t in tracks],
        )

    def drop(self, addresses: Iterable[int]) -> None:
        """Drop these tracks now (a flight the core has ended; an uncorrelated track with no ADS-B flight)."""
        for address in addresses:
            self.tracks.pop(address, None)
