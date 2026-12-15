"""
Engine split (phase 0-2 slice E): the coordinator calls the simulator's
and the core's steps; events and tick markers go on the bus.
"""

import ast
import json
import re
from pathlib import Path

from bus import topics, v1
from controller.rule_based_wao import RuleBasedWAO
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario

ROOT = Path(__file__).resolve().parents[2]


def imported(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def test_each_side_imports_nothing_of_the_other() -> None:
    core = imported(ROOT / "runtime" / "core_engine.py")
    assert not {m for m in core if m.split(".")[0] in {"sim", "scenario", "physics", "navigation", "scoring"}}
    simulator = imported(ROOT / "sim" / "engine.py")
    assert not {m for m in simulator if m.split(".")[0] in {"commands", "core"} or m == "runtime.core_engine"}


def test_the_simulator_reads_the_core_state_through_its_view() -> None:
    """Phase 0-6b3b/0-6b3d (T20): hand-off, MOA board, sortie state and callsigns only via sim.core_view.CoreView."""
    direct = re.compile(r"\b(ops|operations)\.(handoff|board|sortie_for|ssr_code_for|next_position|"
                        r"departure_geometry_to|runways|ssr|_sortie_by_aircraft|flight_id_of|callsign_for|"
                        r"knows_callsign|set_active_runway|set_wind)\b")
    state = re.compile(r"\bsortie\.(status|aircraft_id|assigned_moa|occupant_release_time|cdcm_\w+)\b")
    paths = [ROOT / "sim" / name for name in ("positions.py", "traffic.py", "encounters.py", "engine.py", "host.py",
                                              "pilot.py")]
    for path in [*paths, ROOT / "runtime" / "state_events.py"]:
        source = path.read_text(encoding="utf-8")
        found = [m.group(0) for m in direct.finditer(source)] + [m.group(0) for m in state.finditer(source)]
        assert not found, (path.name, found)
    # the core imports runtime.state_events (AXIS): it gets the view passed in, never the sim package
    assert not {m for m in imported(ROOT / "runtime" / "state_events.py") if m.split(".")[0] == "sim"}


def test_the_simulator_flies_its_own_copy_of_the_plan() -> None:
    """Phase 0-6b3c (T12): sorties, civil flights and delays from sim.exercise_script, not the core's plans."""
    plans = re.compile(r"\b(ops|operations)\.(sorties|civil_flights|delays)\b")
    for name in ("positions.py", "traffic.py", "encounters.py", "engine.py"):
        source = (ROOT / "sim" / name).read_text(encoding="utf-8")
        assert not [m.group(0) for m in plans.finditer(source)], name
    ops = SimulationEngine(world=World(), scenario=WAOScenario(seed=7)).world.operations
    script = ops.traffic.script
    assert script is ops.positions.script
    assert list(script.sorties) == list(ops.sorties)
    assert [f.callsign for f in script.civil_flights] == [f.callsign for f in ops.civil_flights]
    assert [(d.moa_id, d.report_time) for d in script.delays] == [(d.moa_id, d.report_time) for d in ops.delays]
    # copies: a change to the core's flight plans does not reach the simulator's
    callsign, sortie = next(iter(ops.sorties.items()))
    sortie.handoff_chain.append("APP-TEST")
    assert "APP-TEST" not in script.sorties[callsign].handoff_chain
    for core_plan, sim_plan in zip(ops.civil_flights, script.civil_flights):
        assert not {id(w) for w in core_plan.route} & {id(w) for w in sim_plan.route}


def test_the_simulator_leaves_out_the_same_pairs_as_the_core() -> None:
    """Phase 0-6b3d (T20): the loss of separation evaluation's own rule matches the core's STCA exclusion."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.world.operations.airspace, "WAO1")])
    seen = 0
    for _ in range(1800):
        engine.tick()
        flying = {a.id for a in engine.world.aircraft()}
        core = {pair for pair in engine.core.excluded_pairs() if pair <= flying}
        assert engine.simulator.weapons_control_pairs() == core
        seen += bool(core)
    assert seen > 0


def test_the_day_plan_and_the_world_relations_come_from_the_simulator_side() -> None:
    """Phase 0-6b4a: the day plan is filed from the simulator's copy, the truth graph reads the core through its view."""
    from sim.core_view import CoreView

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.world.operations
    script = ops.traffic.script
    plans = engine.bus.reader(topics.DAY_PLAN)
    plans.take()                                # the plan latched at the session start
    callsign, sortie = next(iter(ops.sorties.items()))
    planned = sortie.planned_moa
    sortie.planned_moa = "MOA TEST"             # a change to the core's sortie does not reach the filed plan
    engine._publish_session()                   # the session start again (as on reset), without rebuilding it
    sortie.planned_moa = planned
    filed = plans.take()
    assert [p.callsign for p in filed] == list(script.sorties)
    assert {p.callsign: p for p in filed}[callsign].planned_moa == planned == script.sorties[callsign].planned_moa

    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO1")])
    for _ in range(300):
        engine.tick()
    reads = CoreView.of(ops).reads
    assert reads["flight_refs"] > 0 and reads["stca_alerts"] > 0
    source = (ROOT / "runtime" / "relationships.py").read_text(encoding="utf-8")
    truth = source[source.index("class TruthRelationships"):]
    assert "catalog.flight_refs()" not in truth and "last_predictions" not in truth


def test_events_and_tick_markers_on_the_bus() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.world.operations.airspace, "WAO1")])
    events = engine.bus.reader(topics.EVENTS)
    marks = engine.bus.reader(topics.TIME)
    logged = []
    for _ in range(600):
        step = engine.tick()
        logged.extend(e for e in step.events if getattr(e, "id", ""))
        tick_marks = [(m.stamp.tick, m.phase, m.sender) for m in marks.take()]
        assert tick_marks == [(engine.clock.tick, v1.TickPhase.PHASE_INPUT_COMPLETE, "sim"),
                              (engine.clock.tick, v1.TickPhase.PHASE_TICK_DONE, "core")]
    messages = events.take()
    assert len(messages) == len(logged) > 50
    for message, event in zip(messages, logged):
        assert (message.event_id, message.kind, message.stamp.tick) == (event.id, event.kind, event.tick)
        assert message.source == (event.source or "") and message.target == (event.target or "")
        assert json.loads(message.data_json) == json.loads(json.dumps(event.data, default=str))
    kinds = {m.kind for m in messages}
    assert {"HANDOFF_OFFERED", "DECISION_MADE", "COMMAND_EXECUTED"} <= kinds
    categories = {m.kind: m.category for m in messages}
    assert categories["DECISION_MADE"] == v1.EventCategory.EC_DECISION


def test_earlier_engine_attributes_reach_their_side() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.stca_hold_s = 3.0
    engine.scoring_enabled = False
    assert engine.core.stca_hold_s == 3.0 and engine.simulator.scoring_enabled is False
    assert engine.command_queue is engine.core.command_queue
    assert engine.last_conflicts is engine.simulator.last_conflicts
    assert engine.result().final_score is None
