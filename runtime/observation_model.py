"""
Observation models (ontology 05): what an agent perceives of the
ground truth.

PerfectObservationModel       - the ground truth itself (tests, ideal mode)
RadarNetworkObservationModel  - MCRC picture from the long-range radar
                                sites (default, "RADAR_NET"), see below
RadarObservationModel         - earlier single-radar picture ("RADAR"),
                                kept so older session logs replay:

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

RadarNetworkObservationModel (multi-radar):

* every site (operations.radar_sites: position, height, range,
  rotation, phase) plots a target once per antenna rotation, when its
  beam passes the target's bearing - if the target is within range,
  above the radar horizon (4/3 earth) and outside the cone of
  silence. Sites are not synchronised, so where several sites overlap
  the picture is refreshed several times per rotation.
* the system track takes the newest plot of any site (position with
  range / azimuth noise of that site, Mode C altitude, vertical speed
  from the latest plot at least 8 s older); a track without a plot for
  max_coast_s is dropped. A new track is initiated by the nearest
  covering site.
* every plot (time, position, site, range / bearing from the site) is
  listed in last_plots after observe() - the console's track history.
* flight data is exact, as above.
"""

from __future__ import annotations

import math
import random
from collections import deque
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
    site: str | None = None      # radar site of the last plot (multi-radar)
    coast_s: float = 12.0        # dropped after this long without a plot

    @property
    def confidence(self) -> float:
        """1.0 fresh plot ... 0.0 about to be dropped."""
        return max(0.0, 1.0 - self.age_s / self.coast_s) if self.source == "RADAR" else 1.0


@dataclass(frozen=True, slots=True)
class RadarPlot:
    """One detection: a site's beam passed the target."""
    time: float
    latitude: float
    longitude: float
    altitude_ft: float
    site: str | None          # None: single-radar model
    range_nm: float | None    # from the site
    bearing_deg: float | None # from the site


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
    # plots made by the last observe() (aircraft id, RadarPlot)
    last_plots: list = field(default_factory=list)

    def reset(self) -> None:
        self._tracks.clear()
        self.last_plots = []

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
        self.last_plots = []
        for aircraft_id, state in truth.items():
            track = self._tracks.get(aircraft_id)
            covered = self.in_coverage(state.location)
            sweep = int(math.floor((time - self._phase(state.location)) / self.sweep_s))
            if covered and (track is None or sweep > track.sweep):
                plot = self._plot(aircraft_id, state, sweep, track, time)
                track = _Track(plot, time, sweep)
                self._tracks[aircraft_id] = track
                loc = plot.location
                self.last_plots.append(
                    (aircraft_id, RadarPlot(time, loc.latitude, loc.longitude, loc.altitude, None, None, None))
                )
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


@dataclass
class _NetTrack:
    state: object
    plot_time: float
    site: str
    sigma_nm: float
    altitudes: deque          # (time, Mode C altitude) of recent plots


@dataclass
class RadarNetworkObservationModel:
    sites: tuple = ()
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    heading_sigma_deg: float = 1.0
    speed_sigma_kt: float = 3.0
    altitude_step_ft: float = 100.0
    max_coast_s: float = 36.0             # three rotations without a plot
    geometry_refresh_s: float = 10.0      # which sites cover a target
    vs_baseline_s: float = 8.0
    seed: int = 0
    name: str = "RADAR_NET"
    last_plots: list = field(default_factory=list)
    _tracks: dict = field(default_factory=dict)
    _geometry: dict = field(default_factory=dict)   # id -> (time, [(site index, bearing, range)])
    _sweeps: dict = field(default_factory=dict)     # id -> {site index: last sweep}

    def __post_init__(self) -> None:
        self._locations = [Location(s.latitude, s.longitude) for s in self.sites]

    def reset(self) -> None:
        self._tracks.clear()
        self._geometry.clear()
        self._sweeps.clear()
        self.last_plots = []

    # -- geometry --------------------------------------------------------

    def site_geometry(self, index: int, location: Location) -> tuple[float, float]:
        """(range NM, bearing deg) of a target from a site."""
        site_location = self._locations[index]
        return distance_nm(site_location, location), initial_bearing_deg(site_location, location)

    def covering(self, location: Location) -> list[tuple[int, float, float]]:
        """Sites that can plot a target here: (index, bearing, range)."""
        sites = []
        for index, site in enumerate(self.sites):
            range_nm, bearing = self.site_geometry(index, location)
            if site.detects(range_nm, location.altitude):
                sites.append((index, bearing, range_nm))
        return sites

    def in_coverage(self, location: Location) -> bool:
        return bool(self.covering(location))

    def sigma_at(self, range_nm: float) -> float:
        cross = range_nm * math.radians(self.azimuth_sigma_deg)
        return math.hypot(self.range_sigma_nm, cross)

    # -- plots -----------------------------------------------------------

    def _plot(self, aircraft_id: UUID, state, index: int, sweep: int, time: float):
        site = self.sites[index]
        loc = state.location
        range_nm, bearing = self.site_geometry(index, loc)
        if not site.detects(range_nm, loc.altitude):
            return None
        rng = random.Random(f"{self.seed}:{aircraft_id}:{site.code}:{sweep}")
        sigma = self.sigma_at(range_nm)
        offset = abs(rng.gauss(0.0, sigma))
        position = destination(Location(loc.latitude, loc.longitude), rng.uniform(0.0, 360.0), offset)
        altitude = round(loc.altitude / self.altitude_step_ft) * self.altitude_step_ft
        heading = (state.heading + rng.gauss(0.0, self.heading_sigma_deg)) % 360.0
        speed = max(0.0, state.ground_speed + rng.gauss(0.0, self.speed_sigma_kt))
        plot = RadarPlot(time, position.latitude, position.longitude, altitude, site.code,
                         round(range_nm, 2), round(bearing, 1))
        return plot, heading, speed, sigma

    def _update_track(self, aircraft_id, state, track, made, time):
        plot, heading, speed, sigma = made
        altitudes = track.altitudes if track is not None else deque()
        altitudes.append((time, plot.altitude_ft))
        while altitudes and altitudes[0][0] < time - 20.0:
            altitudes.popleft()
        vertical = round(state.vertical_speed / 100.0) * 100.0
        # the latest plot at least vs_baseline_s ago (short lag at level-off)
        base = None
        for entry in reversed(altitudes):
            if time - entry[0] >= self.vs_baseline_s:
                base = entry
                break
        if base is not None:
            vertical = (plot.altitude_ft - base[1]) / (time - base[0]) * 60.0
            vertical = round(vertical / 100.0) * 100.0
        seen = replace(
            state,
            location=Location(plot.latitude, plot.longitude, plot.altitude_ft),
            heading=heading,
            ground_speed=speed,
            vertical_speed=vertical,
        )
        return _NetTrack(seen, time, plot.site, sigma, altitudes)

    def observe(self, truth: dict, time: float):
        observed, quality = {}, {}
        self.last_plots = []
        sites = self.sites
        for aircraft_id, state in truth.items():
            location = state.location
            geometry = self._geometry.get(aircraft_id)
            if geometry is None or time - geometry[0] >= self.geometry_refresh_s:
                geometry = (time, self.covering(location))
                self._geometry[aircraft_id] = geometry
                keep = {index for index, _b, _r in geometry[1]}
                sweeps = self._sweeps.setdefault(aircraft_id, {})
                for index in [i for i in sweeps if i not in keep]:
                    del sweeps[index]
            covering = geometry[1]
            sweeps = self._sweeps.setdefault(aircraft_id, {})
            track = self._tracks.get(aircraft_id)
            newest = None
            for index, bearing, _range in covering:
                sweep = sites[index].beam_sweep(time, bearing)
                last = sweeps.get(index)
                sweeps[index] = sweep
                if last is None or sweep <= last:
                    # just came into this site's cover: plotted on the next pass
                    continue
                made = self._plot(aircraft_id, state, index, sweep, time)
                if made is not None:
                    self.last_plots.append((aircraft_id, made[0]))
                    if newest is None or made[0].range_nm < newest[0].range_nm:
                        newest = made
            if track is None and newest is None and covering:
                # track initiation by the nearest covering site
                index, bearing, _range = min(covering, key=lambda c: c[2])
                made = self._plot(aircraft_id, state, index, sites[index].beam_sweep(time, bearing), time)
                if made is not None:
                    self.last_plots.append((aircraft_id, made[0]))
                    newest = made
            if newest is not None:
                track = self._update_track(aircraft_id, state, track, newest, time)
                self._tracks[aircraft_id] = track
            if track is None:
                continue
            age = time - track.plot_time
            if age > self.max_coast_s:
                del self._tracks[aircraft_id]
                continue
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
            quality[aircraft_id] = TrackQuality(
                "RADAR", age, track.sigma_nm, bool(covering), track.site, self.max_coast_s,
            )
        for store in (self._tracks, self._geometry, self._sweeps):
            for aircraft_id in [a for a in store if a not in truth]:
                del store[aircraft_id]
        return observed, quality


OBSERVATION_KINDS = ("RADAR_NET", "RADAR", "IDEAL")


def make_observation_model(kind: str, seed: int = 0, radar_sites=None):
    """
    RADAR_NET: long-range radar sites (radar_sites: records as kept in a
    session header; None: operations.radar_sites default list),
    RADAR: single-radar model of older sessions, otherwise IDEAL.
    """

    kind = (kind or "").upper()
    if kind == "RADAR_NET":
        from operations.radar_sites import load_radar_sites, sites_from_records

        sites = sites_from_records(radar_sites) if radar_sites else load_radar_sites()
        return RadarNetworkObservationModel(sites=sites, seed=seed)
    if kind == "RADAR":
        return RadarObservationModel(seed=seed)
    return PerfectObservationModel()
