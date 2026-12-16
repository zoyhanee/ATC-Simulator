"""
Observation models (ontology 05): what an agent perceives of the
ground truth.

PerfectObservationModel       - the ground truth itself: engine unit tests
                                without a session (no operational core)
RadarNetworkObservationModel  - MCRC picture from the long-range radar
                                sites ("RADAR_NET"), see below; the only
                                model of a session since phase 0-6b4b

The IDEAL (ground truth) and single RADAR observations of a session were
retired in phase 0-6b4b (truth bridge T19,
docs/architecture/21_phase0_engine_split.md): they gave the agents and the
console the simulated aircraft without the core's tracker. Session logs
recorded with them are not replayed.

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
  listed in last_plots after publish_plots() - the console's track history.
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

from dataclasses import dataclass
from typing import Any, Callable, ClassVar

from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from sim.radar_plots import RadarPlot  # noqa: F401  (re-exported; the console's track history)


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

    def publish_plots(self, truth: dict, time: float) -> None:
        """No radar: nothing for the simulator to send."""

    def track(self, truth: dict, time: float):
        quality = {i: TrackQuality("TRUTH", 0.0, 0.0, True) for i in truth}
        return dict(truth), quality

    def observe(self, truth: dict, time: float):
        return self.track(truth, time)


@dataclass
class RadarPlotting:
    """
    The simulator's half of the radar network (phase 0-6c5c): the
    simulated sites plot the simulated aircraft and send the plots
    (PlotBatch) on the bus; on a bus it announces its sites
    (SensorStatus, the console's radar sites, phase 0-4). It knows each
    aircraft's transponder code and Mode S address (set_transponders),
    and keeps the plots of the last publish_plots() (the console's track
    history) and the sites' detection geometry.
    """

    sites: tuple = ()
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    altitude_step_ft: float = 100.0
    geometry_refresh_s: float = 10.0      # which sites cover a target
    seed: int = 0
    bus: Any = None                       # set by the facade or attach_bus

    def __post_init__(self) -> None:
        from bus import topics
        from sim.radar_plots import RadarPlotGenerator

        self.generator = RadarPlotGenerator(
            sites=self.sites, range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            altitude_step_ft=self.altitude_step_ft, geometry_refresh_s=self.geometry_refresh_s, seed=self.seed,
        )
        self._plots_topic = topics.PLOTS
        self._announced = False

    def attach_bus(self, bus) -> None:
        """Plots travel on the engine's bus (InProcessBus or DdsBus); the sites are announced on it."""
        from bus import topics

        self.bus = bus
        for status in self.generator.sensor_status():     # the radar sites, for the console (phase 0-4)
            bus.publish(topics.SENSOR_STATUS, status)
        self._announced = True

    def detach_bus(self) -> None:
        """The engine ends on a bus that outlives it (phase 0-4d2): its radar sites go."""
        from bus import topics

        if self._announced:
            for status in self.generator.sensor_status():
                self.bus.dispose(topics.SENSOR_STATUS, status)
            self._announced = False

    def reset(self) -> None:
        self.generator.reset()

    @property
    def last_plots(self) -> list:
        """Plots of the last publish_plots(): (aircraft id, RadarPlot), the console's track history."""
        return self.generator.last_plots

    def set_transponders(self, transponder: Callable[[Any], int | None] | None,
                         mode_s: Callable[[Any], int | None] | None = None) -> None:
        """
        The Mode 3/A code each simulated aircraft's transponder replies
        with, and its own Mode S address (ADS-B traffic: its ICAO address;
        None: a simulated address).
        """

        self.generator.transponder = transponder
        self.generator.mode_s = mode_s

    def publish_plots(self, truth: dict, time: float) -> None:
        """The sites' plots of the simulated aircraft (`truth`) at `time`, as a PlotBatch on the bus."""
        self.bus.publish(self._plots_topic, self.generator.generate(truth, time, tick=round(time)))

    # -- geometry (simulated sites) --------------------------------------

    def site_geometry(self, index: int, location: Location) -> tuple[float, float]:
        """(range NM, bearing deg) of a target from a site."""
        return self.generator.site_geometry(index, location)

    def covering(self, location: Location) -> list[tuple[int, float, float]]:
        """Sites that can plot a target here: (index, bearing, range)."""
        return self.generator.covering(location)

    def sigma_at(self, range_nm: float) -> float:
        return self.generator.sigma_at(range_nm)


@dataclass
class RadarPicture:
    """
    The core's half of the radar network (phase 0-6c5c): its tracker
    takes the plots that come on the bus and builds the system tracks,
    and the picture is the per-flight observation from them (correlated
    by the SSR code, or identified as an ADS-B flight by the Mode S
    address) and the core's flight data (set_flight_data). It knows the
    sites from the same site records the simulator plots with
    (operations.radar_sites.sensor_statuses), not from the simulator.

    Truth bridge left: T1 for runs without flight plans (T9,
    docs/architecture/21 section 5) - `aircraft_of` (Mode S address ->
    simulated aircraft) is given only in one process, by the facade.
    """

    sites: tuple = ()
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    max_coast_s: float = 36.0             # three rotations without a plot
    vs_baseline_s: float = 8.0
    bus: Any = None                       # None: an InProcessBus of its own until attach_bus
    # T1: the simulated aircraft of a Mode S address (one process, runs without flight plans only)
    aircraft_of: Callable[[int], Any] | None = None

    def __post_init__(self) -> None:
        from bus import topics
        from core.tracker import RadarTracker
        from operations.radar_sites import sensor_statuses

        self.tracker = RadarTracker(
            range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            max_coast_s=self.max_coast_s, vs_baseline_s=self.vs_baseline_s,
        )
        self.tracker.set_sensors(sensor_statuses(self.sites))
        self._tracks_topic = topics.SYSTEM_TRACKS
        if self.bus is None:
            from bus import InProcessBus

            self.bus = InProcessBus()     # until attached to an engine's bus
        self._plots = self.bus.reader(topics.PLOTS)
        self.flight_id = None
        self.cleared_of = None
        self.ended = None
        self.adsb_flight = None
        self.callsign_of = None
        # tracks per track(): correlated with a plan / uncorrelated (ADS-B flight, or T1 without
        # flight data) / dropped without a flight the core knows
        self.correlated = 0
        self.uncorrelated = 0
        self.unidentified = 0

    def attach_bus(self, bus) -> None:
        """The plots come on the engine's bus (InProcessBus or DdsBus) instead of the facade's own."""
        from bus import topics

        self._plots.close()               # no longer read on the bus it was built with
        self.bus = bus
        self._plots = bus.reader(topics.PLOTS)

    def detach_bus(self) -> None:
        """The engine ends on a bus that outlives it (phase 0-4d2): plots no longer read."""
        self._plots.close()

    def reset(self) -> None:
        self.tracker.reset()
        self._plots.take()
        self.correlated = self.uncorrelated = self.unidentified = 0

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

    def track(self, truth: dict, time: float):
        """
        The plots that came on the bus update the tracker, and the picture
        is built from the system tracks and the core's flight data.
        `truth` is read only for the runs without flight plans (T1: a
        track observed as its aircraft, engine unit tests).
        """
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
                # T1, runs without flight plans (T9): the track is observed as its aircraft
                aircraft_id = self.aircraft_of(address) if self.aircraft_of is not None else None
                if aircraft_id not in truth:
                    dropped.append(address)
                    continue
                self.uncorrelated += 1
            # surveillance from the track, cleared values and fuel from the core's flight data (0-3b);
            # a flight without flight data (live ADS-B, runs without plans) shows none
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


@dataclass
class RadarNetworkObservationModel:
    """
    Facade over the observation boundary (phase 0-2 slice A,
    docs/architecture/21_phase0_engine_split.md):

        ground truth -> RadarPlotting (sim.radar_plots) -> PlotBatch
        -> message bus -> RadarPicture (core.tracker) -> system tracks

    Since phase 0-6c5c it is two objects, one for each side, built from
    the same site records: `plotting` (the simulator's: plots, the
    transponders, the sites' geometry) and `picture` (the core's: the
    tracker, the flight data, the per-flight observation). The engine
    calls each side's half; the earlier API (observe, last_plots,
    covering, in_coverage, site_geometry, sigma_at, sites, generator,
    tracker) stays for the scenarios (the sites), a model used without
    an engine and tests.
    observe() makes both calls. In one process the facade gives the
    core's half the simulator's address -> aircraft map for the runs
    without flight plans (truth bridge T1, T9 - docs/architecture/21
    section 5).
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
    # the core's tracker publishes the system tracks itself (the engine does it for the other models)
    publishes_system_tracks: ClassVar[bool] = True

    def __post_init__(self) -> None:
        from bus import InProcessBus

        bus = InProcessBus()             # until the halves are attached to an engine's bus
        self.plotting = RadarPlotting(
            sites=self.sites, range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            altitude_step_ft=self.altitude_step_ft, geometry_refresh_s=self.geometry_refresh_s, seed=self.seed,
            bus=bus,
        )
        self.picture = RadarPicture(
            sites=self.sites, range_sigma_nm=self.range_sigma_nm, azimuth_sigma_deg=self.azimuth_sigma_deg,
            max_coast_s=self.max_coast_s, vs_baseline_s=self.vs_baseline_s, bus=bus,
            aircraft_of=self.plotting.generator.aircraft_of,
        )

    @property
    def bus(self):
        """The bus the core's half reads the plots on (the model's own, or the engine's once attached)."""
        return self.picture.bus

    @property
    def generator(self):
        return self.plotting.generator

    @property
    def tracker(self):
        return self.picture.tracker

    @property
    def correlated(self) -> int:
        return self.picture.correlated

    @property
    def uncorrelated(self) -> int:
        return self.picture.uncorrelated

    @property
    def unidentified(self) -> int:
        return self.picture.unidentified

    def attach_bus(self, bus) -> None:
        """Both halves on the engine's bus."""
        self.picture.attach_bus(bus)
        self.plotting.attach_bus(bus)

    def detach_bus(self) -> None:
        self.plotting.detach_bus()
        self.picture.detach_bus()

    @property
    def last_plots(self) -> list:
        """Plots of the last publish_plots(): (aircraft id, RadarPlot), the console's track history."""
        return self.plotting.last_plots

    def reset(self) -> None:
        self.plotting.reset()
        self.picture.reset()

    # -- geometry (simulated sites) --------------------------------------

    def site_geometry(self, index: int, location: Location) -> tuple[float, float]:
        """(range NM, bearing deg) of a target from a site."""
        return self.plotting.site_geometry(index, location)

    def covering(self, location: Location) -> list[tuple[int, float, float]]:
        """Sites that can plot a target here: (index, bearing, range)."""
        return self.plotting.covering(location)

    def in_coverage(self, location: Location) -> bool:
        return bool(self.plotting.covering(location))

    def sigma_at(self, range_nm: float) -> float:
        return self.plotting.sigma_at(range_nm)

    # -- observation -----------------------------------------------------

    def set_flight_data(self, *args, **kwargs) -> None:
        """The core's flight data (RadarPicture.set_flight_data)."""
        self.picture.set_flight_data(*args, **kwargs)

    def set_transponders(self, transponder, mode_s=None) -> None:
        """The simulated aircraft's transponders (RadarPlotting.set_transponders)."""
        self.plotting.set_transponders(transponder, mode_s)

    def publish_plots(self, truth: dict, time: float) -> None:
        """The simulator's half: the sites' plots of the simulated aircraft on the bus."""
        self.plotting.publish_plots(truth, time)

    def track(self, truth: dict, time: float):
        """The core's half: the plots on the bus -> the picture."""
        return self.picture.track(truth, time)

    def observe(self, truth: dict, time: float):
        """Both halves in one call (a model without an engine, tests): the plots, then the core's picture."""
        self.publish_plots(truth, time)
        return self.track(truth, time)


OBSERVATION_KINDS = ("RADAR_NET",)


def make_observation_model(kind: str, seed: int = 0, radar_sites=None):
    """
    The observation model of a session: RADAR_NET, the long-range radar
    sites (radar_sites: records as kept in a session header; None:
    operations.radar_sites default list). The IDEAL and single RADAR
    observations were retired (phase 0-6b4b): ValueError.
    """

    kind = (kind or "").upper()
    if kind != "RADAR_NET":
        raise ValueError(f"observation {kind or 'IDEAL'!r} was retired (phase 0-6b4b): only RADAR_NET")
    from operations.radar_sites import load_radar_sites, sites_from_records

    sites = sites_from_records(radar_sites) if radar_sites else load_radar_sites()
    return RadarNetworkObservationModel(sites=sites, seed=seed)
