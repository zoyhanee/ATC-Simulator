"""
Aeronautical chart data (Korean eAIP + OurAirports), loaded once.

* operations/data/kr_airspace.json  : built by tools/build_airspace_data.py
* operations/data/kr_aerodromes.json: OurAirports runways (public domain)
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from functools import lru_cache

from knowledge.geodesy import initial_bearing_deg, distance_nm
from knowledge.location import Location

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
AIRSPACE_FILE = os.path.join(DATA_DIR, "kr_airspace.json")
AERODROME_FILE = os.path.join(DATA_DIR, "kr_aerodromes.json")


@dataclass(slots=True)
class ChartArea:
    """
    Published area (MOA, ACMI, AAR, HTA, alert, P/R/D).
    layers: list of (upper_ft, lower_ft); None when 'by NOTAM'.
    """

    identifier: str
    kind: str
    polygons: list[list[tuple[float, float]]]
    layers: list[tuple[float | None, float | None]]
    name: str = ""
    remarks: str = ""
    approx: bool = False

    @property
    def top_ft(self) -> float | None:
        values = [upper for upper, _ in self.layers if upper is not None]
        return max(values) if values else None

    @property
    def bottom_ft(self) -> float | None:
        values = [lower for _, lower in self.layers if lower is not None]
        return min(values) if values else None

    def limits_label(self) -> str:
        def fmt(value):
            if value is None:
                return "NOTAM"
            if value >= 99900:
                return "UNL"
            if value == 0:
                return "GND"
            if value >= 18000 or value % 1000 == 0 and value >= 10000:
                return f"FL{int(value / 100):03d}"
            return f"{int(value)}"

        return " ".join(f"{fmt(u)}/{fmt(l)}" for u, l in self.layers)


@dataclass(slots=True)
class RoutePoint:
    identifier: str
    latitude: float
    longitude: float


@dataclass(slots=True)
class AtsRoute:
    identifier: str
    source: str
    segments: list[list[RoutePoint]]


@dataclass(slots=True)
class TcaSector:
    identifier: str
    polygon: list[tuple[float, float]]
    layers: list[tuple[float | None, float | None]]


@dataclass(slots=True)
class Tca:
    identifier: str
    sectors: list[TcaSector]

    @property
    def top_ft(self) -> float:
        values = [u for s in self.sectors for u, _ in s.layers if u is not None and u < 60000]
        return max(values) if values else 14500.0


@dataclass(slots=True)
class Zone:
    identifier: str
    name: str
    center: tuple[float, float]
    radius_nm: float


@dataclass(slots=True)
class Runway:
    """
    Physical runway with two ends. Headings are TRUE bearings
    computed from the threshold coordinates.
    """

    le_ident: str
    he_ident: str
    le: Location
    he: Location
    length_ft: int

    @property
    def le_heading(self) -> float:
        return initial_bearing_deg(self.le, self.he)

    @property
    def he_heading(self) -> float:
        return initial_bearing_deg(self.he, self.le)

    def end(self, ident: str) -> tuple[Location, Location, float]:
        """
        (threshold, far end, take-off heading) for a runway end.
        """

        if ident == self.le_ident:
            return (self.le, self.he, self.le_heading)
        return (self.he, self.le, self.he_heading)

    @property
    def length_nm(self) -> float:
        return distance_nm(self.le, self.he)


@dataclass(slots=True)
class Aerodrome:
    icao: str
    name: str
    location: Location
    runways: list[Runway] = field(default_factory=list)


@dataclass(slots=True)
class ChartData:
    source: str
    fir: list[tuple[float, float]]
    kadiz: list[tuple[float, float]]
    military_areas: list[ChartArea]
    prd: list[ChartArea]
    tcas: list[Tca]
    zones: list[Zone]
    routes: list[AtsRoute]
    aerodromes: dict[str, Aerodrome]

    def area(self, identifier: str) -> ChartArea | None:
        for area in self.military_areas:
            if area.identifier == identifier:
                return area
        return None

    def tca(self, identifier: str) -> Tca | None:
        for tca in self.tcas:
            if tca.identifier.upper() == identifier.upper():
                return tca
        return None

    def route(self, identifier: str) -> AtsRoute | None:
        for route in self.routes:
            if route.identifier == identifier:
                return route
        return None


def _layers(raw) -> list[tuple[float | None, float | None]]:
    return [tuple(layer) for layer in raw]


@lru_cache(maxsize=1)
def load_chart() -> ChartData:
    with open(AIRSPACE_FILE, encoding="utf-8") as handle:
        raw = json.load(handle)

    aerodromes: dict[str, Aerodrome] = {}
    if os.path.exists(AERODROME_FILE):
        with open(AERODROME_FILE, encoding="utf-8") as handle:
            for item in json.load(handle)["aerodromes"]:
                aerodromes[item["icao"]] = Aerodrome(
                    icao=item["icao"],
                    name=item["name"],
                    location=Location(item["lat"], item["lon"]),
                    runways=[
                        Runway(
                            le_ident=r["le"],
                            he_ident=r["he"],
                            le=Location(r["le_lat"], r["le_lon"]),
                            he=Location(r["he_lat"], r["he_lon"]),
                            length_ft=r["length_ft"],
                        )
                        for r in item["runways"]
                    ],
                )

    def poly(points):
        return [tuple(p) for p in points]

    return ChartData(
        source=raw.get("source") or "",
        fir=poly(raw.get("fir") or []),
        kadiz=poly(raw.get("kadiz") or []),
        military_areas=[
            ChartArea(
                identifier=a["id"],
                kind=a["kind"],
                polygons=[poly(p) for p in a["polygons"]],
                layers=_layers(a["layers"]),
                name=a.get("name", ""),
                remarks=a.get("remarks", ""),
                approx=a.get("approx", False),
            )
            for a in raw.get("military_areas", [])
        ],
        prd=[
            ChartArea(
                identifier=a["id"],
                kind=a["kind"],
                polygons=[poly(p) for p in a["polygons"]],
                layers=_layers(a["layers"]),
                name=a.get("name", ""),
                remarks=a.get("remarks", ""),
                approx=a.get("approx", False),
            )
            for a in raw.get("prd", [])
        ],
        tcas=[
            Tca(
                identifier=t["id"],
                sectors=[
                    TcaSector(s["id"], poly(s["polygon"]), _layers(s["layers"]))
                    for s in t["sectors"]
                ],
            )
            for t in raw.get("tcas", [])
        ],
        zones=[
            Zone(z["id"], z["name"], tuple(z["center"]), z["radius_nm"])
            for z in raw.get("zones", [])
        ],
        routes=[
            AtsRoute(
                identifier=r["id"],
                source=r["source"],
                segments=[
                    [RoutePoint(p[0], p[1], p[2]) for p in segment]
                    for segment in r["segments"]
                ],
            )
            for r in raw.get("routes", [])
        ],
        aerodromes=aerodromes,
    )
