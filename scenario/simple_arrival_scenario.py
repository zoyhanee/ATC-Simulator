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
        Register aircraft spawn schedules.
        """

        self.spawned_aircraft_ids.clear()
        self._register_spawns()

    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Update scheduled aircraft spawns.
        """

        self.spawn_manager.update(
            world=world,
            simulation_time=simulation_time,
        )

        self._update_spawned_aircraft_ids(world)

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

        for aircraft_id in self.spawned_aircraft_ids:
            aircraft = world.get_entity(aircraft_id)

            if not isinstance(aircraft, Aircraft):
                return False

            navigation = aircraft.navigation

            if not isinstance(navigation, RouteNavigation):
                return False

            if not navigation.completed():
                return False

        return True

    def _update_spawned_aircraft_ids(
        self,
        world: World,
    ) -> None:
        """
        Track aircraft spawned by this scenario.
        """

        for aircraft in world.aircraft():
            if aircraft.callsign == "KAL123":
                self.spawned_aircraft_ids.add(
                    aircraft.id,
                )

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