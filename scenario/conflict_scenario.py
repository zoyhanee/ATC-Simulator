from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from knowledge.aircraft import Aircraft
from knowledge.flight_rules import FlightRules
from knowledge.location import Location
from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.factories.aircraft_factory import AircraftFactory
from scenario.scenario_result import ScenarioResult


@dataclass(slots=True)
class ConflictScenario(BaseScenario):
    """
    Scenario containing two aircraft on a collision course.
    """

    first_aircraft_id: UUID | None = None
    second_aircraft_id: UUID | None = None

    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Initialize two aircraft on a collision course.
        """

        self._reset_state()

        first = AircraftFactory.create_arrival(
            callsign="KAL123",
        )

        second = AircraftFactory.create_arrival(
            callsign="AAR456",
        )

        # NavigationFollower should not override
        # the manually assigned headings.
        first.navigation = None
        second.navigation = None

        first.state.location = Location(
            latitude=37.5000,
            longitude=126.5000,
            altitude=10000.0,
        )

        first.state.heading = 90.0
        first.state.ground_speed = 250.0

        second.state.location = Location(
            latitude=37.5000,
            longitude=126.8350,
            altitude=10000.0,
        )

        second.state.heading = 270.0
        second.state.ground_speed = 250.0

        world.add_entity(first)
        world.add_entity(second)

        self.first_aircraft_id = first.id
        self.second_aircraft_id = second.id

    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Keep the conflict scenario active.
        """

    def completed(
        self,
        world: World,
    ) -> bool:
        """
        The conflict scenario does not complete automatically.
        """

        return False

    def failure_reason(
        self,
        world: World,
    ) -> str | None:
        """
        Return the current scenario status.
        """

        return "Conflict scenario is running."

    def reset(
        self,
        world: World,
    ) -> None:
        """
        Reset scenario state.
        """

        self._reset_state()

    def result(
        self,
        world: World,
    ) -> ScenarioResult:
        """
        Return the current scenario result.
        """

        return ScenarioResult(
            completed=False,
            success=False,
            reason="Conflict scenario is running.",
        )

    def _reset_state(self) -> None:
        """
        Reset scenario-specific runtime state.
        """

        self.first_aircraft_id = None
        self.second_aircraft_id = None