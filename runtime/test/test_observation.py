from uuid import uuid4

from knowledge.aircraft_state import AircraftState
from runtime.observation import Observation


def test_create_observation() -> None:
    observation = Observation(
        tick=1,
    )

    assert observation.tick == 1
    assert observation.aircraft_states == {}


def test_observation_stores_aircraft_states() -> None:
    aircraft_id = uuid4()

    state = AircraftState(
        heading=90.0,
        ground_speed=250.0,
    )

    observation = Observation(
        tick=1,
        aircraft_states={
            aircraft_id: state,
        },
    )

    assert observation.aircraft_states[aircraft_id] is state


def test_observation_is_immutable() -> None:
    observation = Observation(
        tick=1,
    )

    try:
        observation.tick = 2
    except AttributeError:
        pass
    else:
        raise AssertionError(
            "Observation should be immutable."
        )