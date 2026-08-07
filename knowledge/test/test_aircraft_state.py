from knowledge.aircraft_state import AircraftState


def test_create_aircraft_state() -> None:
    state = AircraftState()

    assert state.location.latitude == 0.0
    assert state.location.longitude == 0.0
    assert state.location.altitude == 0.0
    assert state.heading == 0.0
    assert state.ground_speed == 0.0
    assert state.vertical_speed == 0.0


def test_aircraft_state_values() -> None:
    state = AircraftState(
        heading=270,
        ground_speed=420,
        vertical_speed=1500,
    )

    assert state.heading == 270
    assert state.ground_speed == 420
    assert state.vertical_speed == 1500