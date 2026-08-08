from __future__ import annotations

from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.flight_plan import FlightPlan
from knowledge.location import Location
from knowledge.route_navigation import RouteNavigation

from scenario.data.routes import RKSI_SIMPLE_ARRIVAL


class AircraftFactory:
    """
    Factory for creating aircraft used by scenarios.
    """

    @staticmethod
    def create_arrival(
        callsign: str,
    ) -> Aircraft:
        """
        Create a simple arrival aircraft.
        """

        aircraft = Aircraft(
            callsign=callsign,
            flight_plan=FlightPlan(
                departure="RKSS",
                destination="RKSI",
            ),
            state=AircraftState(
                location=Location(
                    latitude=37.0000,
                    longitude=126.0000,
                    altitude=10000.0,
                ),
                heading=0.0,
                ground_speed=250.0,
                vertical_speed=0.0,
            ),
        )

        aircraft.navigation = RouteNavigation(
            route=RKSI_SIMPLE_ARRIVAL,
        )

        return aircraft