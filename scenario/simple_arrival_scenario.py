from __future__ import annotations

from dataclasses import dataclass, field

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

    def initialize(
        self,
        world: World,
    ) -> None:
        """
        Register aircraft spawn schedules.
        """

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

    def completed(
        self,
        world: World,
    ) -> bool:
        """
        Return True when the scenario has finished.
        """

        return self.spawn_manager.completed()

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