from scenario.factories.aircraft_factory import AircraftFactory


def test_create_arrival() -> None:
    aircraft = AircraftFactory.create_arrival(
        "KAL123",
    )

    assert aircraft.callsign == "KAL123"

    assert aircraft.flight_plan is not None

    assert aircraft.navigation is not None

    assert aircraft.state.ground_speed == 250.0

    assert aircraft.state.location.altitude == 10000.0