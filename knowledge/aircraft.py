from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_performance import (
    AircraftPerformance,
    get_performance,
)
from knowledge.aircraft_state import AircraftState
from knowledge.base_entity import BaseEntity
from knowledge.flight_plan import FlightPlan
from knowledge.flight_rules import FlightRules
from knowledge.nav_mode import NavMode
from knowledge.navigation import BaseNavigation


@dataclass(slots=True)
class Aircraft(BaseEntity):
    """
    An aircraft (or a formation flying as a single track).

    The Aircraft entity owns identity and static configuration.
    Dynamic flight data is stored in AircraftState.
    """

    callsign: str = ""

    flight_rules: FlightRules = FlightRules.IFR

    flight_plan: FlightPlan | None = None

    navigation: BaseNavigation | None = None

    state: AircraftState = field(
        default_factory=AircraftState
    )

    aircraft_type: str = ""

    category: AircraftCategory = AircraftCategory.CIVIL

    formation_size: int = 1

    nav_mode: NavMode = NavMode.LNAV

    # Active holding pattern (navigation.holding.HoldingPattern)
    holding: Any | None = None

    @property
    def performance(self) -> AircraftPerformance:
        return get_performance(self.aircraft_type)
