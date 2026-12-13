"""
Coordination boundary (phase 0-2 slice C1): the simulated positions act
on the operational state only through Coordination messages, and the
core applies them (Operations.apply_coordination).
"""

import ast
from pathlib import Path

import pytest

from bus import topics, v1
from operations.sortie import SortieStatus
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario

K = v1.CoordinationKind


def _offered_sortie():
    """The first sortie base departure control offers to the trainee."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    for _ in range(5000):
        engine.tick()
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
    assert ops.coordination.bus is engine.bus
    assert engine.bus.published[topics.COORDINATION] >= 1
    assert ops.coordination.stats["CO_HANDOFF_OFFER"] >= 1
    assert ops.handoff.owner(sortie.aircraft_id).startswith("DEP-")


def test_weapons_controller_accepts_starts_delays_and_ends_the_mission() -> None:
    engine, ops, sortie = _offered_sortie()
    world, aircraft_id = engine.world, sortie.aircraft_id
    ops.handoff.accept(aircraft_id, ops.trainee_position)
    moa = ops.airspace.moas[sortie.assigned_moa]
    wc = moa.controller_position
    ops.offer_handoff(world, aircraft_id, ops.trainee_position, wc)
    world.drain_events()
    sent = dict(ops.coordination.stats)

    release = ops.now + 1800.0
    ops.coordination.send(world, K.CO_HANDOFF_ACCEPT, from_position=wc, callsign=sortie.callsign)
    ops.coordination.send(world, K.CO_MISSION_STARTED, from_position=wc, callsign=sortie.callsign,
                          moa_id=moa.identifier, value=release)
    assert ops.handoff.owner(aircraft_id) == wc
    assert ops.board.status(moa.identifier).occupant == sortie.callsign
    assert sortie.status is SortieStatus.WEAPONS_CONTROL and sortie.occupant_release_time == release
    accepted, started = world.drain_events()
    assert accepted.kind == EventKind.HANDOFF_ACCEPTED and accepted.source == wc
    assert accepted.data["from_position"] == ops.trainee_position and accepted.data["to_position"] == wc
    assert started.kind == EventKind.MISSION_STARTED
    assert started.data["moa"] == moa.identifier and started.data["expected_release_time"] == release

    ops.coordination.send(world, K.CO_MOA_DELAY, from_position=wc, moa_id=moa.identifier,
                          callsign=sortie.callsign, value=release + 600.0, value2=release)
    assert ops.board.status(moa.identifier).expected_release_time == release + 600.0
    assert sortie.occupant_release_time == release + 600.0
    (delayed,) = world.drain_events()
    assert delayed.kind == EventKind.MOA_DELAY_REPORTED
    assert delayed.data == {"moa": moa.identifier, "occupant": sortie.callsign,
                            "previous_release_time": release, "new_release_time": release + 600.0}

    ops.coordination.send(world, K.CO_MISSION_COMPLETED, from_position=wc, moa_id=moa.identifier,
                          callsign=sortie.callsign)
    assert ops.board.status(moa.identifier).occupant is None
    assert sortie.status is SortieStatus.COMPLETE and ops.handoff.owner(aircraft_id) is None
    assert [e.kind for e in world.drain_events()] == [EventKind.MISSION_COMPLETED, EventKind.MOA_RELEASED]

    for kind in ("CO_HANDOFF_ACCEPT", "CO_MISSION_STARTED", "CO_MOA_DELAY", "CO_MISSION_COMPLETED"):
        assert ops.coordination.stats[kind] == sent.get(kind, 0) + 1


def test_flight_terminated_ends_the_flight() -> None:
    engine, ops, sortie = _offered_sortie()
    world = engine.world
    ops.handoff.accept(sortie.aircraft_id, ops.trainee_position)
    world.drain_events()
    ops.coordination.send(world, K.CO_FLIGHT_TERMINATED, from_position="APP-SUWON",
                          callsign=sortie.callsign, text="landed RKSW")
    assert ops.handoff.owner(sortie.aircraft_id) is None
    assert sortie.status is SortieStatus.COMPLETE
    (removed,) = world.drain_events()
    assert removed.kind == EventKind.AIRCRAFT_REMOVED and removed.source == "APP-SUWON"
    assert removed.data == {"callsign": sortie.callsign, "reason": "landed RKSW"}


def test_unhandled_coordination_is_rejected() -> None:
    engine, ops, sortie = _offered_sortie()
    with pytest.raises(ValueError):
        ops.coordination.send(engine.world, K.CO_PILOT_REPORT, callsign=sortie.callsign, value=30.0)


CORE_STATE_CALLS = {"accept", "offer", "assign", "remove", "occupy", "release", "delay", "reserve"}
CORE_OWNERS = {"handoff", "board"}
CORE_FIELDS = {"status", "occupant_release_time", "assigned_moa"}


def test_simulated_positions_change_core_state_only_by_message() -> None:
    source = Path(__file__).resolve().parents[2] / "sim" / "positions.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    offending = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            receiver = node.func.value
            if node.func.attr in ("emit", "offer_handoff"):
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
    assert offending == []
