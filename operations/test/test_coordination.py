"""
Coordination boundary (phase 0-2 slices C1-C2): the simulated positions
and traffic act on the operational state only through Coordination
messages, and the core applies them (Operations.apply_coordination).
The tests send as the simulator does (sim.operations, phase 0-6c3a) and
have the core take it (SimulationEngine.take_between_ticks, 0-6c3b2).
"""

import ast
from pathlib import Path

import pytest

from bus import topics, v1
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from operations.adiz import civil_identity_at
from operations.operations import CivilFlight
from operations.runway import runway_directions
from operations.sortie import SortieStatus
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from sim.exercise_script import CivilPlan

K = v1.CoordinationKind


def _offered_sortie(events: list | None = None):
    """The first sortie base departure control offers to the trainee."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    for _ in range(5000):
        step = engine.tick()
        if events is not None:
            events.extend(e for e in step.events if getattr(e, "kind", None))
        for sortie in ops.sorties.values():
            if (
                sortie.kind != "TRANSIT"
                and sortie.aircraft_id is not None
                and ops.handoff.offered_to(sortie.aircraft_id) == ops.trainee_position
            ):
                return engine, ops, sortie
    raise AssertionError("no sortie offered to the trainee")


def test_departure_offer_travels_on_the_engine_bus() -> None:
    engine, ops, sortie = _offered_sortie()
    # the core's side publishes through its counting view of the engine's bus (phase 0-6c5m)
    assert ops.coordination.bus is engine.core_bus and engine.core_bus.bus is engine.bus
    assert engine.bus.published[topics.COORDINATION] >= 1
    assert ops.coordination.stats["CO_HANDOFF_OFFER"] >= 1
    assert ops.handoff.owner(sortie.aircraft_id).startswith("DEP-")


def test_departure_control_activates_the_sortie() -> None:
    events = []
    engine, ops, sortie = _offered_sortie(events)
    aircraft_id = sortie.aircraft_id
    assert aircraft_id == ops.aircraft_id_for(sortie.callsign)
    assert ops.sortie_for(aircraft_id) is sortie and ops.callsign_for(aircraft_id) == sortie.callsign
    assert sortie.status is SortieStatus.DEPARTURE and sortie.airborne_time is not None
    assert sortie.callsign in ops.board.status(sortie.assigned_moa).reserved_by
    spawned = next(e for e in events if e.kind == EventKind.AIRCRAFT_SPAWNED and e.data["callsign"] == sortie.callsign)
    assert spawned.source == ops.handoff.owner(aircraft_id) == f"DEP-{sortie.base_id}"
    assert spawned.data["category"] == "MILITARY" and spawned.data["base"] == sortie.base_id
    offered = next(e for e in events if e.kind == EventKind.HANDOFF_OFFERED and e.data["callsign"] == sortie.callsign)
    assert events.index(spawned) < events.index(offered)
    assert ops.coordination.stats["CO_FLIGHT_ACTIVATED"] >= 1


def test_background_occupants_are_activated_by_the_moa_controller() -> None:
    engine, ops, _ = _offered_sortie()
    occupants = [s for s in ops.sorties.values()
                 if s.initial_moa_occupant and s.status is SortieStatus.WEAPONS_CONTROL]
    assert occupants
    for sortie in occupants:
        moa = ops.airspace.moas[sortie.assigned_moa]
        assert ops.handoff.owner(sortie.aircraft_id) == moa.controller_position
        assert ops.board.status(moa.identifier).occupant == sortie.callsign
        assert sortie.cdcm_by == "SIM" and ops.identity_of(sortie.aircraft_id) == (sortie.cdcm_expected or "F")


def test_civil_flight_enters_and_leaves_under_acc() -> None:
    engine, ops, _ = _offered_sortie()
    sim = engine.simulator.operations
    world = engine.world
    engine.core_world.drain_events()
    route = [Waypoint(identifier="T-A", location=Location(36.0, 127.0)),
             Waypoint(identifier="T-B", location=Location(36.5, 127.5))]
    flight = CivilFlight(callsign="TST123", aircraft_type="A320", spawn_time=ops.now, route=route,
                         altitude_ft=31000.0, speed_kt=450.0, metadata={"encounter_for": "FALCON01"})
    ops.civil_flights.append(flight)                        # the core's flight plan
    sim.script.civil_flights.append(CivilPlan.of(flight))   # the simulator's copy (T12)
    sim.traffic.spawn_civil(world)
    engine.take_between_ticks()                             # the core takes what the simulator sent
    aircraft_id = ops.aircraft_id_for("TST123")
    assert world.has_entity(aircraft_id) and ops.handoff.owner(aircraft_id) == "ACC"
    assert ops.callsign_for(aircraft_id) == "TST123"
    entry = world.get_entity(aircraft_id).state.location
    assert ops.identity_of(aircraft_id) == civil_identity_at(ops.adiz_zones, entry, None, "TST123")
    (spawned,) = engine.core_world.drain_events()
    assert spawned.kind == EventKind.AIRCRAFT_SPAWNED and spawned.source == "ACC"
    assert spawned.data == {"callsign": "TST123", "category": "CIVIL", "aircraft_type": "A320",
                            "encounter_for": "FALCON01"}

    world.remove_entity(aircraft_id)
    sim.coordination.send(world, K.CO_FLIGHT_TERMINATED, from_position="ACC", callsign="TST123",
                          text="left sector")
    engine.take_between_ticks()
    assert ops.handoff.owner(aircraft_id) is None
    (removed,) = engine.core_world.drain_events()
    assert removed.kind == EventKind.AIRCRAFT_REMOVED and removed.data["reason"] == "left sector"


def test_other_wao_reports_the_cdcm() -> None:
    engine, ops, sortie = _offered_sortie()
    sim = engine.simulator.operations
    world = engine.world
    engine.core_world.drain_events()
    sim.coordination.send(world, K.CO_IDENTITY_SET, from_position="WAO2", callsign=sortie.callsign, text="I")
    engine.take_between_ticks()
    assert ops.identity_of(sortie.aircraft_id) == "I"
    assert (sortie.cdcm_code, sortie.cdcm_by) == ("I", "WAO2")
    assert [e.kind for e in engine.core_world.drain_events()] == [EventKind.TRACK_IDENTITY_CHANGED, EventKind.CDCM]


def test_weapons_controller_accepts_starts_delays_and_ends_the_mission() -> None:
    engine, ops, sortie = _offered_sortie()
    sim = engine.simulator.operations
    world, aircraft_id = engine.world, sortie.aircraft_id
    ops.handoff.accept(aircraft_id, ops.trainee_position)
    moa = ops.airspace.moas[sortie.assigned_moa]
    wc = moa.controller_position
    ops.offer_handoff(engine.core_world, aircraft_id, ops.trainee_position, wc)
    engine.core_world.drain_events()
    sent = dict(ops.coordination.stats)

    release = ops.now + 1800.0
    sim.coordination.send(world, K.CO_HANDOFF_ACCEPT, from_position=wc, callsign=sortie.callsign)
    sim.coordination.send(world, K.CO_MISSION_STARTED, from_position=wc, callsign=sortie.callsign,
                          moa_id=moa.identifier, value=release)
    engine.take_between_ticks()
    assert ops.handoff.owner(aircraft_id) == wc
    assert ops.board.status(moa.identifier).occupant == sortie.callsign
    assert sortie.status is SortieStatus.WEAPONS_CONTROL and sortie.occupant_release_time == release
    accepted, started = engine.core_world.drain_events()
    assert accepted.kind == EventKind.HANDOFF_ACCEPTED and accepted.source == wc
    assert accepted.data["from_position"] == ops.trainee_position and accepted.data["to_position"] == wc
    assert started.kind == EventKind.MISSION_STARTED
    assert started.data["moa"] == moa.identifier and started.data["expected_release_time"] == release

    sim.coordination.send(world, K.CO_MOA_DELAY, from_position=wc, moa_id=moa.identifier,
                          callsign=sortie.callsign, value=release + 600.0, value2=release)
    engine.take_between_ticks()
    assert ops.board.status(moa.identifier).expected_release_time == release + 600.0
    assert sortie.occupant_release_time == release + 600.0
    (delayed,) = engine.core_world.drain_events()
    assert delayed.kind == EventKind.MOA_DELAY_REPORTED
    assert delayed.data == {"moa": moa.identifier, "occupant": sortie.callsign,
                            "previous_release_time": release, "new_release_time": release + 600.0}

    sim.coordination.send(world, K.CO_MISSION_COMPLETED, from_position=wc, moa_id=moa.identifier,
                          callsign=sortie.callsign)
    engine.take_between_ticks()
    assert ops.board.status(moa.identifier).occupant is None
    assert sortie.status is SortieStatus.COMPLETE and ops.handoff.owner(aircraft_id) is None
    assert [e.kind for e in engine.core_world.drain_events()] == [EventKind.MISSION_COMPLETED, EventKind.MOA_RELEASED]

    for kind in ("CO_HANDOFF_ACCEPT", "CO_MISSION_STARTED", "CO_MOA_DELAY", "CO_MISSION_COMPLETED"):
        assert ops.coordination.stats[kind] == sent.get(kind, 0) + 1


def test_flight_terminated_ends_the_flight() -> None:
    engine, ops, sortie = _offered_sortie()
    sim = engine.simulator.operations
    world = engine.world
    ops.handoff.accept(sortie.aircraft_id, ops.trainee_position)
    engine.core_world.drain_events()
    sim.coordination.send(world, K.CO_FLIGHT_TERMINATED, from_position="APP-SUWON",
                          callsign=sortie.callsign, text="landed RKSW")
    engine.take_between_ticks()
    assert ops.handoff.owner(sortie.aircraft_id) is None
    assert sortie.status is SortieStatus.COMPLETE
    (removed,) = engine.core_world.drain_events()
    assert removed.kind == EventKind.AIRCRAFT_REMOVED and removed.source == "APP-SUWON"
    assert removed.data == {"callsign": sortie.callsign, "reason": "landed RKSW"}


def test_unhandled_coordination_is_rejected() -> None:
    engine, _, sortie = _offered_sortie()
    sim = engine.simulator.operations
    with pytest.raises(ValueError):
        sim.coordination.send(engine.world, K.CO_MOA_RELEASED, moa_id=sortie.assigned_moa, callsign=sortie.callsign)
        engine.take_between_ticks()


def test_the_instructor_sets_a_runway_and_the_wind_by_message() -> None:
    """Phase 0-6b3d: the core changes its aerodrome state on CO_ACTIVE_RUNWAY / CO_SURFACE_WIND."""
    engine, ops, _ = _offered_sortie()
    sim = engine.simulator.operations
    world = engine.world
    base = next(b for b, s in ops.runways.items() if s.active is not None and ops.aerodrome_for(b) is not None)
    engine.core_world.drain_events()
    sim.coordination.send(world, K.CO_SURFACE_WIND, from_position="INSTRUCTOR", base_id=base, value=270.0,
                          value2=10.0)
    engine.take_between_ticks()
    assert (ops.runways[base].wind.direction_deg, ops.runways[base].wind.speed_kt) == (270.0, 10.0)
    other = next(d.label for d in runway_directions(ops.aerodrome_for(base))
                 if d.label != ops.runways[base].active.label)
    sim.coordination.send(world, K.CO_ACTIVE_RUNWAY, from_position="INSTRUCTOR", base_id=base, text=other)
    engine.take_between_ticks()
    assert ops.runways[base].active.label == other and ops.runways[base].manual
    sim.coordination.send(world, K.CO_ACTIVE_RUNWAY, from_position="INSTRUCTOR", base_id=base)
    engine.take_between_ticks()
    assert not ops.runways[base].manual                   # empty: back to the wind
    changes = (EventKind.WIND_CHANGED, EventKind.ACTIVE_RUNWAY_CHANGED)
    events = [e for e in engine.core_world.drain_events() if e.kind in changes]
    assert events and events[0].kind == EventKind.WIND_CHANGED and events[0].source == "INSTRUCTOR"
    with pytest.raises(ValueError):
        sim.coordination.send(world, K.CO_SURFACE_WIND, base_id="NOWHERE", value=0.0, value2=0.0)
        engine.take_between_ticks()
    with pytest.raises(ValueError):
        sim.coordination.send(world, K.CO_SURFACE_WIND, base_id=base, value=90.0)
        engine.take_between_ticks()


CORE_STATE_CALLS = {"accept", "offer", "assign", "remove", "occupy", "release", "delay", "reserve"}
CORE_OWNERS = {"handoff", "board"}
CORE_ACTIONS = {"emit", "offer_handoff", "set_identity", "register_callsign", "apply_coordination"}
CORE_FIELDS = {"status", "occupant_release_time", "assigned_moa", "cdcm_code", "cdcm_expected", "airborne_time"}
CORE_TABLES = {"identities", "_callsigns", "_sortie_by_aircraft"}


@pytest.mark.parametrize("module", ["positions.py", "traffic.py"])
def test_simulated_side_changes_core_state_only_by_message(module: str) -> None:
    source = Path(__file__).resolve().parents[2] / "sim" / module
    tree = ast.parse(source.read_text(encoding="utf-8"))
    offending = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            if node.func.attr in CORE_ACTIONS:
                offending.append((node.lineno, node.func.attr))
            elif (
                node.func.attr in CORE_STATE_CALLS
                and isinstance(receiver, ast.Attribute)
                and receiver.attr in CORE_OWNERS
            ):
                offending.append((node.lineno, f"{receiver.attr}.{node.func.attr}"))
        if isinstance(node, (ast.Assign, ast.AugAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr in CORE_FIELDS:
                    offending.append((target.lineno, target.attr))
                if (
                    isinstance(target, ast.Subscript)
                    and isinstance(target.value, ast.Attribute)
                    and target.value.attr in CORE_TABLES
                ):
                    offending.append((target.lineno, target.value.attr))
    assert offending == []


def test_a_civil_flight_started_without_a_position_is_unknown() -> None:
    engine, ops, _ = _offered_sortie()
    sim = engine.simulator.operations
    world = engine.world
    route = [Waypoint(identifier="T-A", location=Location(36.0, 127.0)),
             Waypoint(identifier="T-B", location=Location(36.5, 127.5))]
    flight = CivilFlight(callsign="TST124", aircraft_type="A320", spawn_time=ops.now,
                         route=route, altitude_ft=31000.0, speed_kt=450.0)
    flight.aircraft_id = ops.aircraft_id_for("TST124")
    ops.civil_flights.append(flight)
    sim.coordination.send(world, K.CO_FLIGHT_ACTIVATED, from_position="ACC", callsign="TST124")
    engine.take_between_ticks()
    assert ops.identities[flight.aircraft_id] == "U"             # set by the activation, not the default
    assert ops.handoff.owner(flight.aircraft_id) == "ACC"
