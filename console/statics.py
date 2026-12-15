"""
Static data a console builds from the same data files as the simulator
(phase 0-4d, docs/architecture/21_phase0_engine_split.md section 14.6).

The bus carries what changes; what does not change comes from the data
files both sides read:

* the airspace (bases, MOAs and test areas, WAO positions, chart,
  ADIZ): `build_airspace` with the MOAs and test areas the session's
  `SessionInfo` names;
* the radar sites: the session's `SensorStatus` messages (the default
  site list when the session has none, as before: an IDEAL picture);
* a base's runway in use: the chart's runway direction of the label in
  its `AerodromeState`, with that message's wind.

It imports the static-data loaders only (`operations.data.korea_mcrc`,
`operations.adiz`, `operations.runway`, `operations.radar_sites`), never
the core's or the simulator's state.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from operations.adiz import build_adiz_zones
from operations.data.korea_mcrc import build_airspace
from operations.radar_sites import RadarSite, load_radar_sites
from operations.runway import RunwayDirection, SurfaceWind, find_direction


@lru_cache(maxsize=8)
def _airspace(moas: tuple[str, ...], test_areas: tuple[str, ...]):
    return build_airspace(list(moas), list(test_areas) or None)


@lru_cache(maxsize=1)
def _default_sites() -> tuple:
    try:
        return tuple(load_radar_sites())
    except (OSError, ValueError, KeyError):
        return ()


@dataclass(frozen=True, slots=True)
class ConsoleRunway:
    """A base's runway in use as the console draws it (same names as operations.runway.RunwayState)."""

    base_id: str
    active: RunwayDirection | None
    manual: bool
    wind: SurfaceWind


class ConsoleStatics:
    """The static data of the current session; `update(session)` rebuilds it when the session names other areas."""

    def __init__(self) -> None:
        self._key: tuple | None = None
        self._directions: dict[tuple[str, str], RunwayDirection | None] = {}
        self.airspace = None
        self.adiz_zones: list = []

    def update(self, session) -> bool:
        """Follow the picture's SessionInfo (None: no session yet); whether the airspace changed."""
        key = None if session is None else (tuple(session.moas or ()), tuple(session.test_areas or ()))
        if key == self._key:
            return False
        self._key = key
        self._directions.clear()
        self.airspace = _airspace(*key) if key is not None else None
        self.adiz_zones = build_adiz_zones(self.airspace.adiz) if self.airspace is not None else []
        return True

    def aerodrome_for(self, base_id: str):
        """The chart aerodrome of a base (None: unknown base or no chart)."""
        airspace = self.airspace
        base = airspace.bases.get(base_id) if airspace is not None else None
        if base is None or airspace.chart is None or not base.icao:
            return None
        return airspace.chart.aerodromes.get(base.icao)

    def runway(self, state) -> ConsoleRunway:
        """A base's AerodromeState with its runway direction from the chart."""
        key = (state.base_id, state.active_runway)
        if key not in self._directions:
            aerodrome = self.aerodrome_for(state.base_id)
            self._directions[key] = (find_direction(aerodrome, state.active_runway)
                                     if aerodrome is not None and state.active_runway else None)
        active = self._directions[key]
        return ConsoleRunway(state.base_id, active, state.manual,
                             SurfaceWind(state.wind_direction_deg, state.wind_speed_kt))

    @staticmethod
    def radar_sites(sensors) -> tuple:
        """
        The session's radar sites (SensorStatus messages by (sac, sic)),
        in the order they came; the default site list when there are none.
        """
        if not sensors:
            return _default_sites()
        names = {site.code: site.name_en for site in _default_sites()}
        return tuple(
            RadarSite(
                code=s.code, name=s.name, latitude=s.lat_deg, longitude=s.lon_deg, elevation_m=s.elevation_m,
                antenna_m=s.antenna_m, range_nm=s.range_nm, rotation_s=s.rotation_s, phase_s=s.phase_s,
                name_en=names.get(s.code, ""), max_elevation_deg=s.max_elevation_deg,
            )
            for s in sensors.values()
        )
