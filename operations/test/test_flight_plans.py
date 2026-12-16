"""
Phase 0-3e: a civil flight plan filed after the start (a separation
training encounter) reaches the core only as a PlannedFlight message
(operations.flight_plans, T14).
"""

from bus import topics, v1
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from sim.encounters import EncounterInjector


def plan(callsign: str = "ENC01", **changes) -> v1.PlannedFlight:
    fields = {
        "callsign": callsign, "category": v1.Category.CAT_CIVIL, "kind": v1.FlightKind.KIND_CIVIL,
        "aircraft_type": "A320", "formation_size": 1, "base_id": "", "planned_moa": "", "takeoff_time_s": 30.0,
        "mission_duration_s": 0.0, "destination_base": None, "handoff_chain": [], "origin": "",
        "destination": "", "ssr_code": None,
        "route": [v1.RoutePoint(identifier=f"{callsign}-A", lat_deg=36.0, lon_deg=128.0),
                  v1.RoutePoint(identifier=f"{callsign}-B", lat_deg=36.5, lon_deg=128.5)],
        "cruise_altitude_ft": 24000.0, "cruise_speed_kt": 450.0, "encounter_for": "FALCON A",
        "background": False,
    }
    fields.update(changes)
    return v1.PlannedFlight(**fields)


def engine() -> SimulationEngine:
    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    engine.tick()
    return engine


def test_a_filed_civil_plan_becomes_a_core_flight_plan_and_flies() -> None:
    eng = engine()
    ops = eng.world.operations
    before = len(ops.civil_flights)
    eng.bus.publish(topics.DAY_PLAN, plan())
    while ops.now < 31.0:
        eng.tick()
    flight = ops.civil_flights[before]
    assert len(ops.civil_flights) == before + 1
    assert (flight.callsign, flight.altitude_ft, flight.speed_kt) == ("ENC01", 24000.0, 450.0)
    assert [w.identifier for w in flight.route] == ["ENC01-A", "ENC01-B"]
    assert flight.metadata == {"encounter_for": "FALCON A"}
    assert flight.spawned and ops.handoff.owner(flight.aircraft_id) == "ACC"


def test_a_plan_the_core_cannot_clear_or_already_has_is_not_filed() -> None:
    eng = engine()
    ops = eng.world.operations
    before = len(ops.civil_flights)
    bus = eng.bus
    bus.publish(topics.DAY_PLAN, plan("ENC01"))
    eng.tick()
    bus.publish(topics.DAY_PLAN, plan("ENC01", cruise_altitude_ft=30000.0))   # already filed
    bus.publish(topics.DAY_PLAN, plan("ENC02", route=[]))                       # no route
    bus.publish(topics.DAY_PLAN, plan("ENC03", category=v1.Category.CAT_MILITARY))
    eng.tick()
    assert [f.callsign for f in ops.civil_flights[before:]] == ["ENC01"]
    assert ops.civil_flights[before].altitude_ft == 24000.0


def test_the_last_plan_per_callsign_counts_and_a_withdrawn_one_is_dropped() -> None:
    eng = engine()
    ops = eng.world.operations
    before = len(ops.civil_flights)
    bus = eng.bus
    bus.publish(topics.DAY_PLAN, plan("ENC01"))
    bus.publish(topics.DAY_PLAN, plan("ENC01", cruise_altitude_ft=30000.0))   # refiled before the core read it
    bus.publish(topics.DAY_PLAN, plan("ENC02"))
    bus.dispose(topics.DAY_PLAN, plan("ENC02"))                                # withdrawn before the core read it
    eng.tick()
    assert [(f.callsign, f.altitude_ft) for f in ops.civil_flights[before:]] == [("ENC01", 30000.0)]


def test_plans_filed_in_a_session_are_not_filed_again_after_a_reset() -> None:
    eng = engine()
    ops = eng.world.operations
    eng.simulator.operations.encounters = EncounterInjector(seed="test")   # the simulator files it
    eng.simulator.operations.encounters.file(eng.bus, plan("ENC01"))
    eng.tick()
    assert "ENC01" in [f.callsign for f in ops.civil_flights]
    eng.reset()
    eng.tick()
    assert "ENC01" not in [f.callsign for f in eng.world.operations.civil_flights]
