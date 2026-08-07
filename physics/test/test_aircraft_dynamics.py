from knowledge.aircraft import Aircraft
from physics.aircraft_dynamics import AircraftDynamics


def test_update_moves_aircraft() -> None:
    aircraft = Aircraft()

    aircraft.state.heading = 90
    aircraft.state.ground_speed = 250

    previous = aircraft.state.location

    AircraftDynamics.update(
        aircraft,
        dt=10.0,
    )

    assert aircraft.state.location is not previous
    assert (
        aircraft.state.location.longitude
        > previous.longitude
    )