"""
Phase 0-3e: a civil flight plan filed after the start (a separation
training encounter) reaches the core only as a PlannedFlight message
(operations.flight_plans, T14); since phase 0-6c3c3b on
topics.FLIGHT_PLAN_FILED, with its place in the tick.
"""

from bus import Disposed, topics, v1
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
        "background": False, "order": None,
    }
    fields.update(changes)
    return v1.PlannedFlight(**fields)


def engine() -> SimulationEngine:
    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    engine.tick()
    return engine


def test_a_filed_civil_plan_becomes_a_core_flight_plan_and_flies() -> None:
    eng = engine()
    ops = eng.operations
    before = len(ops.civil_flights)
    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan())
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
    ops, script = eng.operations, eng.simulator.operations.script
    planned = {s.callsign: s.ssr_code for s in script.sorties.values()}
    planned |= {f.callsign: f.ssr_code for f in script.civil_flights}
    assert planned and planned == {callsign: ops.ssr.code_of(callsign) for callsign in planned}

    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan(ssr_code=0o3456))
    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC02"))                  # no code: both sides allocate the same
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
    ops, script = eng.operations, eng.simulator.operations.script
    taken = next(iter(ops.ssr.by_code))
    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan(ssr_code=taken))                     # another flight's
    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC02", ssr_code=0o7700))           # emergency, never given
    eng.bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC03", ssr_code=0o4100))           # military block
    while ops.now < 31.0:
        eng.tick()
    for callsign in ("ENC01", "ENC02", "ENC03"):
        code = ops.ssr.code_of(callsign)
        assert code not in (None, taken, 0o7700, 0o4100) and code == script.ssr.code_of(callsign)
        flight = next(f for f in ops.civil_flights if f.callsign == callsign)
        assert eng.world.get_entity(flight.aircraft_id).metadata["transponder_3a"] == code


def test_a_plan_the_core_cannot_clear_or_already_has_is_not_filed() -> None:
    eng = engine()
    ops = eng.operations
    before = len(ops.civil_flights)
    bus = eng.bus
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC01"))
    eng.tick()
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC01", cruise_altitude_ft=30000.0))   # already filed
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC02", route=[]))                       # no route
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC03", category=v1.Category.CAT_MILITARY))
    eng.tick()
    assert [f.callsign for f in ops.civil_flights[before:]] == ["ENC01"]
    assert ops.civil_flights[before].altitude_ft == 24000.0


def test_plans_are_filed_in_order_and_a_refiled_callsign_is_ignored() -> None:
    eng = engine()
    ops, script = eng.operations, eng.simulator.operations.script
    before, planned = len(ops.civil_flights), len(script.civil_flights)
    bus = eng.bus
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC02"))
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC01"))
    bus.publish(topics.FLIGHT_PLAN_FILED, plan("ENC01", cruise_altitude_ft=30000.0))   # already filed
    eng.tick()
    filed = [(f.callsign, f.altitude_ft) for f in ops.civil_flights[before:]]
    assert filed == [("ENC02", 24000.0), ("ENC01", 24000.0)]
    assert [(f.callsign, f.altitude_ft) for f in script.civil_flights[planned:]] == filed


def test_an_encounter_reaches_the_core_at_its_step_and_is_counted_by_the_lockstep() -> None:
    """
    Phase 0-6c3c3b: the simulator files an encounter in its transit step
    (SS_TRANSITS) on a topic without a key, so that a lockstep across two
    processes counts it, and the core files it before it takes the
    simulator's civil step, which starts the flight in the same tick (the
    core runs its steps after the simulator's since phase 0-6c5i).
    """
    from bus.dds import QOS_TABLE

    assert topics.FLIGHT_PLAN_FILED not in topics.LATCHED and QOS_TABLE[topics.FLIGHT_PLAN_FILED][3] is False
    eng = engine()
    ops, simulated = eng.operations, eng.simulator.operations
    simulated.encounters = EncounterInjector(seed="test")
    filed = plan("ENC01", takeoff_time_s=ops.now)
    seen: list = []
    take = eng.core.take_from_simulator

    def core_takes(step) -> None:
        if step in (v1.SimStep.SS_TRANSITS, v1.SimStep.SS_CIVIL):
            seen.append([f.callsign for f in ops.civil_flights])
        take(step)

    eng.core.take_from_simulator = core_takes
    fly_transits = simulated.fly_transits

    def transit_step(world) -> None:
        fly_transits(world)
        with simulated.outbox.step(v1.SimStep.SS_TRANSITS):
            if filed.order is None:
                simulated.encounters.file(simulated, filed)

    simulated.fly_transits = transit_step
    eng.tick()
    assert filed.order is not None and filed.order.step == v1.SimStep.SS_TRANSITS
    assert "ENC01" not in seen[0] and "ENC01" in seen[1]          # filed at SS_TRANSITS, not before
    flight = next(f for f in ops.civil_flights if f.callsign == "ENC01")
    assert flight.spawned and flight.aircraft_id in eng.world.entities


def test_plans_filed_in_a_session_are_not_filed_again_after_a_reset() -> None:
    eng = engine()
    ops = eng.operations
    eng.simulator.operations.encounters = EncounterInjector(seed="test")   # the simulator files it
    console = eng.bus.reader(topics.DAY_PLAN)                              # an open console's copy
    eng.simulator.operations.encounters.file(eng.simulator.operations, plan("ENC01"))
    eng.tick()
    assert "ENC01" in [f.callsign for f in ops.civil_flights]
    console.take()
    eng.reset()
    assert any(isinstance(m, Disposed) and m.message.callsign == "ENC01" for m in console.take())
    eng.tick()
    assert "ENC01" not in [f.callsign for f in eng.operations.civil_flights]
