"""
Long-range air-defence radar sites feeding the MCRC picture.

The default list (operations/data/radar_sites.json) holds only sites
named in public sources, placed on the summit of the named mountain
(public map data, some approximate). Instrumented range, rotation
period and antenna height are ASSUMED typical values.

Real site data is kept out of this public module: put it in
operations/data/radar_sites.local.json (git-ignored) or name a file
with the ATC_SIM_RADAR_SITES environment variable; either replaces the
default list. Same format: {"sites": [{"code", "name", "lat", "lon",
"elevation_m", ...}], "defaults": {...}}.

Detection geometry (used on the simulator side, sim.radar_plots via
runtime.observation_model.RadarPlotting):

* radar horizon with the 4/3 earth radius: 1.23 * (sqrt(h_radar_ft) +
  sqrt(h_target_ft)) NM - low targets far away are below the horizon.
  Terrain masking (blind areas behind ridges) is not modelled.
* instrumented range (range_nm)
* cone of silence: nothing above max_elevation_deg over the site
"""

from __future__ import annotations

import json
import math
import os
import random
from dataclasses import dataclass, field

DATA = os.path.join(os.path.dirname(__file__), "data", "radar_sites.json")
LOCAL = os.path.join(os.path.dirname(__file__), "data", "radar_sites.local.json")
FT_PER_M = 3.28084
FT_PER_NM = 6076.12


@dataclass(frozen=True)
class RadarSite:
    code: str
    name: str
    latitude: float
    longitude: float
    elevation_m: float
    antenna_m: float = 20.0
    range_nm: float = 250.0
    rotation_s: float = 12.0
    phase_s: float | None = None     # None: fixed pseudo-random offset per code
    name_en: str = ""
    position: str = "approx"         # how the position is known
    max_elevation_deg: float = 40.0
    _phase: float = field(default=0.0, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        phase = self.phase_s
        if phase is None:
            # antennas are not synchronised: a fixed offset per site
            phase = random.Random(f"radar-phase:{self.code}").uniform(0.0, self.rotation_s)
        # millisecond steps: the value recorded with a session is exact
        object.__setattr__(self, "_phase", round(float(phase) % self.rotation_s, 3))

    @property
    def phase(self) -> float:
        """Time (s) the antenna points north in the first rotation."""
        return self._phase

    @property
    def height_ft(self) -> float:
        return (self.elevation_m + self.antenna_m) * FT_PER_M

    def horizon_nm(self, altitude_ft: float) -> float:
        """Radar horizon for a target at altitude_ft (4/3 earth)."""
        return 1.23 * (math.sqrt(self.height_ft) + math.sqrt(max(0.0, altitude_ft)))

    def detects(self, range_nm: float, altitude_ft: float) -> bool:
        """Within range, above the radar horizon, outside the cone of silence."""
        if range_nm > self.range_nm or range_nm > self.horizon_nm(altitude_ft):
            return False
        rise_ft = altitude_ft - self.height_ft
        if rise_ft > 0.0:
            elevation = math.degrees(math.atan2(rise_ft, max(range_nm, 1e-6) * FT_PER_NM))
            if elevation > self.max_elevation_deg:
                return False
        return True

    def beam_sweep(self, time: float, bearing_deg: float) -> int:
        """Number of the antenna rotation whose beam passed bearing_deg last."""
        rotation = self.rotation_s
        return math.floor((time - self._phase - bearing_deg / 360.0 * rotation) / rotation)

    def label(self) -> str:
        return f"{self.code} {self.name}"

    def to_record(self) -> dict:
        return {
            "code": self.code, "name": self.name, "name_en": self.name_en,
            "lat": self.latitude, "lon": self.longitude, "elevation_m": self.elevation_m,
            "antenna_m": self.antenna_m, "range_nm": self.range_nm, "rotation_s": self.rotation_s,
            "phase_s": self._phase, "position": self.position,
            "max_elevation_deg": self.max_elevation_deg,
        }

    @classmethod
    def from_record(cls, record: dict, defaults: dict | None = None) -> "RadarSite":
        merged = dict(defaults or {})
        merged.update(record)
        return cls(
            code=str(merged["code"]),
            name=str(merged.get("name", merged["code"])),
            latitude=float(merged["lat"]),
            longitude=float(merged["lon"]),
            elevation_m=float(merged.get("elevation_m", 0.0)),
            antenna_m=float(merged.get("antenna_m", 20.0)),
            range_nm=float(merged.get("range_nm", 250.0)),
            rotation_s=float(merged.get("rotation_s", 12.0)),
            phase_s=None if merged.get("phase_s") is None else float(merged["phase_s"]),
            name_en=str(merged.get("name_en", "")),
            position=str(merged.get("position", "approx")),
            max_elevation_deg=float(merged.get("max_elevation_deg", 40.0)),
        )


def sites_path() -> str:
    override = os.environ.get("ATC_SIM_RADAR_SITES")
    if override:
        return override
    return LOCAL if os.path.exists(LOCAL) else DATA


def load_radar_sites(path: str | None = None) -> tuple[RadarSite, ...]:
    with open(path or sites_path(), encoding="utf-8") as handle:
        data = json.load(handle)
    defaults = data.get("defaults") or {}
    return tuple(RadarSite.from_record(record, defaults) for record in data["sites"])


def sites_from_records(records) -> tuple[RadarSite, ...]:
    """Sites recorded with a session (header) - exactly as they were."""
    return tuple(RadarSite.from_record(record) for record in records)


# The site network's identification on the bus (ASTERIX SAC / SIC): both sides of the observation
# boundary name a site by it - the simulator's plots carry it, the core's tracker files the plots by it.
SITE_SAC = 0                       # System Area Code of the site network


def sic_of(index: int) -> int:
    """System Identification Code of the site at `index` in the network's list."""
    return index + 1


def sensor_statuses(sites, sac: int = SITE_SAC) -> list:
    """
    The SensorStatus messages of a site network (interfaces/atc.idl):
    what the simulator announces of its sites (console, phase 0-4) and
    what the core's tracker knows of them (phase 0-6c5c) - built from
    the same site records on either side.
    """
    from bus import v1

    return [
        v1.SensorStatus(
            sac=sac, sic=sic_of(i), code=s.code, name=s.name, lat_deg=s.latitude, lon_deg=s.longitude,
            elevation_m=s.elevation_m, antenna_m=s.antenna_m, range_nm=s.range_nm, rotation_s=s.rotation_s,
            phase_s=s.phase, max_elevation_deg=s.max_elevation_deg, operational=True,
        )
        for i, s in enumerate(sites)
    ]
