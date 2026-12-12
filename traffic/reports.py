"""
ADS-B traffic reports (ADSBExchange v2 compatible schema, as served
by adsb.lol, adsb.fi, airplanes.live ...).

Units: altitude ft (barometric), ground speed kt, track deg true,
vertical rate ft/min, times in seconds.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

MILITARY_FLAG = 1  # dbFlags bit 0


# Row layout of a report in LIVE_TRAFFIC_SNAPSHOT events and collector files
REPORT_FIELDS = (
    "hex", "callsign", "lat", "lon", "alt_ft", "gs_kt", "trk_deg", "vs_fpm",
    "type", "reg", "age_s", "squawk", "military",
)


@dataclass(frozen=True, slots=True)
class TrafficReport:
    hex: str
    callsign: str
    latitude: float
    longitude: float
    altitude_ft: float
    ground_speed_kt: float
    track_deg: float
    vertical_rate_fpm: float
    aircraft_type: str
    registration: str
    age_s: float            # seconds since the position was received
    military: bool = False
    squawk: str = ""

    def to_row(self) -> list[Any]:
        return [
            self.hex, self.callsign, round(self.latitude, 6), round(self.longitude, 6),
            round(self.altitude_ft, 1), round(self.ground_speed_kt, 2), round(self.track_deg, 3),
            round(self.vertical_rate_fpm, 1), self.aircraft_type, self.registration,
            round(self.age_s, 3), self.squawk, int(self.military),
        ]

    @staticmethod
    def from_row(row: list[Any]) -> "TrafficReport":
        return TrafficReport(
            hex=row[0], callsign=row[1], latitude=row[2], longitude=row[3],
            altitude_ft=row[4], ground_speed_kt=row[5], track_deg=row[6],
            vertical_rate_fpm=row[7], aircraft_type=row[8], registration=row[9],
            age_s=row[10], squawk=row[11] if len(row) > 11 else "",
            # military flag recorded since session schema 1.4
            military=bool(row[12]) if len(row) > 12 else False,
        )


@dataclass(slots=True)
class TrafficSnapshot:
    """
    One poll of the traffic source.

    fetched_at : wall-clock epoch seconds when the data was received
    sim_time   : simulation time at which it was applied (set by the
                 manager; used for recording / replay)
    """

    source: str
    fetched_at: float
    reports: list[TrafficReport] = field(default_factory=list)
    sim_time: float | None = None
    # download -> application delay used for extrapolation (recorded
    # so that a replay reproduces the same positions)
    applied_delay_s: float = 0.0
    # how old the server's data was when it arrived (largest of the
    # query circles; already added to every report's age_s)
    server_lag_s: float | None = None


def _number(value: Any, default: float | None = None) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return default


def parse_adsb_v2(payload: dict[str, Any]) -> list[TrafficReport]:
    """
    Parse an ADSBExchange-v2 style response ({"ac": [...], "now": ms}).

    Aircraft without a position or on the ground are skipped.
    """

    reports: list[TrafficReport] = []
    for item in payload.get("ac") or []:
        lat = _number(item.get("lat"))
        lon = _number(item.get("lon"))
        if lat is None or lon is None:
            continue
        altitude = item.get("alt_baro")
        if altitude == "ground":
            continue
        altitude = _number(altitude, _number(item.get("alt_geom")))
        if altitude is None:
            continue
        track = _number(item.get("track"), _number(item.get("true_heading"), 0.0))
        rate = _number(item.get("baro_rate"), _number(item.get("geom_rate"), 0.0))
        hex_id = str(item.get("hex") or "").lower()
        if not hex_id:
            continue
        reports.append(
            TrafficReport(
                hex=hex_id,
                callsign=str(item.get("flight") or "").strip(),
                latitude=lat,
                longitude=lon,
                altitude_ft=altitude,
                ground_speed_kt=_number(item.get("gs"), 0.0),
                track_deg=track % 360.0,
                vertical_rate_fpm=rate,
                aircraft_type=str(item.get("t") or ""),
                registration=str(item.get("r") or ""),
                age_s=_number(item.get("seen_pos"), _number(item.get("seen"), 0.0)),
                military=bool(int(item.get("dbFlags") or 0) & MILITARY_FLAG),
                squawk=str(item.get("squawk") or ""),
            )
        )
    return reports


def is_civil(report: TrafficReport) -> bool:
    """
    Civil-traffic filter: drop aircraft flagged military in the
    database and anonymised tracks (callsign '@@@...' / no callsign
    with no registration).
    """

    if report.military:
        return False
    if report.callsign.startswith("@"):
        return False
    return True
