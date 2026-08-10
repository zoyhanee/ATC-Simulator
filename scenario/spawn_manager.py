from __future__ import annotations

from dataclasses import dataclass, field
from uuid import UUID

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
    ) -> set[UUID]:
        """
        Spawn all aircraft whose scheduled time has arrived.

        Returns
        -------
        set[UUID]
            Identifiers of aircraft spawned during this update.
        """

        remaining: list[SpawnSchedule] = []
        spawned_aircraft_ids: set[UUID] = set()

        for schedule in self.schedules:
            if self._ready(
                schedule,
                simulation_time,
            ):
                self._spawn(
                    world,
                    schedule,
                )

                spawned_aircraft_ids.add(
                    schedule.aircraft.id,
                )
            else:
                remaining.append(schedule)

        self.schedules = remaining

        return spawned_aircraft_ids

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

        world.add_entity(
            schedule.aircraft,
        )