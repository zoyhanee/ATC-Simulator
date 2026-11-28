"""
Observation models (ontology 05): what an agent perceives of the
ground truth.

PerfectObservationModel  - the ground truth itself (tests, ideal mode)
RadarObservationModel    - MCRC radar picture:

* sweep: each track is updated once per antenna rotation
  (sweep_s, default 4 s); the update time of a track depends on its
  azimuth from the coverage centre, so tracks are not all refreshed
  in the same tick. Between updates the last plot is shown.
* plot accuracy: position noise (sigma_nm), heading / ground speed
  noise, Mode C altitude in 100 ft steps, vertical speed from the
  altitude change of the last two plots.
* coverage: tracks outside the radar coverage (circles, ASSUMED: the
  same two circles as the ADS-B query) are not plotted; a track not
  plotted for max_coast_s is dropped (track lost).
* flight data (cleared level, selected heading, speed restriction,
  turn direction, cruise / Mach) comes from the flight data system
  and is exact.

The noise is drawn from a generator seeded with (seed, aircraft id,
sweep number), so a session replays to the same observations.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field, replace
from uuid import UUID

from knowledge.geodesy import destination, distance_nm, initial_bearing_deg
from knowledge.location import Location

# ASSUMED coverage (lat, lon, radius NM) - not real radar sites
DEFAULT_COVERAGE: tuple[tuple[float, float, float], ...] = (
    (36.3, 127.8, 250.0),
    (32.3, 126.3, 200.0),
)


@dataclass(frozen=True, slots=True)
class TrackQuality:
    source: str          # TRUTH / RADAR
    age_s: float         # time since the last plot
    sigma_nm: float      # position accuracy (1 sigma)
    in_coverage: bool

    @property
    def confidence(self) -> float:
        """1.0 fresh plot ... 0.0 about to be dropped."""
        return max(0.0, 1.0 - self.age_s / 12.0) if self.source == "RADAR" else 1.0


class PerfectObservationModel:
    name = "IDEAL"

    def reset(self) -> None:
        pass

    def observe(self, truth: dict, time: float):
        quality = {i: TrackQuality("TRUTH", 0.0, 0.0, True) for i in truth}
        return dict(truth), quality


@dataclass
class _Track:
    state: object
    plot_time: float
    sweep: int
    previous_alt: float | None = None
    previous_time: float | None = None


@dataclass
class RadarObservationModel:
    sweep_s: float = 4.0
    sigma_nm: float = 0.08
    heading_sigma_deg: float = 1.0
    speed_sigma_kt: float = 3.0
    altitude_step_ft: float = 100.0
    max_coast_s: float = 12.0
    coverage: tuple = DEFAULT_COVERAGE
    seed: int = 0
    name: str = "RADAR"
    _tracks: dict = field(default_factory=dict)

    def reset(self) -> None:
        self._tracks.clear()

    def in_coverage(self, location: Location) -> bool:
        return any(distance_nm(Location(lat, lon), location) <= radius for lat, lon, radius in self.coverage)

    def _phase(self, location: Location) -> float:
        lat, lon, _ = self.coverage[0]
        azimuth = initial_bearing_deg(Location(lat, lon), location)
        return azimuth / 360.0 * self.sweep_s

    def _plot(self, aircraft_id: UUID, state, sweep: int, track: _Track | None, time: float):
        rng = random.Random(f"{self.seed}:{aircraft_id}:{sweep}")
        loc = state.location
        offset = abs(rng.gauss(0.0, self.sigma_nm))
        position = destination(Location(loc.latitude, loc.longitude), rng.uniform(0.0, 360.0), offset)
        altitude = round(loc.altitude / self.altitude_step_ft) * self.altitude_step_ft
        vertical = state.vertical_speed
        if track is not None and track.state is not None and time > track.plot_time:
            vertical = (altitude - track.state.location.altitude) / (time - track.plot_time) * 60.0
            vertical = round(vertical / 100.0) * 100.0
        return replace(
            state,
            location=Location(position.latitude, position.longitude, altitude),
            heading=(state.heading + rng.gauss(0.0, self.heading_sigma_deg)) % 360.0,
            ground_speed=max(0.0, state.ground_speed + rng.gauss(0.0, self.speed_sigma_kt)),
            vertical_speed=vertical,
        )

    def observe(self, truth: dict, time: float):
        observed, quality = {}, {}
        for aircraft_id, state in truth.items():
            track = self._tracks.get(aircraft_id)
            covered = self.in_coverage(state.location)
            sweep = int(math.floor((time - self._phase(state.location)) / self.sweep_s))
            if covered and (track is None or sweep > track.sweep):
                plot = self._plot(aircraft_id, state, sweep, track, time)
                track = _Track(plot, time, sweep)
                self._tracks[aircraft_id] = track
            if track is None:
                continue
            age = time - track.plot_time
            if age > self.max_coast_s:
                del self._tracks[aircraft_id]
                continue
            # flight data is current; the radar part is the last plot
            observed[aircraft_id] = replace(
                track.state,
                target_heading=state.target_heading,
                target_altitude=state.target_altitude,
                target_speed=state.target_speed,
                target_mach=state.target_mach,
                cruise_speed=state.cruise_speed,
                turn_direction=state.turn_direction,
                fuel_minutes=state.fuel_minutes,
            )
            quality[aircraft_id] = TrackQuality("RADAR", age, self.sigma_nm, covered)
        for aircraft_id in [a for a in self._tracks if a not in truth]:
            del self._tracks[aircraft_id]
        return observed, quality


def make_observation_model(kind: str, seed: int = 0):
    return RadarObservationModel(seed=seed) if (kind or "").upper() == "RADAR" else PerfectObservationModel()
