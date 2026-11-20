"""
Air defense identification zones around the Korean peninsula and
the ADIZ-based default identification of civil traffic.

Civil tracks get the code of the country whose ADIZ they are in:

    KADIZ -> F   (any civil aircraft inside KADIZ is friendly)
    JADIZ -> J
    CADIZ -> C   (PRC "East China Sea ADIZ")

KADIZ has priority over the other zones (KADIZ/CADIZ and
KADIZ/JADIZ overlap). Where JADIZ and CADIZ overlap, the
aircraft's own registration country decides if it is one of them,
otherwise the first zone in priority order (JADIZ).

Outside every ADIZ the hex / airline country fallback of
knowledge.identity.default_civil_identity is used. Russia and North
Korea have not declared an ADIZ, so R / N come only from that
fallback.

Sources
-------
* KADIZ: Korean eAIP (ENR 5.x), from operations/data/kr_airspace.json
* CADIZ: PRC Ministry of National Defense announcement of
  23 Nov 2013 (six points; the western side is the PRC territorial
  sea limit, approximated here by points ~12 NM off the coast)
* JADIZ: no official coordinate list is published. The polygon is
  an APPROXIMATION drawn from published maps: the western boundary
  follows the KADIZ boundary in the Korea Strait / Sea of Japan,
  123 deg E (extended around Yonaguni) in the south-west.
  Good enough for an initial ID; do not use for anything else.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.geodesy import point_in_polygon
from knowledge.identity import country_of_hex, airline_country, default_civil_identity
from knowledge.location import Location


@dataclass(slots=True)
class AdizZone:
    name: str
    country: str          # ISO 3166 alpha-2
    identity: str         # identity code for civil traffic inside
    polygon: list[tuple[float, float]]   # (lat, lon)
    approximate: bool = False
    source: str = ""
    _lonlat: list[tuple[float, float]] = field(default_factory=list, repr=False)
    _bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)

    def __post_init__(self) -> None:
        self._lonlat = [(lon, lat) for lat, lon in self.polygon]
        lats = [p[0] for p in self.polygon] or [0.0]
        lons = [p[1] for p in self.polygon] or [0.0]
        self._bbox = (min(lats), max(lats), min(lons), max(lons))

    def contains(self, latitude: float, longitude: float) -> bool:
        if not self.polygon:
            return False
        lat0, lat1, lon0, lon1 = self._bbox
        if not (lat0 <= latitude <= lat1 and lon0 <= longitude <= lon1):
            return False
        return point_in_polygon(longitude, latitude, self._lonlat)


# PRC East China Sea ADIZ (MND announcement 2013-11-23)
CADIZ_POLYGON: list[tuple[float, float]] = [
    (33 + 11 / 60, 121 + 47 / 60),
    (33 + 11 / 60, 125.0),
    (31.0, 128 + 20 / 60),
    (25 + 38 / 60, 125.0),
    (24.75, 123.0),
    (26 + 44 / 60, 120 + 58 / 60),
    # territorial sea limit (approx.) back to the first point
    (27.6, 121.35),
    (28.4, 121.95),
    (29.3, 122.45),
    (30.2, 122.95),
    (31.0, 122.45),
    (31.7, 122.15),
    (32.5, 121.85),
]

# Japanese ADIZ, APPROXIMATE (see module docstring)
JADIZ_POLYGON_APPROX: list[tuple[float, float]] = [
    (30.0, 125.416667),
    (32.5, 126.833333),
    (32.5, 127.5),
    (34.283333, 128.866667),
    (34.716667, 129.15),
    (35.216667, 129.8),
    (36.0, 130.5),
    (37.283333, 133.0),
    (39.0, 133.0),
    (41.5, 134.5),
    (45.75, 138.0),
    (45.75, 146.0),
    (41.0, 150.0),
    (30.0, 150.0),
    (23.5, 138.0),
    (23.5, 122.75),
    (26.0, 122.75),
    (28.0, 124.0),
]


def build_adiz_zones(kadiz: list[tuple[float, float]] | None) -> list[AdizZone]:
    """
    Zones in priority order (KADIZ first).
    """

    zones = []
    if kadiz:
        zones.append(AdizZone("KADIZ", "KR", "F", list(kadiz), source="Korean eAIP"))
    zones.append(
        AdizZone("JADIZ", "JP", "J", JADIZ_POLYGON_APPROX, approximate=True,
                 source="approximation from published maps")
    )
    zones.append(
        AdizZone("CADIZ", "CN", "C", CADIZ_POLYGON,
                 source="PRC MND announcement 2013-11-23 (coast side approx.)")
    )
    return zones


def zones_at(zones: list[AdizZone], location: Location) -> list[AdizZone]:
    return [z for z in zones if z.contains(location.latitude, location.longitude)]


def civil_identity_at(
    zones: list[AdizZone],
    location: Location,
    hex_id: str | None = None,
    callsign: str | None = None,
) -> str:
    """
    Default identity of a civil aircraft at `location`.
    """

    inside = zones_at(zones, location)
    if inside:
        if inside[0].country == "KR":
            return inside[0].identity
        if len(inside) > 1:
            country = country_of_hex(hex_id) or airline_country(callsign)
            for zone in inside:
                if zone.country == country:
                    return zone.identity
        return inside[0].identity
    return default_civil_identity(hex_id, callsign)


def adiz_name_at(zones: list[AdizZone], location: Location) -> str | None:
    inside = zones_at(zones, location)
    return inside[0].name if inside else None
