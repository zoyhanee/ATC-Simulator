from runtime.world import World
from scenario.factories.aircraft_factory import AircraftFactory
from scenario.spawn_manager import SpawnManager
from scenario.spawn_schedule import SpawnSchedule


def test_update_spawns_ready_aircraft() -> None:
    manager = SpawnManager()

    manager.add(
        SpawnSchedule(
            spawn_time=0.0,
            aircraft=AircraftFactory.create_arrival(
                "KAL123",
            ),
        )
    )

    world = World()

    manager.update(
        world,
        simulation_time=0.0,
    )

    assert len(world) == 1

    aircraft = next(world.aircraft())

    assert aircraft.callsign == "KAL123"


def test_update_does_not_spawn_before_time() -> None:
    manager = SpawnManager()

    manager.add(
        SpawnSchedule(
            spawn_time=10.0,
            aircraft=AircraftFactory.create_arrival(
                "KAL123",
            ),
        )
    )

    world = World()

    manager.update(
        world,
        simulation_time=0.0,
    )

    assert len(world) == 0
    assert len(manager.schedules) == 1


def test_update_removes_spawned_schedule() -> None:
    manager = SpawnManager()

    manager.add(
        SpawnSchedule(
            spawn_time=0.0,
            aircraft=AircraftFactory.create_arrival(
                "KAL123",
            ),
        )
    )

    world = World()

    manager.update(
        world,
        simulation_time=0.0,
    )

    assert manager.completed()