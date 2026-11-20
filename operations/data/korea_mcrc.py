"""
Korean MCRC airspace configuration.

Published data (public sources):
* MOAs, KADIZ, P/R/D areas, TCAs, ATS routes: Korean eAIP
  (operations/data/kr_airspace.json, see tools/build_airspace_data.py)
* Runways: OurAirports (operations/data/kr_aerodromes.json)

SYNTHETIC values (no public source; replace with unit data):
* MOA entry points / holding fixes used for the WAO -> weapons
  controller hand-off (computed: boundary point nearest to the
  mainland, holding fix 10 NM outside)
* weapons-controller positions (WC-<MOA>)
* WAO position <-> base mapping is as given by the user.
"""

from __future__ import annotations

from knowledge.geodesy import (
    AzimuthalEquidistantProjection,
    destination,
    initial_bearing_deg,
)
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from operations.airspace import MOA, AirBase, Airspace, WAOPosition
from operations.chart import ChartArea, load_chart

WAO_POSITIONS = [
    WAOPosition("WAO1", "WAO 1 서북부 (North-West)", ["SEOSAN", "SUWON"]),
    WAOPosition("WAO2", "WAO 2 동북부 (North-East)", ["WONJU", "GANGNEUNG"]),
    WAOPosition("WAO3", "WAO 3 서남부 (South-West)", ["GUNSAN", "GWANGJU"]),
    WAOPosition("WAO5", "WAO 5 중북부 (Central-North)", ["CHEONGJU", "JUNGWON"]),
    WAOPosition("WAO6", "WAO 6 동남부 (South-East)", ["YECHEON", "DAEGU", "SACHEON"]),
]

# identifier, korean name, ICAO, WAO position, TCA (eAIP ENR 2.1)
_BASES = [
    ("SEOSAN", "서산", "RKTP", "WAO1", "Haemi TCA"),
    ("SUWON", "수원", "RKSW", "WAO1", "OSAN TCA"),
    ("WONJU", "원주", "RKNW", "WAO2", "Wonju TCA"),
    ("GANGNEUNG", "강릉", "RKNN", "WAO2", "Gangneung TCA"),
    ("GUNSAN", "군산", "RKJK", "WAO3", "Gunsan TCA"),
    ("GWANGJU", "광주", "RKJJ", "WAO3", "Gwangju TCA"),
    ("CHEONGJU", "청주", "RKTU", "WAO5", "Jungwon TCA"),
    ("JUNGWON", "중원", "RKTI", "WAO5", "Jungwon TCA"),
    ("YECHEON", "예천", "RKTY", "WAO6", "Yecheon TCA"),
    ("DAEGU", "대구", "RKTN", "WAO6", "Daegu TCA"),
    ("SACHEON", "사천", "RKPS", "WAO6", "Sacheon TCA"),
]

# Reference point used to place MOA entry points on the side of
# the MOA facing the peninsula.
MAINLAND_REFERENCE = Location(36.4, 127.6)
HOLDING_FIX_OFFSET_NM = 10.0
MIN_TRANSIT_ALTITUDE_FT = 14000.0

# Kinds of published areas that can be assigned to a sortie
ASSIGNABLE_KINDS = ("MOA", "ACMI")


def _nearest_boundary_point(polygon, reference: Location) -> Location:
    projection = AzimuthalEquidistantProjection(reference)
    points = [projection.to_xy(lat, lon) for lat, lon in polygon]
    best = None
    best_d = float("inf")
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy
        t = 0.0 if length2 == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / length2))
        px, py = x1 + t * dx, y1 + t * dy
        d = px * px + py * py
        if d < best_d:
            best, best_d = (px, py), d
    lat, lon = projection.to_latlon(*best)
    return Location(lat, lon)


def moa_from_chart(area: ChartArea) -> MOA:
    polygon = area.polygons[0]
    upper_layers = [(u, l) for u, l in area.layers if u is not None and l is not None]
    ceiling, floor = max(upper_layers, key=lambda layer: layer[0]) if upper_layers else (40000.0, 10000.0)
    lat = sum(p[0] for p in polygon) / len(polygon)
    lon = sum(p[1] for p in polygon) / len(polygon)
    center = Location(lat, lon)
    entry = _nearest_boundary_point(polygon, MAINLAND_REFERENCE)
    outward = initial_bearing_deg(center, entry)
    hold = destination(entry, outward, HOLDING_FIX_OFFSET_NM)
    short = area.identifier.replace("MOA ", "M").replace("ACMI ", "AC").split()[0]
    return MOA(
        identifier=area.identifier,
        name=area.identifier,
        polygon=list(polygon),
        floor_ft=max(floor, 0.0),
        ceiling_ft=ceiling,
        entry=Waypoint(identifier=f"{short}-EN", location=Location(entry.latitude, entry.longitude)),
        holding_fix=Waypoint(identifier=f"{short}-HL", location=Location(hold.latitude, hold.longitude)),
        controller_position=f"WC-{area.identifier}",
    )


def _clear_holding_fix(moa: MOA, blocking: list[list[tuple[float, float]]]) -> bool:
    """
    Move the holding fix so that it does not lie inside another
    MOA / ACMI area: search around the entry point, starting with
    the outward direction and widening to either side.
    """

    from knowledge.geodesy import location_in_polygon

    center = moa.center
    entry = moa.entry.location
    outward = initial_bearing_deg(center, entry)
    offsets = [0]
    for step in range(20, 181, 20):
        offsets += [step, -step]
    for distance in (HOLDING_FIX_OFFSET_NM, 15.0, 20.0, 25.0, 30.0):
        for offset in offsets:
            candidate = destination(entry, (outward + offset) % 360.0, distance)
            if not location_in_polygon(candidate, moa.polygon) and not any(
                location_in_polygon(candidate, polygon) for polygon in blocking
            ):
                moa.holding_fix = Waypoint(
                    identifier=moa.holding_fix.identifier,
                    location=Location(candidate.latitude, candidate.longitude),
                )
                return True
    return False


def transit_altitude(moa: MOA, above_floor_ft: float = 2000.0) -> float:
    """
    Transit / hand-off altitude for a MOA: 2 000 ft above its floor,
    at least 14 000 ft, and at least 1 000 ft below its ceiling.
    """

    altitude = max(moa.floor_ft + above_floor_ft, MIN_TRANSIT_ALTITUDE_FT)
    return min(altitude, moa.ceiling_ft - 1000.0)


def build_airspace(assignable: list[str] | None = None) -> Airspace:
    """
    Build the airspace. `assignable` limits the MOA board (and
    reassignment candidates) to a set of published areas; by default
    every MOA / ACMI area with a ceiling at or above FL300 is used.
    """

    chart = load_chart()
    airspace = Airspace(adiz=list(chart.kadiz), adiz_name="KADIZ", chart=chart)

    for position in WAO_POSITIONS:
        airspace.wao_positions[position.identifier] = WAOPosition(
            position.identifier, position.name, list(position.base_ids)
        )

    for ident, name, icao, wao, tca in _BASES:
        aerodrome = chart.aerodromes.get(icao)
        location = aerodrome.location if aerodrome else Location(0.0, 0.0)
        airspace.bases[ident] = AirBase(
            identifier=ident,
            name=name,
            location=Location(location.latitude, location.longitude),
            wao_position=wao,
            icao=icao,
            tca_id=tca,
        )

    for area in chart.military_areas:
        if area.kind not in ASSIGNABLE_KINDS:
            continue
        if assignable is not None and area.identifier not in assignable:
            continue
        if assignable is None and (area.top_ft or 0) < 30000:
            continue
        airspace.moas[area.identifier] = moa_from_chart(area)

    # Holding fixes: outside every published MOA/ACMI if possible,
    # otherwise (West Sea areas are contiguous) at least outside the
    # MOAs on this board, which may be occupied.
    for moa in airspace.moas.values():
        all_areas = [
            polygon
            for area in chart.military_areas
            if area.kind in ASSIGNABLE_KINDS and area.identifier != moa.identifier
            for polygon in area.polygons
        ]
        board_areas = [
            other.polygon for other in airspace.moas.values() if other is not moa
        ]
        if not _clear_holding_fix(moa, all_areas):
            _clear_holding_fix(moa, board_areas)

    return airspace


# ----------------------------------------------------------------------
# Per-WAO configuration
# ----------------------------------------------------------------------

# MOA / ACMI areas each WAO board works with. ASSUMPTION: the areas
# (top >= FL300) nearest to the position's bases; the real
# allocation is a unit matter - edit here. Pools overlap where WAO
# sectors meet (e.g. MOA 5 / 11 / 2H / 3H).
WAO_MOA_POOLS: dict[str, list[str]] = {
    "WAO1": ["MOA 1", "MOA 88", "MOA 80", "MOA 16", "MOA 17", "MOA 18", "MOA 19H", "MOA 2H"],
    "WAO2": ["MOA 5", "MOA 6", "MOA 7", "MOA 8", "MOA 30H", "MOA 31H", "MOA 107", "MOA 9W"],
    "WAO3": ["MOA 17", "MOA 15", "MOA 20", "MOA 19H", "MOA 25H", "MOA 21", "MOA 26H", "MOA 2H"],
    "WAO5": ["MOA 5", "MOA 11", "MOA 2H", "MOA 3H", "MOA 6", "MOA 30H", "MOA 10", "MOA 27N"],
    "WAO6": ["MOA 14", "MOA 11", "MOA 27S", "MOA 26H", "MOA 10", "MOA 13W", "MOA 27N", "MOA 12W", "MOA 9W", "MOA 3H"],
}

# PLACEHOLDER aircraft types per base (performance table entries
# KF16 / F15K / FA50 / F35A); replace with the unit's actual fleet.
BASE_AIRCRAFT: dict[str, list[str]] = {
    "SEOSAN": ["KF16"],
    "SUWON": ["FA50"],
    "WONJU": ["FA50"],
    "GANGNEUNG": ["KF16"],
    "GUNSAN": ["KF16"],
    "GWANGJU": ["FA50"],
    "CHEONGJU": ["F35A", "F15K"],
    "JUNGWON": ["KF16"],
    "YECHEON": ["FA50"],
    "DAEGU": ["F15K"],
    "SACHEON": ["FA50"],
}

# SYNTHETIC callsign prefixes per base (not real unit callsigns)
BASE_CALLSIGNS: dict[str, list[str]] = {
    "SEOSAN": ["FALCON", "VIPER"],
    "SUWON": ["SABER", "TIGER"],
    "WONJU": ["HAWK", "LYNX"],
    "GANGNEUNG": ["EAGLE", "STORM"],
    "GUNSAN": ["WOLF", "SHARK"],
    "GWANGJU": ["ARROW", "BLADE"],
    "CHEONGJU": ["GHOST", "RAVEN"],
    "JUNGWON": ["COBRA", "PYTHON"],
    "YECHEON": ["BLACK", "KNIGHT"],
    "DAEGU": ["SLAM", "TALON"],
    "SACHEON": ["CHIEF", "TROJAN"],
}

# callsign prefixes of other units occupying shared MOAs
BACKGROUND_CALLSIGNS = ["MUSTANG", "JAGUAR", "LANCER", "RAPTOR", "PANTHER", "BOXER"]


def wao_view(airspace: Airspace, position: str, margin_nm: float = 20.0):
    """
    (center latitude, center longitude, width_nm, height_nm) of the
    area covering a WAO's bases and its MOA board (plus margin).
    """

    from knowledge.geodesy import distance_nm

    points: list[Location] = []
    wao = airspace.wao_positions.get(position)
    if wao is not None:
        points += [airspace.bases[b].location for b in wao.base_ids if b in airspace.bases]
    for moa in airspace.moas.values():
        points += [Location(lat, lon) for lat, lon in moa.polygon]
    if not points:
        return MAINLAND_REFERENCE.latitude, MAINLAND_REFERENCE.longitude, 420.0, 420.0
    lat0 = min(p.latitude for p in points)
    lat1 = max(p.latitude for p in points)
    lon0 = min(p.longitude for p in points)
    lon1 = max(p.longitude for p in points)
    center = Location((lat0 + lat1) / 2.0, (lon0 + lon1) / 2.0)
    height = distance_nm(Location(lat0, center.longitude), Location(lat1, center.longitude))
    width = distance_nm(Location(center.latitude, lon0), Location(center.latitude, lon1))
    return center.latitude, center.longitude, width + 2 * margin_nm, height + 2 * margin_nm
