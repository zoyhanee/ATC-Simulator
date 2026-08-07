from __future__ import annotations

from dataclasses import dataclass

from knowledge.flight_rules import FlightRules


@dataclass(slots=True)
class FlightPlan:
    """
    Represents an aircraft flight plan.
    """

    departure: str

    destination: str

    flight_rules: FlightRules = FlightRules.IFR