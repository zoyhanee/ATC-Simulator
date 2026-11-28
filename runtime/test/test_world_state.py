"""
The World owns the entity states (ontology 03 §10); history is a
sequence of immutable snapshots.
"""

import pytest

from knowledge.aircraft import Aircraft
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from runtime.world_state import WorldState
from scenario.wao_scenario import WAOScenario


def test_adding_an_aircraft_hands_its_state_to_the_world() -> None:
    world = World()
    aircraft = Aircraft(callsign="VIPER A", state=AircraftState(location=Location(36.0, 127.0, 20000.0)))
    assert aircraft._owner is None and aircraft.state.location.altitude == 20000.0
    world.add_entity(aircraft)
    # one state object, owned by the WorldState; the entity only refers to it
    assert world.state.entity_states[aircraft.id] is aircraft.state
    assert world.state_of(aircraft.id) is aircraft.state
    assert aircraft._detached is None
    aircraft.state.heading = 90.0
    assert world.state.entity_states[aircraft.id].heading == 90.0
    new_state = AircraftState(heading=180.0)
    aircraft.state = new_state                     # replacing writes into the WorldState
    assert world.state.entity_states[aircraft.id] is new_state
    world.remove_entity(aircraft.id)
    assert aircraft.id not in world.state.entity_states
    assert aircraft.state.heading == 180.0         # detached copy stays readable


def test_world_clear_drops_states() -> None:
    world = World()
    world.add_entity(Aircraft(callsign="A"))
    world.clear()
    assert world.state.entity_states == {}


def test_snapshots_are_immutable() -> None:
    state = WorldState(tick=3, time=3.0)
    aircraft = Aircraft(callsign="A")
    aircraft.attach_state(state)
    snapshot = state.snapshot()
    aircraft.state.heading = 45.0
    assert snapshot.state_of(aircraft.id).heading == 0.0      # copy, not a view
    with pytest.raises(TypeError):
        snapshot.entity_states[aircraft.id] = None
    with pytest.raises(AttributeError):
        snapshot.tick = 5


def test_engine_keeps_tick_time_and_history() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    for _ in range(400):
        engine.tick()
    state = engine.world.state
    assert state.tick == engine.clock.tick and state.time == engine.time
    assert state.metadata["position"] == "WAO1"
    history = engine.history
    assert len(history.snapshots) == 100        # every 4 s
    past = history.at(200.0)
    assert past.time == 200.0
    falcon = next(a for a in engine.world.aircraft() if a.callsign == "FALCON01")
    assert falcon.id in past.entity_states
    assert past.state_of(falcon.id) is not falcon.state
    # every aircraft state in the world is owned by the WorldState
    assert set(state.entity_states) == {a.id for a in engine.world.aircraft()}
