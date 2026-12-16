"""
Entity catalogue, Flight vs Aircraft, agents staffing controllers and
the relationship graph (ontology 01 / 02).
"""

import json

from commands.mcrc_commands import AcceptHandoffCommand
from controller.rule_based_wao import RuleBasedWAO
from knowledge.flight import FlightPhase
from replay.replay_session import ReplaySession
from replay.test.test_replay import H, record
from runtime.relationships import PREDICATES
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def _engine(position="WAO6", ai=True, start=13 * H, duration=3600, seed=3):
    cfg = WAOSessionConfig(position=position, difficulty="HARD", start_clock_s=start, duration_s=duration, seed=seed)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    if ai:
        ops = engine.operations
        engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
    return engine


def _run(engine, seconds):
    end = engine.time + seconds
    while engine.time < end and not engine.is_finished():
        engine.tick()


def test_static_catalog() -> None:
    engine = _engine()
    engine.tick()
    catalog = engine.core_world.catalog
    graph = engine.core_world.relationships
    assert catalog.built
    daegu = catalog.airport("DAEGU")
    assert daegu and catalog.get(daegu).attributes["military"]
    assert "Sector:WAO6" in graph.objects("Controller:WAO6", "responsibleFor")
    assert daegu in graph.objects("Sector:WAO6", "contains")
    assert graph.objects(daegu, "hasRunway")
    assert {"Physical", "Agent", "Logical", "Environmental"} <= {e.category for e in catalog.entries.values()}
    for rel in [*graph.active.values(), *engine.world.truth_relationships.active.values()]:
        assert rel.predicate in PREDICATES
        subject_kinds, object_kinds = PREDICATES[rel.predicate]
        assert rel.subject.split(":")[0] in subject_kinds.split("|"), rel
        assert rel.object.split(":")[0] in object_kinds.split("|"), rel


def test_agent_staffs_controller_and_ai_toggle() -> None:
    engine = _engine()
    engine.tick()
    graph = engine.core_world.relationships
    assert graph.subjects("staffs", "Controller:WAO6") == ["Agent:RuleBasedWAO@WAO6"]
    assert graph.subjects("staffs", "Controller:WAO5") == ["Agent:SIM"]
    engine.controllers[0].enabled = False          # trainee takes over
    _run(engine, 8)
    assert graph.subjects("staffs", "Controller:WAO6") == ["Agent:HUMAN@WAO6"]
    assert engine.operators["WAO6"] == "HUMAN@WAO6"


def test_flight_operates_aircraft_and_lifecycle() -> None:
    engine = _engine()
    _run(engine, 2400)
    catalog = engine.core_world.catalog
    graph = engine.core_world.relationships
    sorties = [f for f in catalog.flights.values() if f.kind.value == "SORTIE"]
    assert sorties
    seen_phases = {p for f in sorties for p, _t in f.phase_history}
    assert {"SCHEDULED", "DEPARTURE", "ENROUTE", "MISSION"} <= seen_phases
    airborne = [f for f in sorties if f.phase in (FlightPhase.ENROUTE, FlightPhase.MISSION, FlightPhase.DEPARTURE)]
    assert airborne
    for flight in airborne:
        aircraft = engine.world.get_entity(flight.aircraft_id)
        assert graph.objects(flight.entity_id, "operates") == [f"Aircraft:{aircraft.id}"]
        assert graph.subjects("flies", flight.entity_id) == [f"Pilot:{flight.callsign}"]
        owner = engine.operations.handoff.owner(aircraft.id)
        assert f"Controller:{owner}" in graph.subjects("controls", flight.entity_id)
        assert graph.objects(flight.entity_id, "departsFrom") == [catalog.airport(flight.origin)]
    mission = [f for f in sorties if f.phase is FlightPhase.MISSION]
    assert mission
    assert graph.find(subject=mission[0].entity_id, predicate="assignedTo")[0].state == "Active"
    # sorties in their MOA are located in it (what only the simulated world shows)
    aircraft_id = f"Aircraft:{mission[0].aircraft_id}"
    located = engine.world.truth_relationships.objects(aircraft_id, "locatedIn")
    assert any(o.startswith("Sector:") for o in located)
    # completed relationships are kept with `until`
    assert any(r.until_tick is not None and r.state == "Completed" for r in graph.ended)


def test_handoff_offer_is_assigned_control(tmp_path) -> None:
    engine = _engine(position="WAO1", ai=False, start=10 * H, duration=900)
    ops = engine.operations
    graph = engine.core_world.relationships
    found = False
    while engine.time < 900 and not found:
        engine.tick()
        for aircraft in engine.world.aircraft():
            if ops.handoff.offered_to(aircraft.id) == "WAO1" and engine.time % 4 == 0:
                flight = engine.core_world.catalog.flight_for(aircraft.id)
                if flight is None:
                    continue
                rel = graph.find(subject="Controller:WAO1", predicate="controls", object=flight.entity_id)
                if rel:
                    assert rel[0].state == "Assigned"
                    engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft.id, issuer="WAO1"))
                    _run(engine, 8)
                    assert graph.find(subject="Controller:WAO1", predicate="controls",
                                      object=flight.entity_id)[0].state == "Active"
                    found = True
                    break
    assert found


def test_relationships_recorded_and_replayed(tmp_path) -> None:
    path = tmp_path / "rel.jsonl"
    cfg = WAOSessionConfig(position="WAO6", difficulty="HARD", start_clock_s=13 * H, duration_s=1500, seed=4)
    record(path, WAOTrainingScenario(config=cfg), name="WAO6")
    records = [json.loads(line) for line in open(path)]
    catalog = [r for r in records if r["type"] == "catalog"]
    assert len(catalog) == 1 and catalog[0]["entities"] and catalog[0]["relationships"]
    checkpoint = [r for r in records if r["type"] == "checkpoint"][-1]
    assert checkpoint["flights"] and checkpoint["relationships"]
    staffed = [r for r in records if r.get("kind") == "CONTROLLER_STAFFED"]
    assert staffed and staffed[0]["data"]["agent"] == "RuleBasedWAO@WAO6"
    report = ReplaySession(str(path)).verify()
    assert report.ok, report
