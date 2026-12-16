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


def test_the_simulator_allocates_the_ssr_codes_and_the_core_takes_the_filed_one() -> None:
    """
    Phase 0-6c3c3 (user's choice 2026-12-16): the simulator allocates the
    codes of its plan in the core's order, files a later plan with its
    code, and the transponder of the flight replies with it.
    """
    eng = engine()
    ops, script = eng.world.operations, eng.simulator.operations.script
    planned = {s.callsign: s.ssr_code for s in script.sorties.values()}
    planned |= {f.callsign: f.ssr_code for f in script.civil_flights}
    assert planned and planned == {callsign: ops.ssr.code_of(callsign) for callsign in planned}

    eng.bus.publish(topics.DAY_PLAN, plan(ssr_code=0o3456))
    eng.bus.publish(topics.DAY_PLAN, plan("ENC02"))                  # no code: both sides allocate the same
    while ops.now < 31.0:
        eng.tick()
    assert ops.ssr.code_of("ENC01") == 0o3456
    assert ops.ssr.code_of("ENC02") == script.ssr.code_of("ENC02") is not None
    for callsign in ("ENC01", "ENC02"):
        flight = next(f for f in ops.civil_flights if f.callsign == callsign)
        aircraft = eng.world.get_entity(flight.aircraft_id)
        assert aircraft.metadata["transponder_3a"] == ops.ssr.code_of(callsign)


def test_a_code_either_side_cannot_take_is_replaced_by_the_same_code_on_both() -> None:
    eng = engine()
    ops, script = eng.world.operations, eng.simulator.operations.script
    taken = next(iter(ops.ssr.by_code))
    eng.bus.publish(topics.DAY_PLAN, plan(ssr_code=taken))                     # another flight's
    eng.bus.publish(topics.DAY_PLAN, plan("ENC02", ssr_code=0o7700))           # emergency, never given
    eng.bus.publish(topics.DAY_PLAN, plan("ENC03", ssr_code=0o4100))           # military block
    while ops.now < 31.0:
        eng.tick()
    for callsign in ("ENC01", "ENC02", "ENC03"):
        code = ops.ssr.code_of(callsign)
        assert code not in (None, taken, 0o7700, 0o4100) and code == script.ssr.code_of(callsign)
        flight = next(f for f in ops.civil_flights if f.callsign == callsign)
        assert eng.world.get_entity(flight.aircraft_id).metadata["transponder_3a"] == code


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
