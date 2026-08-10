from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

from knowledge.aircraft import Aircraft
from knowledge.route_navigation import RouteNavigation
from runtime.world import World
from scenario.base_scenario import BaseScenario
from scenario.factories.aircraft_factory import AircraftFactory
from scenario.spawn_manager import SpawnManager
from scenario.spawn_schedule import SpawnSchedule


@dataclass(slots=True)
class SimpleArrivalScenario(BaseScenario):
    """
    Scenario containing a single arrival aircraft.
    """

    spawn_manager: SpawnManager = field(
        default_factory=SpawnManager,
    )

    spawned_aircraft_ids: set[UUID] = field(
        default_factory=set,
    )

    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Initialize the scenario.
        """

        self._reset_state()

    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Update scheduled aircraft spawns.
        """

        spawned_aircraft_ids = (
            self.spawn_manager.update(
                world=world,
                simulation_time=simulation_time,
            )
        )

        self.spawned_aircraft_ids.update(
            spawned_aircraft_ids,
        )

    def completed(
        self,
        world: World,
    ) -> bool:
        """
        Return True when all scenario aircraft
        have completed their routes.
        """

        if not self.spawn_manager.completed():
            return False

        if not self.spawned_aircraft_ids:
            return False

        return all(
            self._aircraft_completed(
                world,
                aircraft_id,
            )
            for aircraft_id in self.spawned_aircraft_ids
        )
        
    def failure_reason(
        self,
        world: World,
    ) -> str | None:
        """
        Return the reason when the aircraft has not arrived.
        """

        if self.completed(world):
            return None

        return "Aircraft has not arrived."

    def reset(
        self,
        world: World,
    ) -> None:
        """
        Reset scenario state.
        """

        self._reset_state()

    def _reset_state(self) -> None:
        """
        Reset scenario-specific runtime state.
        """

        self.spawn_manager = SpawnManager()
        self.spawned_aircraft_ids.clear()
        self._register_spawns()

    def _register_spawns(self) -> None:
        """
        Register all aircraft that belong to this scenario.
        """

        self.spawn_manager.add(
            SpawnSchedule(
                spawn_time=0.0,
                aircraft=AircraftFactory.create_arrival(
                    callsign="KAL123",
                ),
            )
        )

    def _aircraft_completed(
        self,
        world: World,
        aircraft_id: UUID,
    ) -> bool:
        """
        Return True when the specified aircraft
        has completed its route.
        """

        aircraft = world.get_entity(
            aircraft_id,
        )

        if not isinstance(aircraft, Aircraft):
            return False

        navigation = aircraft.navigation

        if not isinstance(
            navigation,
            RouteNavigation,
        ):
            return False

        return navigation.completed()