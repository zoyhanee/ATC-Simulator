from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.geodesy import location_in_polygon
from knowledge.location import Location
from knowledge.waypoint import Waypoint


@dataclass(slots=True)
class AirBase:
    """
    Military air base. Departures are handed to MCRC when they leave
    the base's TCA (see operations.runway.departure_handoff_point).
    """

    identifier: str
    name: str
    location: Location
    wao_position: str
    icao: str = ""
    tca_id: str | None = None
    # Optional fixed hand-off point (used when no runway/TCA data)
    departure_handoff: Waypoint | None = None
    handoff_altitude_ft: float = 12000.0


@dataclass(slots=True)
class MOA:
    """
    Military Operations Area / training area.

    polygon : (latitude, longitude) vertices
    floor/ceiling : altitude block in feet
    entry : entry point where the WAO hands the sortie to the
            air weapons controller (항공통제사)
    holding_fix : fix used when a sortie must wait for the MOA
    controller_position : receiving weapons controller position
    """

    identifier: str
    name: str
    polygon: list[tuple[float, float]]
    floor_ft: float
    ceiling_ft: float
    entry: Waypoint
    holding_fix: Waypoint
    controller_position: str
    active: bool = True
    # MOA: fighter training area handed to a weapons controller;
    # TEST: test-flight area (52nd test group) - control ends at entry
    kind: str = "MOA"

    @property
    def center(self) -> Location:
        lat = sum(p[0] for p in self.polygon) / len(self.polygon)
        lon = sum(p[1] for p in self.polygon) / len(self.polygon)
        return Location(latitude=lat, longitude=lon)

    @property
    def mid_altitude_ft(self) -> float:
        return (self.floor_ft + self.ceiling_ft) / 2.0

    def contains(self, location: Location) -> bool:
        return location_in_polygon(location, self.polygon)

    def altitude_in_block(self, altitude_ft: float, margin_ft: float = 0.0) -> bool:
        return (
            self.floor_ft - margin_ft
            <= altitude_ft
            <= self.ceiling_ft + margin_ft
        )


@dataclass(slots=True)
class WAOPosition:
    """
    MCRC Weapons Assignment Officer position. Responsibility is
    defined by the departure base of the sortie, not by airspace.
    """

    identifier: str
    name: str
    base_ids: list[str]


@dataclass(slots=True)
class Airspace:
    """
    Static airspace configuration.
    """

    bases: dict[str, AirBase] = field(default_factory=dict)
    moas: dict[str, MOA] = field(default_factory=dict)
    wao_positions: dict[str, WAOPosition] = field(default_factory=dict)
    adiz: list[tuple[float, float]] = field(default_factory=list)
    adiz_name: str = "KADIZ"
    # Published chart data (operations.chart.ChartData) for display
    chart: object | None = None

    def position_for_base(self, base_id: str) -> str | None:
        base = self.bases.get(base_id)
        return base.wao_position if base else None
