"""
Simulated long-range radar sites - simulator side of the observation
boundary (docs/architecture/21_phase0_engine_split.md, slice A).

Turns the ground truth into radar plots, one PlotBatch message per tick
(ASTERIX CAT048 subset, interfaces/atc.idl). The operational core sees
only these plots (core.tracker).

* every site (operations.radar_sites: position, height, range, rotation,
  phase) plots a target once per antenna rotation, when its beam passes
  the target's bearing - if the target is within range, above the radar
  horizon (4/3 earth) and outside the cone of silence;
* a plot carries the position with the range / azimuth noise of that
  site, Mode C altitude (100 ft) and the Mode S EHS altitude rate
  (BDS 6,0 in CAT048 I048/250: a sensor value, not a truth bridge -
  phase 0-6b1, T6). Like CAT048 it carries no heading or
  ground speed (phase 0-3d, T7: the PlotBatch columns are sent as 0;
  the core tracker estimates them from the positions);
* a target is first plotted when a covering site's beam next passes it
  (phase 0-3d, T5: no immediate plot for track initiation);
* every target replies with a Mode S address, the key the core tracker
  files its tracks under: an ADS-B aircraft its ICAO address (the core
  identifies its track by it, phase 0-3e), any other target a simulated
  address given in order of its first plot.

The noise is drawn from a generator seeded with (seed, aircraft id,
site, rotation number), so a session replays to the same plots.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Callable
from uuid import UUID

from bus import v1
from knowledge.geodesy import destination, distance_nm, initial_bearing_deg
from knowledge.location import Location

SIM_SAC = 0                       # System Area Code of the simulated sites
SIM_ADDRESS_BASE = 0x2000000      # Mode S addresses given to simulated targets: above the ICAO and NON_ICAO ranges


@dataclass(frozen=True, slots=True)
class RadarPlot:
    """One detection: a site's beam passed the target (console track history)."""
    time: float
    latitude: float
    longitude: float
    altitude_ft: float
    site: str | None          # code of the site that made the plot
    range_nm: float | None    # from the site
    bearing_deg: float | None # from the site


class _Columns:
    """PlotBatch columns, filled plot by plot."""

    NAMES = ("sac", "sic", "detect_time_s", "rho_nm", "theta_deg", "lat_deg", "lon_deg", "mode3a", "mode_c_ft",
             "mode_s", "valid", "heading_deg", "ground_speed_kt", "vertical_rate_fpm")

    def __init__(self) -> None:
        for name in self.NAMES:
            setattr(self, name, [])

    def batch(self, tick: int, time: float) -> v1.PlotBatch:
        return v1.PlotBatch(stamp=v1.Stamp(tick=tick, time_s=time), **{n: getattr(self, n) for n in self.NAMES})


@dataclass
class RadarPlotGenerator:
    sites: tuple = ()
    range_sigma_nm: float = 0.03          # ASSUMED plot accuracy
    azimuth_sigma_deg: float = 0.03
    altitude_step_ft: float = 100.0
    geometry_refresh_s: float = 10.0      # which sites cover a target
    seed: int = 0
    sac: int = SIM_SAC
    # plots of the last generate() (aircraft id, RadarPlot): console track history until 0-4
    last_plots: list = field(default_factory=list)
    _geometry: dict = field(default_factory=dict)   # id -> (time, [(site index, bearing, range)])
    _sweeps: dict = field(default_factory=dict)     # id -> {site index: last sweep}
    _addresses: dict = field(default_factory=dict)  # id -> Mode S address
    _by_address: dict = field(default_factory=dict) # Mode S address -> id
    # aircraft id -> Mode 3/A code its transponder replies with (None: no code), set by the simulator
    transponder: Callable[[UUID], int | None] | None = None
    # aircraft id -> its own Mode S address (ICAO address of ADS-B traffic; None: a simulated one)
    mode_s: Callable[[UUID], int | None] | None = None
    _next_sim_address: int = SIM_ADDRESS_BASE

    def __post_init__(self) -> None:
        self._locations = [Location(s.latitude, s.longitude) for s in self.sites]

    def reset(self) -> None:
        self._geometry.clear()
        self._sweeps.clear()
        self._addresses.clear()
        self._by_address.clear()
        self._next_sim_address = SIM_ADDRESS_BASE
        self.last_plots = []

    # -- sites -----------------------------------------------------------

    def sic_of(self, index: int) -> int:
        return index + 1

    def sensor_status(self) -> list[v1.SensorStatus]:
        return [
            v1.SensorStatus(
                sac=self.sac, sic=self.sic_of(i), code=s.code, name=s.name, lat_deg=s.latitude, lon_deg=s.longitude,
                elevation_m=s.elevation_m, antenna_m=s.antenna_m, range_nm=s.range_nm, rotation_s=s.rotation_s,
                phase_s=s.phase, max_elevation_deg=s.max_elevation_deg, operational=True,
            )
            for i, s in enumerate(self.sites)
        ]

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

    def cached_covering(self, aircraft_id: UUID) -> list:
        """Covering sites as last computed for this target (refreshed every geometry_refresh_s)."""
        geometry = self._geometry.get(aircraft_id)
        return geometry[1] if geometry is not None else []

    def sigma_at(self, range_nm: float) -> float:
        cross = range_nm * math.radians(self.azimuth_sigma_deg)
        return math.hypot(self.range_sigma_nm, cross)

    def address_of(self, aircraft_id: UUID) -> int | None:
        return self._addresses.get(aircraft_id)

    def _address_for(self, aircraft_id: UUID) -> int:
        own = self.mode_s(aircraft_id) if self.mode_s is not None else None
        if own is not None:
            return own
        address = self._next_sim_address
        while address in self._by_address:
            address += 1
        self._next_sim_address = address + 1
        return address

    def aircraft_of(self, address: int) -> UUID | None:
        """Truth bridge T1, scenarios without flight plans only (T9): the simulated aircraft of a Mode S address."""
        return self._by_address.get(address)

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
        plot = RadarPlot(time, position.latitude, position.longitude, altitude, site.code,
                         round(range_nm, 2), round(bearing, 1))
        return plot, range_nm, bearing

    def _emit(self, cols: _Columns, aircraft_id: UUID, state, index: int, made) -> None:
        plot, range_nm, bearing = made
        address = self._addresses.get(aircraft_id)
        if address is None:
            address = self._address_for(aircraft_id)
            self._addresses[aircraft_id] = address
            self._by_address[address] = aircraft_id
        cols.sac.append(self.sac)
        cols.sic.append(self.sic_of(index))
        cols.detect_time_s.append(plot.time)
        cols.rho_nm.append(range_nm)
        cols.theta_deg.append(bearing)
        cols.lat_deg.append(plot.latitude)
        cols.lon_deg.append(plot.longitude)
        code = self.transponder(aircraft_id) if self.transponder is not None else None
        cols.mode3a.append(code or 0)
        cols.mode_c_ft.append(int(plot.altitude_ft))
        cols.mode_s.append(address)
        cols.valid.append(v1.PLOT_MODEC_VALID | v1.PLOT_MODES_VALID | (v1.PLOT_MODE3A_VALID if code else 0))
        cols.heading_deg.append(0.0)          # not in a CAT048 plot (T7)
        cols.ground_speed_kt.append(0.0)
        cols.vertical_rate_fpm.append(state.vertical_speed)   # Mode S EHS altitude rate (BDS 6,0), a sensor value
        self.last_plots.append((aircraft_id, plot))

    def generate(self, truth: dict, time: float, tick: int = 0) -> v1.PlotBatch:
        """Plots of this tick for the ground-truth states {aircraft id: AircraftState}."""
        self.last_plots = []
        cols = _Columns()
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
            for index, bearing, _range in covering:
                sweep = sites[index].beam_sweep(time, bearing)
                last = sweeps.get(index)
                sweeps[index] = sweep
                if last is None or sweep <= last:
                    # just came into this site's cover: plotted on the next pass
                    continue
                made = self._plot(aircraft_id, state, index, sweep, time)
                if made is not None:
                    self._emit(cols, aircraft_id, state, index, made)
        for store in (self._geometry, self._sweeps):
            for aircraft_id in [a for a in store if a not in truth]:
                del store[aircraft_id]
        return cols.batch(tick, time)
