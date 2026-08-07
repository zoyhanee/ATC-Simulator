from __future__ import annotations

from dataclasses import dataclass, field

from knowledge.aircraft_state import AircraftState
from knowledge.base_entity import BaseEntity
from knowledge.flight_plan import FlightPlan
from knowledge.flight_rules import FlightRules
from knowledge.navigation import BaseNavigation


@dataclass(slots=True)
class Aircraft(BaseEntity):
    """
    Represents an aircraft in the simulation world.

    The Aircraft entity owns the aircraft identity and
    static configuration. Dynamic flight data is stored
    in AircraftState.
    """

    callsign: str = ""

    flight_rules: FlightRules = FlightRules.IFR

    flight_plan: FlightPlan | None = None

    navigation: BaseNavigation | None = None

    state: AircraftState = field(
        default_factory=AircraftState
    )