from scenario.factories.aircraft_factory import AircraftFactory
from scenario.factories.spawn_schedule_factory import SpawnScheduleFactory


def test_create_arrival_schedule() -> None:
    schedule = SpawnScheduleFactory.create_arrival(
        callsign="KAL123",
        spawn_time=30.0,
    )

    assert schedule.spawn_time == 30.0

    assert schedule.aircraft.callsign == "KAL123"

    assert schedule.aircraft.flight_plan is not None

    assert schedule.aircraft.navigation is not None