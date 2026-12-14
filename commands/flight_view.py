"""
What the operational core knows of a flight when it validates a command
(phase 0-3c, truth bridge T8).

For a flight the core manages (flight plan, hand-off record) the view
comes from the core's own data: the type's performance from the flight
plan, the present level from the system track, whether the flight has a
route or a direct clearance it can resume from the core's flight data.
Live ADS-B traffic counts as managed (its type from the feed, phase
0-3e). For anything else (an aircraft without a flight plan, the legacy
scenarios) it is read from the simulated aircraft, as before.
"""

from __future__ import annotations

from dataclasses import dataclass

from knowledge.aircraft_performance import AircraftPerformance


@dataclass(frozen=True, slots=True)
class FlightView:
    performance: AircraftPerformance
    altitude_ft: float | None      # present level (None: no system track)
    has_route: bool                # a route / direct clearance to resume

    @classmethod
    def of_aircraft(cls, aircraft) -> FlightView:
        """Truth bridge T8: the view of a simulated aircraft the core does not manage."""
        return cls(aircraft.performance, aircraft.state.location.altitude, aircraft.navigation is not None)
