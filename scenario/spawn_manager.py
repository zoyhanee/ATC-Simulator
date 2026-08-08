from __future__ import annotations

from dataclasses import dataclass, field

from runtime.world import World
from scenario.spawn_schedule import SpawnSchedule


@dataclass(slots=True)
class SpawnManager:
    """
    Manages scheduled aircraft spawns.
    """

    schedules: list[SpawnSchedule] = field(
        default_factory=list,
    )

    def add(
        self,
        schedule: SpawnSchedule,
    ) -> None:
        """
        Register a new spawn schedule.
        """

        self.schedules.append(schedule)

    def update(
        self,
        world: World,
        simulation_time: float,
    ) -> None:
        """
        Spawn all aircraft whose scheduled time has arrived.
        """

        remaining: list[SpawnSchedule] = []

        for schedule in self.schedules:
            if self._ready(schedule, simulation_time):
                self._spawn(world, schedule)
            else:
                remaining.append(schedule)

        self.schedules = remaining

    def completed(self) -> bool:
        """
        Return True when no scheduled spawns remain.
        """

        return not self.schedules

    @staticmethod
    def _ready(
        schedule: SpawnSchedule,
        simulation_time: float,
    ) -> bool:
        """
        Return True if the schedule is ready to spawn.
        """

        return schedule.spawn_time <= simulation_time

    @staticmethod
    def _spawn(
        world: World,
        schedule: SpawnSchedule,
    ) -> None:
        """
        Spawn an aircraft into the world.
        """

        world.add_entity(schedule.aircraft)