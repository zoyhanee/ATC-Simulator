from scenario.factories.aircraft_factory import AircraftFactory
from scenario.spawn_schedule import SpawnSchedule


def test_create_spawn_schedule() -> None:
    aircraft = AircraftFactory.create_arrival(
        callsign="KAL123",
    )

    schedule = SpawnSchedule(
        spawn_time=30.0,
        aircraft=aircraft,
    )

    assert schedule.spawn_time == 30.0

    assert schedule.aircraft is aircraft