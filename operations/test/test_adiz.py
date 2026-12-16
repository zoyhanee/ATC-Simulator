"""
ADIZ-based identification of civil traffic.
"""

from uuid import uuid4

from commands.identity_command import SetIdentityCommand
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from operations.adiz import build_adiz_zones, civil_identity_at, zones_at
from operations.chart import load_chart
from operations.operations import CivilFlight
from runtime.observation_model import PerfectObservationModel
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario

ZONES = build_adiz_zones(load_chart().kadiz)


def names(lat, lon):
    return [z.name for z in zones_at(ZONES, Location(lat, lon))]


def test_zone_membership() -> None:
    assert names(37.5, 127.0) == ["KADIZ"]            # Seoul
    assert names(33.6, 130.4) == ["JADIZ"]            # Fukuoka
    assert names(31.0, 123.5) == ["CADIZ"]            # off Shanghai
    assert "KADIZ" in names(32.12, 125.18)            # Ieodo (KADIZ / CADIZ)
    assert names(43.1, 131.9) == []                   # Vladivostok: no ADIZ


def test_kadiz_has_priority_and_every_civil_aircraft_in_kadiz_is_friendly() -> None:
    for callsign in ("CCA123", "JAL77", "AFL5", "KAL1"):
        assert civil_identity_at(ZONES, Location(32.12, 125.18), None, callsign) == "F"
        assert civil_identity_at(ZONES, Location(37.0, 127.0), None, callsign) == "F"
    assert civil_identity_at(ZONES, Location(33.6, 130.4), None, "KAL1") == "J"
    assert civil_identity_at(ZONES, Location(31.0, 123.5), None, "KAL1") == "C"


def test_outside_adiz_falls_back_to_country_of_registration() -> None:
    assert civil_identity_at(ZONES, Location(43.1, 131.9), "150000", None) == "R"
    assert civil_identity_at(ZONES, Location(43.1, 131.9), None, "CCA1") == "C"


def test_jadiz_cadiz_overlap_uses_registration_country() -> None:
    senkaku = Location(25.75, 123.5)
    assert names(25.75, 123.5) == ["JADIZ", "CADIZ"]
    assert civil_identity_at(ZONES, senkaku, None, "CCA1") == "C"
    assert civil_identity_at(ZONES, senkaku, None, "JAL1") == "J"
    assert civil_identity_at(ZONES, senkaku, None, "UAL1") == "J"


def _civil(world, ops, lat, lon, heading=270.0):
    aircraft = Aircraft(
        id=uuid4(), callsign="CCA999", aircraft_type="A320",
        category=AircraftCategory.CIVIL,
        state=AircraftState(location=Location(lat, lon, 33000), heading=heading,
                            ground_speed=480.0, target_heading=heading, target_speed=480.0),
    )
    world.add_entity(aircraft)
    ops.handoff.assign(aircraft.id, "ACC")
    ops.register_callsign(aircraft.id, aircraft.callsign)
    ops.identities[aircraft.id] = civil_identity_at(ops.adiz_zones, aircraft.state.location, None, aircraft.callsign)
    return aircraft


def test_identity_follows_the_aircraft_across_the_adiz_boundary() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    world, ops = engine.world, engine.world.operations
    # in JADIZ just east of the KADIZ line (36.0N 130.5E - 37.28N 133E), westbound
    aircraft = _civil(world, ops, 36.3, 131.5)
    # the core re-identifies the civil flights it has a plan for, at their system track (phase 0-3d)
    ops.civil_flights.append(CivilFlight(aircraft.callsign, "A320", 0.0, [], 33000.0, 480.0,
                                         spawned=True, aircraft_id=aircraft.id))
    assert ops.identity_of(aircraft.id) == "J"
    events = []
    for _ in range(600):
        events += engine.tick().events
    assert ops.identity_of(aircraft.id) == "F"
    changes = [e for e in events if e.kind == EventKind.TRACK_IDENTITY_CHANGED]
    assert changes and changes[-1].data["automatic"] and changes[-1].data["adiz"] == "KADIZ"


def test_manual_identity_is_kept_until_auto() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    world, ops = engine.world, engine.world.operations
    aircraft = _civil(world, ops, 37.0, 127.0)
    ops.civil_flights.append(CivilFlight(aircraft.callsign, "A320", 0.0, [], 33000.0, 480.0,
                                         spawned=True, aircraft_id=aircraft.id))
    assert ops.identity_of(aircraft.id) == "F"
    engine.submit_command(SetIdentityCommand(aircraft_id=aircraft.id, code="S", issuer="WAO1"))
    for _ in range(20):
        engine.tick()
    assert ops.identity_of(aircraft.id) == "S"
    engine.submit_command(SetIdentityCommand(aircraft_id=aircraft.id, code="AUTO", issuer="WAO1"))
    engine.tick()
    assert ops.identity_of(aircraft.id) == "F"
    assert aircraft.id not in ops.manual_identities


def test_auto_identification_after_a_manual_id_uses_the_system_track() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    world, ops = engine.world, engine.world.operations
    aircraft = _civil(world, ops, 37.0, 127.0)
    ops.civil_flights.append(CivilFlight(aircraft.callsign, "A320", 0.0, [], 33000.0, 480.0,
                                         spawned=True, aircraft_id=aircraft.id))
    engine.submit_command(SetIdentityCommand(aircraft_id=aircraft.id, code="S", issuer="WAO1"))
    for _ in range(20):
        engine.tick()
    # the aircraft (truth) moves into JADIZ; the core's track is still in KADIZ
    aircraft.state.location = Location(36.3, 131.5, 33000)
    ops.clear_manual_identity(world, aircraft.id, "WAO1")
    assert ops.identity_of(aircraft.id) == "F"


def test_a_flight_the_core_does_not_know_keeps_its_identity_on_auto() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    world, ops = engine.world, engine.world.operations
    aircraft = _civil(world, ops, 36.3, 131.5)                  # in JADIZ; no flight plan, no ADS-B flight
    for _ in range(20):
        engine.tick()
    assert ops.picture.aircraft_states.get(aircraft.id) is not None   # it has a system track
    ops.set_identity(world, aircraft.id, "S", source="WAO1")
    ops.clear_manual_identity(world, aircraft.id, "WAO1")
    assert ops.identity_of(aircraft.id) == "S" and aircraft.id not in ops.manual_identities
