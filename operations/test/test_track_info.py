"""
Phase 0-3e: the data block (Operations.track_info) and the flight strip
of a flight come from the core's own data, not from the simulated
aircraft; strips are published for the flights the core manages only.
"""

from bus import topics
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from knowledge.nav_mode import NavMode
from operations.operations import TrackInfo
from recording.track_info import recorded_track_info
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario


def _airborne():
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    while not any(ops.sortie_for(a.id) is not None for a in engine.world.aircraft()):
        engine.tick()
    for _ in range(30):
        engine.tick()
    aircraft = next(a for a in engine.world.aircraft() if ops.sortie_for(a.id) is not None)
    return engine, ops, aircraft


def test_the_data_block_does_not_read_the_simulated_aircraft() -> None:
    _engine, ops, aircraft = _airborne()
    before = ops.track_info(aircraft.id)
    sortie = ops.sortie_for(aircraft.id)
    assert (before.aircraft_type, before.formation_size) == (sortie.aircraft_type, sortie.formation_size)
    assert before.fuel_minutes == ops.flight_store.get(aircraft.id).fuel_min
    aircraft.aircraft_type, aircraft.formation_size, aircraft.nav_mode = "C-130", 9, NavMode.HOLD
    aircraft.category = AircraftCategory.CIVIL
    aircraft.state.fuel_minutes = 1.0
    aircraft.metadata.update(origin="XXXX", destination="YYYY", adsb_hex="000001")
    assert ops.track_info(aircraft.id) == before
    # the record keeps the simulated aircraft's values (session log, dataset)
    recorded = recorded_track_info(ops, aircraft)
    assert (recorded.aircraft_type, recorded.nav_mode, recorded.track_source) == ("C-130", "HOLD", "ADSB")


def test_strips_go_to_the_flights_the_core_manages_only() -> None:
    engine, ops, aircraft = _airborne()
    stray = Aircraft(callsign="STRAY1", aircraft_type="A320", category=AircraftCategory.CIVIL,
                     state=AircraftState(location=Location(36.0, 128.0, 20000.0)))
    engine.world.add_entity(stray)
    reader = ops.engine_bus().reader(topics.FLIGHT_STRIPS)
    ops.publish_flight_data(engine.world)
    callsigns = {strip.callsign for strip in reader.take()}
    assert ops.callsign_for(aircraft.id) in callsigns and "STRAY1" not in callsigns
    assert ops.track_info(stray.id) is None
    assert isinstance(ops.track_info(aircraft), TrackInfo)          # an object with the flight's id works too
