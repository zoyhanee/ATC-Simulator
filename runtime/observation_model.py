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

RadarNetworkObservationModel (multi-radar; since phase 0-2 a facade over
sim.radar_plots -> PlotBatch -> core.tracker, docs/architecture/21):

* every site (operations.radar_sites: position, height, range,
  rotation, phase) plots a target once per antenna rotation, when its
  beam passes the target's bearing - if the target is within range,
  above the radar horizon (4/3 earth) and outside the cone of
  silence. Sites are not synchronised, so where several sites overlap
  the picture is refreshed several times per rotation.
* the system track takes the newest plot of any site (position with
  range / azimuth noise of that site, Mode C altitude, vertical speed
  from the latest plot at least 8 s older; heading and ground speed
  estimated from the plot positions, phase 0-3d, 0 until then:
  TrackQuality.velocity_known); a track without a
  plot for max_coast_s is dropped. A new target is first plotted when a
  site's beam passes it.
* the track of a flight the core has ended (flight terminated, mission
  completed) goes at once; any other correlated track coasts until
  max_coast_s (phase 0-3d, T4).
* every plot (time, position, site, range / bearing from the site) is
  listed in last_plots after observe() - the console's track history.
* the core numbers its tracks and correlates them with the flight plans
  by the SSR code (phase 0-3a); a correlated track is observed as its
  flight. An uncorrelated track is observed as the ADS-B flight of its
  Mode S address (operations.adsb, from the AdsbBatch reports, phase
  0-3e); a track with neither a flight plan nor an ADS-B identity is
  not shown (counted in `unidentified`).
* flight data (cleared values, fuel) is the core's flight data
  (core.flight_data, phase 0-3b), not a copy of the aircraft: a flight
  on its route or in a hold has no selected heading, a flight without
  flight data (live ADS-B traffic) none at all.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field, replace
from typing import Any, Callable, ClassVar
from uuid import UUID

from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import destination, distance_nm, initial_bearing_deg
from knowledge.location import Location
from sim.radar_plots import RadarPlot  # noqa: F401  (re-exported; the console's track history)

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
    track_number: int = 0        # system track number (0: none)
    mode3a: int = 0              # Mode 3/A code of the track (0: none)
    callsign: str = ""           # correlated flight plan ("": uncorrelated)
    velocity_known: bool = True  # False: heading / ground speed not yet estimated (new radar track, 0-3d)

    @property
    def confidence(self) -> float:
        """1.0 fresh plot ... 0.0 about to be dropped."""
        return max(0.0, 1.0 - self.age_s / self.coast_s) if self.source == "RADAR" else 1.0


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
class RadarNetworkObservationModel:
    """
    Facade over the observation boundary (phase 0-2 slice A,
    docs/architecture/21_phase0_engine_split.md):

        ground truth -> sim.radar_plots.RadarPlotGenerator -> PlotBatch
        -> message bus -> core.tracker.RadarTracker -> system tracks

    The public API (observe, last_plots, covering, in_coverage,
    site_geometry, sigma_at, sites) is unchanged. observe() builds the
    per-flight observation from the core's tracks (correlated by the SSR
    code, or identified as an ADS-B flight by the Mode S address) and the
    core's flight data (set_flight_data). Truth bridge left: T1 for
    scenarios without flight plans (T9) - docs/architecture/21 section 5.
    """

    sites: tuple = ()
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    altitude_step_ft: float = 100.0
    max_coast_s: float = 36.0             # three rotations without a plot
    geometry_refresh_s: float = 10.0      # which sites cover a target
    vs_baseline_s: float = 8.0
    seed: int = 0
    name: str = "RADAR_NET"
    bus: Any = None                       # message bus (default: an InProcessBus of its own)
    # the core's tracker publishes the system tracks itself (the engine does it for the other models)
    publishes_system_tracks: ClassVar[bool] = True

    def __post_init__(self) -> None:
        from bus import InProcessBus, topics
        from core.tracker import RadarTracker
        from sim.radar_plots import RadarPlotGenerator

        self.generator = RadarPlotGenerator(
            sites=self.sites, range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            altitude_step_ft=self.altitude_step_ft, geometry_refresh_s=self.geometry_refresh_s, seed=self.seed,
        )
        self.tracker = RadarTracker(
            range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            max_coast_s=self.max_coast_s, vs_baseline_s=self.vs_baseline_s,
        )
        self.tracker.set_sensors(self.generator.sensor_status())
        if self.bus is None:
            self.bus = InProcessBus()
        self._plots_topic = topics.PLOTS
        self._tracks_topic = topics.SYSTEM_TRACKS
        self._plots = self.bus.reader(topics.PLOTS)
        self.flight_id = None
        self.cleared_of = None
        self.ended = None
        self.adsb_flight = None
        self.callsign_of = None
        # tracks per observe(): correlated with a plan / uncorrelated (ADS-B flight, or T1 without
        # flight data) / dropped without a flight the core knows
        self.correlated = 0
        self.uncorrelated = 0
        self.unidentified = 0

    def attach_bus(self, bus) -> None:
        """Plots travel on the engine's bus (InProcessBus or DdsBus) instead of an own one."""
        from bus import topics

        self.bus = bus
        self._plots = bus.reader(topics.PLOTS)
        for status in self.generator.sensor_status():     # the radar sites, for the console (phase 0-4)
            bus.publish(topics.SENSOR_STATUS, status)

    def detach_bus(self) -> None:
        """The engine ends on a bus that outlives it (phase 0-4d2): its radar sites go, plots no longer read."""
        from bus import topics

        for status in self.generator.sensor_status():
            self.bus.dispose(topics.SENSOR_STATUS, status)
        self._plots.close()

    @property
    def last_plots(self) -> list:
        """Plots of the last observe(): (aircraft id, RadarPlot), the console's track history."""
        return self.generator.last_plots

    def reset(self) -> None:
        self.generator.reset()
        self.tracker.reset()
        self._plots.take()
        self.correlated = self.uncorrelated = self.unidentified = 0

    # -- geometry (simulated sites) --------------------------------------

    def site_geometry(self, index: int, location: Location) -> tuple[float, float]:
        """(range NM, bearing deg) of a target from a site."""
        return self.generator.site_geometry(index, location)

    def covering(self, location: Location) -> list[tuple[int, float, float]]:
        """Sites that can plot a target here: (index, bearing, range)."""
        return self.generator.covering(location)

    def in_coverage(self, location: Location) -> bool:
        return bool(self.generator.covering(location))

    def sigma_at(self, range_nm: float) -> float:
        return self.generator.sigma_at(range_nm)

    # -- observation -----------------------------------------------------

    def set_flight_data(self, flight_plans: dict | None, flight_id: Callable[[str], Any] | None,
                        cleared_of: Callable[[Any], Any] | None = None,
                        ended: Callable[[Any], bool] | None = None,
                        adsb_flight: Callable[[int], Any] | None = None,
                        callsign_of: Callable[[Any], str] | None = None) -> None:
        """
        Core flight data (phase 0-3): the flight plans' SSR codes
        {code: callsign} and the core's flight id of a callsign for the
        correlation (without them every track stays uncorrelated), and
        the flight's cleared values / fuel estimate (core.flight_data:
        cleared_of(flight id) -> FlightClearance or None), whether the
        core has ended a flight (ended(flight id): its track goes at once),
        and the core's ADS-B flight of a Mode S address (adsb_flight(address)
        -> flight id or None, operations.adsb, phase 0-3e) and the
        callsign of a flight id, which the system track of an ADS-B
        flight carries (phase 0-4: a console finds its strip by it).
        """

        self.tracker.set_flight_plans(flight_plans if flight_plans is not None else {})
        self.flight_id = flight_id
        self.cleared_of = cleared_of
        self.ended = ended
        self.adsb_flight = adsb_flight
        self.callsign_of = callsign_of

    def set_transponders(self, transponder: Callable[[Any], int | None] | None,
                         mode_s: Callable[[Any], int | None] | None = None) -> None:
        """
        Simulator side: the Mode 3/A code each simulated aircraft's
        transponder replies with, and its own Mode S address (ADS-B
        traffic: its ICAO address; None: a simulated address).
        """

        self.generator.transponder = transponder
        self.generator.mode_s = mode_s

    def observe(self, truth: dict, time: float):
        self.bus.publish(self._plots_topic, self.generator.generate(truth, time, tick=round(time)))
        for batch in self._plots.take():
            self.tracker.update(batch)

        # A correlated track is the flight of its plan (flight id from the core's flight data),
        # an uncorrelated one the core's ADS-B flight of its Mode S address (phase 0-3e).
        observed, quality = {}, {}
        flight_id = self.flight_id
        ended = self.ended
        adsb_flight = self.adsb_flight
        dropped = []
        names = {}                        # uncorrelated tracks identified as an ADS-B flight
        for address, track in self.tracker.tracks.items():
            if track.callsign and flight_id is not None:
                aircraft_id = flight_id(track.callsign)
                if ended is not None and ended(aircraft_id):
                    dropped.append(address)       # the core ended the flight (T4 removed, 0-3d)
                    continue
                self.correlated += 1
            elif flight_id is not None:
                # no flight plan: an ADS-B flight, or no flight the core knows - the track goes at
                # once (every simulated aircraft has a plan or an ADS-B identity; T1 removed)
                aircraft_id = adsb_flight(address) if adsb_flight is not None else None
                if aircraft_id is None:
                    dropped.append(address)
                    self.unidentified += 1
                    continue
                if self.callsign_of is not None:
                    names[address] = self.callsign_of(aircraft_id)
                self.uncorrelated += 1
            else:
                # T1, scenarios without flight plans (T9): the track is observed as its aircraft
                aircraft_id = self.generator.aircraft_of(address)
                if aircraft_id not in truth:
                    dropped.append(address)
                    continue
                self.uncorrelated += 1
            # surveillance from the track, cleared values and fuel from the core's flight data (0-3b);
            # a flight without flight data (live ADS-B, scenarios without plans) shows none
            cleared = self.cleared_of(aircraft_id) if self.cleared_of is not None else None
            observed[aircraft_id] = AircraftState(
                location=Location(track.latitude, track.longitude, track.altitude_ft),
                heading=track.heading_deg,
                ground_speed=track.ground_speed_kt,
                vertical_speed=track.vertical_speed_fpm,
                target_heading=None if cleared is None else cleared.heading,
                target_altitude=None if cleared is None else cleared.altitude,
                target_speed=None if cleared is None else cleared.speed_kt,
                target_mach=None if cleared is None else cleared.mach,
                cruise_speed=False if cleared is None else cleared.cruise_speed,
                turn_direction=None if cleared is None else cleared.turn_direction,
                fuel_minutes=None if cleared is None else cleared.fuel_min,
            )
            quality[aircraft_id] = TrackQuality(
                "RADAR", time - track.plot_time, track.sigma_nm,
                self.tracker.in_coverage(track, time), track.site, self.max_coast_s,
                track.track_number, track.mode3a, track.callsign, track.velocity_known,
            )
        self.tracker.drop(dropped)
        # the system tracks the core keeps, after the drop (a console sees what the observation sees)
        if self.bus.has_readers(self._tracks_topic):
            self.bus.publish(self._tracks_topic, self.tracker.batch(round(time), time, names))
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
