"""
Synthetic civil ADS-B traffic for the golden check (tools.golden_check).

The replay cases need the recorded sessions in logs/ (real ADS-B), which
are not in the repository. This writes a session-log-style JSONL holding
only LIVE_TRAFFIC_SNAPSHOT events (traffic.providers.JsonlReplayProvider),
so a headless run exercises the live-traffic path anywhere:

* civil flights on straight tracks over and around Korea, some entering
  the KADIZ from outside, one through the Japanese ADIZ overlap;
* flights that start and end during the recording, a flight whose
  reports stop for longer than the manager's max age and come back,
  a flight first reported without a callsign, a callsign change, a
  squawk change and a military report (filtered by the manager);
* report ages drawn from a seeded generator, a snapshot every 5 s.

    python -m tools.synthetic_adsb OUT.jsonl [--minutes 40] [--seed 1]

The output depends only on the arguments.
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import dataclass

from knowledge.geodesy import destination
from knowledge.location import Location

SNAPSHOT_S = 5.0


@dataclass(frozen=True)
class _Flight:
    hex: str
    callsign: str
    aircraft_type: str
    registration: str
    lat: float
    lon: float
    track_deg: float
    speed_kt: float
    altitude_ft: float
    vertical_rate_fpm: float = 0.0
    start_s: float = 0.0
    end_s: float = 1e9
    squawk: str = "2000"
    military: bool = False
    gap: tuple[float, float] | None = None          # no reports in [a, b)
    callsign_from_s: float = 0.0                     # reported without a callsign before
    renamed: tuple[float, str] | None = None         # (time, new callsign)
    squawk_change: tuple[float, str] | None = None   # (time, new squawk)


FLIGHTS = (
    _Flight("71c011", "KAL1201", "B77W", "HL8011", 37.30, 126.10, 120.0, 470.0, 35000.0),
    _Flight("71c022", "AAR8945", "A321", "HL8022", 35.40, 129.40, 300.0, 440.0, 33000.0, squawk="2101"),
    _Flight("71c033", "JNA321", "B738", "HL8033", 37.60, 128.90, 205.0, 420.0, 31000.0, start_s=300.0),
    _Flight("71c044", "TWB402", "B738", "HL8044", 34.80, 126.20, 40.0, 430.0, 29000.0, vertical_rate_fpm=1000.0,
            end_s=1500.0),
    _Flight("780a1b", "CES5041", "A320", "B-1234", 33.20, 123.20, 70.0, 450.0, 36000.0),
    _Flight("86d0f1", "JAL95", "B788", "JA829J", 34.10, 131.20, 290.0, 480.0, 39000.0),
    _Flight("86d0a2", "ANA1161", "B763", "JA602A", 33.90, 130.30, 330.0, 460.0, 37000.0, start_s=600.0),
    _Flight("71c055", "KAL1153", "A333", "HL8055", 36.20, 127.60, 160.0, 450.0, 34000.0,
            gap=(900.0, 990.0)),
    _Flight("71c066", "ABL8121", "A321", "HL8066", 37.10, 127.00, 150.0, 430.0, 24000.0,
            vertical_rate_fpm=-1500.0, callsign_from_s=40.0),
    _Flight("71c077", "ASV8801", "A320", "HL8077", 36.70, 129.20, 250.0, 410.0, 30000.0,
            renamed=(1200.0, "ASV8807")),
    _Flight("71c088", "ESR201", "B738", "HL8088", 35.10, 127.30, 0.0, 420.0, 32000.0, squawk="2203",
            squawk_change=(700.0, "2204")),
    _Flight("7c6b2d", "QFA129", "A333", "VH-QPJ", 31.20, 125.60, 20.0, 480.0, 38000.0),
    _Flight("71be01", "", "C130", "", 36.00, 127.20, 90.0, 280.0, 18000.0, military=True),
    _Flight("71c099", "KAL1715", "B739", "HL8099", 38.10, 127.80, 175.0, 440.0, 28000.0, start_s=1200.0),
    _Flight("71c0aa", "JJA1013", "B738", "HL80AA", 35.95, 126.70, 95.0, 420.0, 27000.0, end_s=2000.0),
)


def _rows(flight: _Flight, t: float, rng: random.Random) -> list | None:
    if not flight.start_s <= t < flight.end_s:
        return None
    if flight.gap is not None and flight.gap[0] <= t < flight.gap[1]:
        return None
    age = round(rng.uniform(0.2, 3.0), 3)
    flown_s = t - flight.start_s - age
    position = destination(Location(flight.lat, flight.lon), flight.track_deg, flight.speed_kt * flown_s / 3600.0)
    altitude = max(0.0, flight.altitude_ft + flight.vertical_rate_fpm * flown_s / 60.0)
    vertical_rate = flight.vertical_rate_fpm
    if altitude < 5000.0 or altitude > 41000.0:
        altitude, vertical_rate = min(max(altitude, 5000.0), 41000.0), 0.0
    callsign = flight.callsign if t >= flight.callsign_from_s else ""
    if flight.renamed is not None and t >= flight.renamed[0]:
        callsign = flight.renamed[1]
    squawk = flight.squawk
    if flight.squawk_change is not None and t >= flight.squawk_change[0]:
        squawk = flight.squawk_change[1]
    return [flight.hex, callsign, round(position.latitude, 6), round(position.longitude, 6),
            round(altitude, 1), round(flight.speed_kt, 2), round(flight.track_deg, 3), round(vertical_rate, 1),
            flight.aircraft_type, flight.registration, age, squawk, int(flight.military)]


def write(path: str, minutes: float = 40.0, seed: int = 1) -> None:
    rng = random.Random(f"synthetic-adsb/{seed}")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"type": "header", "schema_version": "synthetic-adsb/1", "seed": seed}) + "\n")
        t = 0.0
        while t < minutes * 60.0:
            rows = [row for row in (_rows(f, t, rng) for f in FLIGHTS) if row is not None]
            handle.write(json.dumps({
                "type": "event", "kind": "LIVE_TRAFFIC_SNAPSHOT", "time": t,
                "data": {"provider": "synthetic", "fetched_at": 1_700_000_000.0 + t, "delay_s": 0.0,
                         "aircraft": rows},
            }) + "\n")
            t += SNAPSHOT_S


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("out")
    parser.add_argument("--minutes", type=float, default=40.0)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    write(args.out, args.minutes, args.seed)


if __name__ == "__main__":
    main()
