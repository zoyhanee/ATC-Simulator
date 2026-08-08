from __future__ import annotations

from scenario.factories.aircraft_factory import AircraftFactory
from scenario.spawn_schedule import SpawnSchedule


class SpawnScheduleFactory:

    @staticmethod
    def create_arrival(
        callsign: str,
        spawn_time: float,
    ) -> SpawnSchedule:
        return SpawnSchedule(
            spawn_time=spawn_time,
            aircraft=AircraftFactory.create_arrival(
                callsign=callsign,
            ),
        )