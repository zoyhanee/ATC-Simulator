"""
The console's static data and session values (phase 0-4d): the airspace
from the data files as the SessionInfo names it, the bases' runways and
winds from AerodromeState, the radar sites from SensorStatus, the event
line from the Event messages, and manual identity on the strip.
"""

import pytest

from bus import topics, v1
from console import control
from console.control import ConsoleControl
from console.picture import ConsolePicture
from console.statics import ConsoleStatics
from operations.flight_data import FlightDataPublisher
from operations.runway import SurfaceWind, runway_directions
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def training(position="WAO6", seed=5):
    config = WAOSessionConfig(position=position, seed=seed)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config, live_traffic=None))
    picture = ConsolePicture(engine.bus)
    picture.update()
    return engine, picture


def waypoint(w):
    return w.identifier, w.location


def test_the_airspace_is_built_from_the_data_files_as_the_session_names_it() -> None:
    engine, picture = training("WAO6")      # WAO6 has a test-flight area
    statics = ConsoleStatics()
    assert statics.update(picture.session) and not statics.update(picture.session)
    core, built = engine.world.operations.airspace, statics.airspace
    assert list(built.moas) == list(core.moas) and any(m.kind == "TEST" for m in built.moas.values())
    for moa_id, moa in core.moas.items():
        other = built.moas[moa_id]
        assert (other.polygon, other.floor_ft, other.ceiling_ft, other.kind, other.controller_position) \
            == (moa.polygon, moa.floor_ft, moa.ceiling_ft, moa.kind, moa.controller_position)
        assert (waypoint(other.entry), waypoint(other.holding_fix)) == (waypoint(moa.entry), waypoint(moa.holding_fix))
    assert built.bases == core.bases and built.wao_positions == core.wao_positions and built.adiz == core.adiz
    assert picture.has_clock and picture.session.start_clock_s == engine.world.operations.clock_offset_s


def test_a_session_without_a_clock_says_so() -> None:
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="CONFLICT"))
    picture = ConsolePicture(engine.bus)
    picture.update()
    assert engine.world.operations.clock_offset_s is None and not picture.has_clock
    assert list(picture.session.moas) == list(engine.world.operations.airspace.moas)


def test_runways_and_winds_come_before_the_first_tick_and_follow_the_instructor() -> None:
    engine, picture = training("WAO1")
    ops = engine.world.operations
    assert set(picture.aerodromes) == set(ops.runways)
    statics = ConsoleStatics()
    statics.update(picture.session)
    for base_id, state in ops.runways.items():
        shown = statics.runway(picture.aerodromes[base_id])
        assert (shown.active, shown.manual, shown.wind.label()) == (state.active, state.manual, state.wind.label())

    base_id = next(b for b, s in ops.runways.items() if s.active is not None)
    other = next(d.label for d in runway_directions(ops.aerodrome_for(base_id))
                 if d.label != ops.runways[base_id].active.label)
    ops.set_active_runway(engine.world, base_id, other)
    ops.set_wind(engine.world, base_id, SurfaceWind(90.0, 25.0))
    engine.tick()
    picture.update()
    shown = statics.runway(picture.aerodromes[base_id])
    assert shown.manual and shown.active.label == other and shown.wind.label() == "090/25"


def test_runways_are_kept_while_nobody_reads_the_strips() -> None:
    engine, _picture = training("WAO1")
    bus = engine.bus
    publisher = FlightDataPublisher(engine.world.operations)
    publisher.publish(engine.world, _NoStripReaders(bus))
    published = publisher.published
    assert published == len(engine.world.operations.runways)
    publisher.publish(engine.world, _NoStripReaders(bus))
    assert publisher.published == published        # no withdraw and publish again every tick


class _NoStripReaders:
    """The engine bus as a writer sees it when no one reads the strips or the board."""

    def __init__(self, bus):
        self.bus = bus

    def has_readers(self, topic):
        return False

    def __getattr__(self, name):
        return getattr(self.bus, name)


def test_the_radar_sites_are_the_sessions_sensors() -> None:
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="CONFLICT"))
    picture = ConsolePicture(engine.bus)
    picture.update()
    sites = ConsoleStatics.radar_sites(picture.sensors)
    model = engine.observation_model.sites
    key = lambda s: (s.code, s.latitude, s.longitude, s.range_nm, s.rotation_s, s.elevation_m)
    assert sorted(map(key, sites)) == sorted(map(key, model))
    assert ConsoleStatics.radar_sites({})       # no radar network: the default list


def test_the_event_line_reads_the_same_events_as_the_tick() -> None:
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="CONFLICT"))
    picture = ConsolePicture(engine.bus)
    picture.update()
    for _ in range(400):
        result = engine.tick()
        picture.update()
        assert [e.event_id for e in picture.take_events()] == [e.id for e in result.events if e.id]
        assert all(e.id for e in result.events)


@pytest.fixture
def offered():
    engine, picture = training("WAO1", seed=3)
    for _ in range(2000):
        engine.tick()
        picture.update()
        strip = next((s for s in picture.strips.values()
                      if s.offered_to == "WAO1" and picture.track_of(s.callsign) is not None), None)
        if strip is not None:
            return engine, picture, strip.callsign
    raise AssertionError("no flight offered")


def test_a_manual_identity_is_on_the_strip(offered) -> None:
    engine, picture, callsign = offered
    assert not picture.strip_of(callsign).identity_manual
    ConsoleControl(engine.bus, picture, "WAO1").send([control.set_identity(callsign, "I")], issuer="WAO1")
    engine.tick()
    picture.update()
    strip = picture.strip_of(callsign)
    assert strip.identity == "I" and strip.identity_manual
    assert strip.category == v1.Category.CAT_MILITARY
    assert topics.AERODROMES in topics.LATCHED


def test_an_instructor_change_is_on_the_bus_before_the_next_tick() -> None:
    engine, picture = training("WAO1")
    ops = engine.world.operations
    base_id = next(iter(ops.runways))
    ops.set_wind(engine.world, base_id, SurfaceWind(180.0, 30.0))     # paused: no tick
    picture.update()
    assert picture.aerodromes[base_id].wind_direction_deg == 180.0


def test_a_reset_publishes_the_runways_again() -> None:
    engine, picture = training("WAO1")
    engine.tick()
    picture.update()
    before = dict(picture.aerodromes)
    engine.reset()
    picture.update()
    assert set(picture.aerodromes) == set(before) == set(engine.world.operations.runways)
    late = ConsolePicture(engine.bus)       # a console that joins after the reset gets them too
    late.update()
    assert set(late.aerodromes) == set(before)
