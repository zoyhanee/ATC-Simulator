"""
Generated civil traffic (SIM mode) on the published ATS routes that
cross a WAO sector.

Flights follow a route (either direction) between the points
within `radius_nm` of the sector centre, at semicircular flight
levels (eastbound odd, westbound even). Some flights are already
en route at T+0. Callsigns use a domestic / regional airline mix so
that the ADIZ-based identification has something to do.
"""

from __future__ import annotations

import random

from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from operations.operations import CivilFlight

AIRLINES = [
    ("KAL", 0.25), ("AAR", 0.15), ("JJA", 0.10), ("TWB", 0.07), ("JNA", 0.06),
    ("ABL", 0.04), ("CES", 0.07), ("CCA", 0.05), ("CSN", 0.04),
    ("JAL", 0.05), ("ANA", 0.05), ("APJ", 0.02), ("CPA", 0.03), ("EVA", 0.02),
]
TYPES = ["A320", "A320", "B738", "B738", "B77W", "A320"]


def _airline(rng: random.Random) -> str:
    r = rng.random() * sum(w for _, w in AIRLINES)
    for code, weight in AIRLINES:
        r -= weight
        if r <= 0:
            return code
    return AIRLINES[0][0]


def _route_pieces(chart, center: Location, radius_nm: float) -> list[list[Waypoint]]:
    pieces = []
    for route in chart.routes:
        for segment in route.segments:
            run: list[Waypoint] = []
            for p in segment:
                loc = Location(p.latitude, p.longitude)
                if distance_nm(center, loc) <= radius_nm:
                    run.append(Waypoint(identifier=p.identifier, location=loc))
                else:
                    if len(run) >= 2:
                        pieces.append(run)
                    run = []
            if len(run) >= 2:
                pieces.append(run)
    # keep pieces long enough to be worth flying
    return [
        p for p in pieces
        if distance_nm(p[0].location, p[-1].location) >= 40.0
    ]


def _flight_level(rng: random.Random, track: float) -> float:
    eastbound = track < 180.0
    levels = [fl for fl in range(200, 400, 10) if (fl // 10) % 2 == (1 if eastbound else 0)]
    return float(rng.choice(levels) * 100)


def generate_civil(
    chart,
    center: Location,
    per_hour: float,
    duration_s: float,
    rng: random.Random,
    radius_nm: float = 140.0,
    initial: int | None = None,
) -> list[CivilFlight]:
    pieces = _route_pieces(chart, center, radius_nm)
    if not pieces or per_hour <= 0:
        return []
    flights: list[CivilFlight] = []
    used: set[str] = set()

    def make(spawn: float, en_route: bool) -> CivilFlight | None:
        piece = list(rng.choice(pieces))
        if rng.random() < 0.5:
            piece.reverse()
        if en_route and len(piece) > 2:
            piece = piece[rng.randrange(0, len(piece) - 2):]
        if len(piece) < 2:
            return None
        track = initial_bearing_deg(piece[0].location, piece[-1].location)
        for _ in range(50):
            callsign = f"{_airline(rng)}{rng.randint(100, 9899)}"
            if callsign not in used:
                break
        used.add(callsign)
        return CivilFlight(
            callsign=callsign,
            aircraft_type=rng.choice(TYPES),
            spawn_time=round(spawn, 1),
            route=piece,
            altitude_ft=_flight_level(rng, track),
            speed_kt=float(rng.randint(420, 480)),
        )

    count = initial if initial is not None else max(1, round(per_hour / 3))
    for _ in range(count):
        flight = make(0.0, en_route=True)
        if flight:
            flights.append(flight)
    t = rng.expovariate(per_hour / 3600.0)
    while t < duration_s:
        flight = make(t, en_route=False)
        if flight:
            flights.append(flight)
        t += rng.expovariate(per_hour / 3600.0)
    return flights
