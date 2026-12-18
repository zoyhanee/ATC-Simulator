"""
Engine split (phase 0-2 slice E): the coordinator calls the simulator's
and the core's steps; events and tick markers go on the bus.
"""

import ast
import json
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from bus import topics, v1
from bus.inproc import Disposed, InProcessBus
from controller.rule_based_wao import RuleBasedWAO
from runtime.clock import SimulationClock
from runtime.sim_event import SimEvent
from runtime.simulation_engine import SimulationEngine
from runtime.simulator_link import SimulatorLink
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from sim.outbox import SimOutbox

ROOT = Path(__file__).resolve().parents[2]


def imported(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


def _record(obj, name: str, into: list) -> None:
    """Keep what `obj.<name>()` returns in `into` as well."""
    original = getattr(obj, name)

    def call() -> list:
        got = original()
        into.extend(got)
        return got

    setattr(obj, name, call)


def test_each_side_imports_nothing_of_the_other() -> None:
    # the core's engine, its half of a tick (0-6c5r), the core driven by the markers (0-6c5t) and its process (0-6c5u)
    for name in ("core_engine.py", "core_tick.py", "core_side.py", "core_process.py"):
        core = imported(ROOT / "runtime" / name)
        assert not {m for m in core if m.split(".")[0] in {"sim", "scenario", "physics", "navigation", "scoring"}}
    # the simulator's engine and its reading of the core's markers (0-6c5v)
    for path in (ROOT / "sim" / "engine.py", ROOT / "runtime" / "sim_side.py"):
        simulator = imported(path)
        assert not {m for m in simulator if m.split(".")[0] in {"commands", "core"} or m.startswith("runtime.core")}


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
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops, simulated = engine.operations, engine.simulator.operations
    script = simulated.script
    assert script is simulated.positions.script is simulated.traffic.script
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
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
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

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    script = engine.simulator.operations.script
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
    reads = engine.simulator.core_view.reads
    assert reads["flight_refs"] > 0 and reads["stca_alerts"] > 0
    source = (ROOT / "runtime" / "relationships.py").read_text(encoding="utf-8")
    truth = source[source.index("class TruthRelationships"):]
    assert "catalog.flight_refs()" not in truth and "last_predictions" not in truth


def test_the_simulator_reads_a_copy_and_keeps_its_own_changes() -> None:
    """Phase 0-6c2: the core's state reaches the simulator as a copy (a message, 0-6c3c2); its own changes it notes."""

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    core = engine.simulator.core_view

    def sync() -> None:                             # a hand-off: the core sends its state, the simulator takes it
        engine.core.send_state(v1.CoreStatePoint.CSP_COMMANDS)
        engine.simulator.take_core_state()

    sync()
    free = next(m for m in core.moa_ids() if core.moa_status(m).occupant is None and core.moa_status(m).active)
    callsign = next(iter(ops.sorties))

    ops.board.occupy(free, "OTHER", 100.0)          # the core changes after the copy: not seen until the next one
    assert core.moa_status(free).occupant is None
    sync()
    assert core.moa_status(free).occupant == "OTHER"
    ops.board.release(free)
    sync()

    core.note_moa_filled(free, callsign, 500.0)     # the simulator's own change: seen at once, until the next copy
    assert core.moa_status(free).occupant == callsign
    assert core.moa_status(free).expected_release_time == 500.0
    assert core.release_time(callsign) == 500.0
    assert not core.can_enter(free, "SOMEONE ELSE") and core.can_enter(free, callsign)
    sync()
    assert core.moa_status(free).occupant is None


def test_the_core_sends_its_state_as_a_message_and_only_when_it_changed() -> None:
    """Phase 0-6c3c2: the simulator builds its copy from the core's CoreSnapshot alone; an unchanged state is short."""

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    reader = engine.bus.reader(topics.CORE_STATE)
    core = engine.simulator.core_view
    free = next(m for m in core.moa_ids() if core.moa_status(m).occupant is None and core.moa_status(m).active)

    engine.core.send_state(v1.CoreStatePoint.CSP_OPERATIONS)    # the state after the session start
    engine.core.send_state(v1.CoreStatePoint.CSP_COMMANDS)      # nothing changed since
    ops.board.occupy(free, "OTHER", 100.0)
    engine.core.send_state(v1.CoreStatePoint.CSP_TICK_END)
    _start, same, changed = reader.take()
    assert same.unchanged and not same.sorties and not same.moas
    assert not changed.unchanged and changed.point == v1.CoreStatePoint.CSP_TICK_END
    assert {m.moa_id: m.occupant for m in changed.moas}[free] == "OTHER"
    assert [s.callsign for s in changed.sorties] == list(ops.sorties)

    engine.simulator.take_core_state()
    assert core.moa_status(free).occupant == "OTHER"
    engine.core.send_state(v1.CoreStatePoint.CSP_OPERATIONS)    # unchanged: the simulator keeps the copy
    engine.simulator.take_core_state()
    assert core.moa_status(free).occupant == "OTHER"

    source = (ROOT / "sim" / "core_view.py").read_text(encoding="utf-8")
    assert "self._ops" not in source               # nothing is read from the core object (0-6c3c3)


def test_the_core_answers_between_ticks_only_when_the_simulator_sent_something() -> None:
    """Phase 0-6c5d: two hand-offs a tick; the state between ticks goes once, when the simulator's input came."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    reader = engine.bus.reader(topics.CORE_STATE)
    P = v1.CoreStatePoint
    for _ in range(5):
        engine.tick()
    assert [m.point for m in reader.take()] == [P.CSP_COMMANDS, P.CSP_TICK_END] * 5

    engine.take_between_ticks()                      # nothing sent: nothing to answer
    assert reader.take() == []
    runways = engine.operations.runways
    base = next(b for b, state in runways.items() if state.active is not None)
    before = runways[base].active.label
    wind_from = (runways[base].active.heading_true + 180.0) % 360.0     # a tailwind: the other end
    engine.simulator.operations.instructor_wind(engine.world, base, wind_from, 20.0)
    engine.take_between_ticks()
    (answer,) = reader.take()
    assert answer.point == P.CSP_OPERATIONS and not answer.unchanged
    assert runways[base].active.label != before
    assert engine.simulator.core_view.state.runways[base] == runways[base].active.label   # the copy at once
    engine.tick()
    assert [m.point for m in reader.take()] == [P.CSP_COMMANDS, P.CSP_TICK_END]


def test_the_pilot_flies_a_clearance_after_the_core_state_reaches_the_simulator() -> None:
    """Phase 0-6c2: the clearances of a tick are flown with the core's state of hand-off 2, in the tick they are issued."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    order: list[str] = []
    simulator = engine.simulator
    take, fly = simulator.take_core_state, simulator.fly_clearances
    simulator.take_core_state = lambda *a: (order.append("state"), take(*a))[1]
    simulator.fly_clearances = lambda: (order.append("fly"), fly())[1]
    flown = 0
    pilot_apply = simulator.pilot.apply
    simulator.pilot.apply = lambda clearance: (order.append("clearance"), pilot_apply(clearance))[1]
    for _ in range(900):
        order.clear()
        engine.tick()
        if "clearance" in order:
            flown += 1
            assert order.index("clearance") > order.index("fly") > order.index("state")
    assert flown > 0


class _LoggedBus(InProcessBus):
    """An in-process bus that also logs what was published, in one order across topics."""

    def __init__(self) -> None:
        super().__init__()
        self.log: list = []

    def publish(self, topic: str, message) -> None:
        self.log.append((topic, message))
        super().publish(topic, message)


def _exchange(log: list) -> list:
    """The session's and the hand-offs' messages of a log: SessionInfo, coordination, core state, markers."""
    out = []
    for topic, message in log:
        if topic == topics.SESSION:
            out.append("SESSION")
        elif topic == topics.COORDINATION:
            out.append("COORDINATION")
        elif topic == topics.CORE_STATE:
            out.append(message.point.name)
        elif topic == topics.TIME:
            out.append((message.phase.name, message.sender, message.stamp.tick,
                        {entry.topic: entry.count for entry in message.sent}))
    return [entry for i, entry in enumerate(out)
            if entry != "COORDINATION" or i == 0 or out[i - 1] != "COORDINATION"]


def test_the_session_starts_with_round_trips_between_ticks() -> None:
    """
    Phase 0-6c5p (user decision "틱 사이 왕복"): the simulator announces the session and closes
    it with PHASE_BETWEEN_TICKS, the core answers with CSP_START and PHASE_BETWEEN_TAKEN; the
    simulator places the sorties already in a MOA and the core answers that the same way. Each
    marker counts what its side sent since its last one, the first one also the session it
    announces (phase 0-6c5w).
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
    start = _exchange(bus.log)
    placed = sum(1 for topic, _ in bus.log if topic == topics.COORDINATION)
    assert placed > 0
    assert start == [
        "SESSION",
        ("PHASE_BETWEEN_TICKS", "sim", 0, {topics.SESSION: 1}),
        "CSP_START",
        ("PHASE_BETWEEN_TAKEN", "core", 0, {topics.CORE_STATE: 1}),
        "COORDINATION",
        ("PHASE_BETWEEN_TICKS", "sim", 0, {topics.COORDINATION: placed}),
        "CSP_OPERATIONS",
        ("PHASE_BETWEEN_TAKEN", "core", 0, {topics.CORE_STATE: 1}),
    ]

    # a reset starts the session again the same way
    bus.log.clear()
    engine.reset()
    assert _exchange(bus.log) == start


def test_the_instructors_input_between_ticks_is_a_round_trip() -> None:
    """
    Phase 0-6c5p: the instructor's wind (also while paused) is closed by the simulator's
    PHASE_BETWEEN_TICKS and answered by the core's state and PHASE_BETWEEN_TAKEN before the
    next tick; a round trip that took nothing is answered by the marker alone.
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
    for _ in range(3):
        engine.tick()
    bus.log.clear()
    engine.take_between_ticks()
    assert _exchange(bus.log) == [("PHASE_BETWEEN_TICKS", "sim", 3, {}), ("PHASE_BETWEEN_TAKEN", "core", 3, {})]

    bus.log.clear()
    runways = engine.operations.runways
    base = next(b for b, state in runways.items() if state.active is not None)
    engine.simulator.operations.instructor_wind(engine.world, base, 90.0, 15.0)
    engine.take_between_ticks()
    assert _exchange(bus.log) == [
        "COORDINATION",
        ("PHASE_BETWEEN_TICKS", "sim", 3, {topics.COORDINATION: 1}),
        "CSP_OPERATIONS",
        ("PHASE_BETWEEN_TAKEN", "core", 3, {topics.CORE_STATE: 1}),
    ]
    # the next tick has its four markers and nothing between
    bus.log.clear()
    engine.tick()
    phases = [message.phase.name for topic, message in bus.log if topic == topics.TIME]
    assert phases == ["PHASE_INPUT_COMPLETE", "PHASE_COMMANDS_DONE", "PHASE_FLIGHT_DONE", "PHASE_TICK_DONE"]


@pytest.mark.parametrize("split", [False, True])
def test_the_instructors_ai_setting_reaches_the_cores_agents_in_a_round_trip(split: bool) -> None:
    """
    Phase 0-6c5y (user decision "시뮬레이터가 틱 사이에 전달"): the simulator sends the instructor's AI
    on/off and closes it with PHASE_BETWEEN_TICKS, which counts it; the core turns its agents on or off
    when it takes the round trip and answers with the marker alone (its state did not change).
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split,
                              gate_core=split)
    agent = RuleBasedWAO(engine.operations.airspace, "WAO1")
    engine.set_controllers([agent])
    assert agent.enabled
    for _ in range(2):
        engine.tick()
    for enabled in (False, True, False):
        bus.log.clear()
        engine.set_ai(enabled)
        assert agent.enabled is enabled
        assert [m.enabled for topic, m in bus.log if topic == topics.AI_SETTING] == [enabled]
        assert _exchange(bus.log) == [("PHASE_BETWEEN_TICKS", "sim", 2, {topics.AI_SETTING: 1}),
                                      ("PHASE_BETWEEN_TAKEN", "core", 2, {})]
    # agents the core gets after the setting follow it too
    later = RuleBasedWAO(engine.operations.airspace, "WAO1")
    engine.set_controllers([later])
    assert not later.enabled
    engine.close()


@pytest.mark.parametrize("split", [False, True])
def test_the_core_sends_its_agents_notes_when_they_change(split: bool) -> None:
    """
    Phase 0-6c5z (user decision "코어가 따로 보냄"): the agents' last reason per flight, also of a decision that
    gave no command, goes to the simulator as AiNotes, all of them and only in a tick they changed, counted by
    the core's PHASE_COMMANDS_DONE; the simulator keeps the last one it took and drops it on a reset.
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split,
                              gate_core=split)
    agent = RuleBasedWAO(engine.operations.airspace, "WAO1")
    engine.set_controllers([agent])
    sent = 0
    for _ in range(600):
        bus.log.clear()
        engine.tick()
        notes = [m for topic, m in bus.log if topic == topics.AI_NOTES]
        counted = [{entry.topic: entry.count for entry in m.sent}.get(topics.AI_NOTES, 0)
                   for topic, m in bus.log if topic == topics.TIME and m.phase == v1.TickPhase.PHASE_COMMANDS_DONE]
        assert counted == [len(notes)] and len(notes) <= 1
        sent += len(notes)
        expected = [(str(c)[:16], str(t)[:256]) for c, t in agent.rationale.items()]
        assert [(n.callsign, n.rationale) for n in engine.simulator.ai_notes] == expected
    assert 0 < sent < 600
    engine.reset()
    assert engine.simulator.ai_notes == []
    engine.close()


@pytest.mark.parametrize("split", [False, True])
def test_the_core_builds_the_agent_the_session_announces(split: bool) -> None:
    """
    Phase 0-6c6a (user decision "세션 알림에 실음"): the session announcement says whether its core runs an AI
    WAO and how; the core builds it on its own operations when it opens the session, a new one on each start,
    and such an engine takes no handed-in agents. A session without one has no agent.
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split,
                              gate_core=split, ai_wao=True, ai_resolve_conflicts=False)
    announced = [m for topic, m in bus.log if topic == topics.SESSION]
    assert [(m.ai_wao, m.ai_resolve_conflicts) for m in announced] == [(True, False)]
    agents = engine.core_tick.controllers
    assert len(agents) == 1 and isinstance(agents[0], RuleBasedWAO)
    first = agents[0]
    assert not first.resolve_conflicts and first.position == engine.operations.trainee_position
    assert first.airspace is engine.operations.airspace
    assert engine.controller_runner is not None
    engine.set_ai(False)
    engine.reset()
    again = engine.core_tick.controllers
    assert len(again) == 1 and again[0] is not first and not again[0].enabled     # the setting stays
    with pytest.raises(ValueError, match="ai_wao"):
        engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    assert engine.core_tick.controllers == again
    engine.close()
    with pytest.raises(ValueError, match="ai_wao"):
        SimulationEngine(world=World(), scenario=WAOScenario(seed=7), ai_wao=True,
                         controllers=[RuleBasedWAO(engine.operations.airspace, "WAO1")])

    plain = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=split, gate_core=split)
    assert plain._session_info.ai_wao is False and plain.core_tick.controllers == []
    plain.close()


@pytest.mark.parametrize("split", [False, True])
def test_the_core_takes_its_checkpoints_from_the_session_announcement(split: bool, tmp_path) -> None:
    """
    Phase 0-6c6b (user decision "세션 알림에 실음"): the session announcement says whether it is recorded and
    its checkpoint interval; a core side records and takes its checkpoints on the same ticks as the recorder
    from it alone. A recorder the announcement does not match is refused; a session not announced as recorded
    takes the recorder's checkpoints from the coordinator (one process, a recorder attached later).
    """

    from recording.session_recorder import SessionRecorder

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split,
                              gate_core=split, recorded=True, checkpoint_interval_s=60.0)
    announced = [m for topic, m in bus.log if topic == topics.SESSION]
    assert [(m.recorded, m.checkpoint_interval_s) for m in announced] == [(True, 60.0)]
    engine.recorder = SessionRecorder(str(tmp_path / "s.jsonl"), scenario="WAO", seed=7, position="WAO1",
                                      controller="HUMAN", checkpoint_interval_s=60.0)
    taken, cores = [], []
    for _ in range(200):
        engine.tick()
        if engine.recorder.core._next_checkpoint == pytest.approx(engine.time + 60.0):   # the recorder took one
            taken.append(engine.time)
        if split and engine.core_side.checkpoint:
            cores.append(engine.time)
            assert engine.core_side.record
    assert len(taken) == 4 and taken[1] - taken[0] == pytest.approx(60.0)
    assert cores == (taken if split else [])
    engine.recorder.close(engine.result())
    engine.close()

    for recorded, attached in ((True, False), (True, True), (False, True)):
        other = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=split, gate_core=split,
                                 recorded=recorded, checkpoint_interval_s=300.0)
        if attached:
            other.recorder = SessionRecorder(str(tmp_path / "o.jsonl"), scenario="WAO", seed=7, position="WAO1",
                                             controller="HUMAN", checkpoint_interval_s=60.0)
        if split and recorded:      # no recorder, or not the announced interval
            with pytest.raises(ValueError, match="announced"):
                other.tick()
        else:
            other.tick()            # one process: the coordinator hands its core the recorder's checkpoints
            assert not split or other.core_side.checkpoint == bool(attached)
        if attached:
            other.recorder.close(other.result())
        other.close()


def test_an_engine_without_a_session_sends_nothing_between_ticks() -> None:
    """No flight plans (one process only): no SessionInfo, no round trip at the start."""
    bus = _LoggedBus()
    SimulationEngine(world=World(), bus=bus)
    assert _exchange(bus.log) == []


def test_a_tick_runs_in_the_order_of_two_processes() -> None:
    """
    Phase 0-6c5q: the simulator's operations steps and radar plots go before its
    PHASE_INPUT_COMPLETE and the core starts its tick only after it; the simulator ends
    its tick only after the core's PHASE_TICK_DONE.
    """

    bus = _LoggedBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    order: list[str] = []

    def spy(target, side: str, name: str) -> None:
        method = getattr(target, name)
        setattr(target, name, lambda *a, **k: (order.append(f"{side}.{name}"), method(*a, **k))[1])

    spy(engine.simulator, "sim", "run_operations")
    spy(engine.simulator, "sim", "publish_plots")
    spy(engine.simulator, "sim", "end_tick")
    spy(engine.core, "core", "begin_operations")
    spy(engine.core, "core", "run_operations")
    spy(engine.core, "core", "receive_inputs")
    publish = bus.publish
    bus.publish = lambda topic, message: (order.append(message.phase.name) if topic == topics.TIME else None,
                                          publish(topic, message))[1]
    for _ in range(3):
        order.clear()
        engine.tick()
        assert order == ["sim.run_operations", "sim.publish_plots", "PHASE_INPUT_COMPLETE",
                         "core.begin_operations", "core.run_operations", "core.receive_inputs",
                         "PHASE_COMMANDS_DONE", "PHASE_FLIGHT_DONE", "PHASE_TICK_DONE", "sim.end_tick"]


def test_events_and_tick_markers_on_the_bus() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    events = engine.bus.reader(topics.EVENTS)
    marks = engine.bus.reader(topics.TIME)
    logged = []
    for _ in range(600):
        step = engine.tick()
        logged.extend(e for e in step.events if getattr(e, "id", ""))
        tick_marks = [(m.stamp.tick, m.phase, m.sender) for m in marks.take()]
        # two round trips per tick: the mid-tick markers since phase 0-6c5l
        assert tick_marks == [(engine.clock.tick, v1.TickPhase.PHASE_INPUT_COMPLETE, "sim"),
                              (engine.clock.tick, v1.TickPhase.PHASE_COMMANDS_DONE, "core"),
                              (engine.clock.tick, v1.TickPhase.PHASE_FLIGHT_DONE, "sim"),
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


def test_a_gated_core_runs_the_same_session() -> None:
    """
    Phase 0-6c5s: a core that reads the simulator's messages only as the simulator's markers count them
    (bus.gate, as a core in a process of its own) runs the same session: the markers count every message
    the core reads, none of them comes late.
    """

    def run(gated: bool) -> list:
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), gate_core=gated)
        engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
        assert (engine.core_gate is not None) == gated
        logged = []
        for _ in range(600):
            step = engine.tick()
            logged.extend((e.id, e.kind, json.dumps(e.data, default=str, sort_keys=True)) for e in step.events)
            seen = step.observation.aircraft_states
            logged.append(sorted((str(k), s.location.latitude, s.location.longitude) for k, s in seen.items()))
        engine.close()
        return logged

    gated = run(True)
    assert gated == run(False) and len(gated) > 600


def test_a_reset_leaves_no_reader_of_the_old_session_at_the_gate() -> None:
    """The old session's core stops reading on reset (its ADS-B receiver), so the gate does not wait for it."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), gate_core=True)
    readers = {topic: len(found) for topic, found in engine.core_gate._readers.items()}
    assert readers[topics.ADSB] == 1
    for _ in range(2):
        engine.tick()
        engine.reset()
        assert {topic: len(found) for topic, found in engine.core_gate._readers.items()} == readers
    engine.close()


def test_a_core_on_a_participant_of_its_own_runs_the_same_session_on_dds() -> None:
    """
    Phase 0-6c5x: a core that joins the DDS bus as a participant of its own in the engine's partition (as a
    core in a process of its own) runs the same session: everything each side reads of the other crosses
    DDS, each side sends only on its own participant, and the core withdraws its session state there.
    """
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus

    def run(own: bool) -> list:
        bus = DdsBus()
        console = DdsBus(partition=bus.partition)       # a console in a process of its own
        strips = console.reader(topics.FLIGHT_STRIPS)
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=True,
                                  core_participant=own)
        engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
        core_bus = engine.core_shared_bus
        assert (core_bus is not bus) == own and core_bus.partition == bus.partition
        logged = []
        for tick in range(300):
            if tick == 150:
                engine.reset()      # the core withdraws the old session's state on its own participant
                engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
            step = engine.tick()
            logged.extend((e.id, e.kind, json.dumps(e.data, default=str, sort_keys=True)) for e in step.events)
            seen = step.observation.aircraft_states
            logged.append(sorted((str(k), s.location.latitude, s.location.longitude) for k, s in seen.items()))
        if own:
            # each side's messages on its own participant only: the core's state, events and strips
            # (and their withdrawal), the simulator's plots, session and markers
            for topic in (topics.CORE_STATE, topics.EVENTS, topics.FLIGHT_STRIPS):
                assert core_bus.published[topic] > 0 and bus.published[topic] == 0, topic
            assert core_bus.disposed[topics.FLIGHT_STRIPS] > 0 and bus.disposed[topics.FLIGHT_STRIPS] == 0
            for topic in (topics.PLOTS, topics.SESSION):
                assert bus.published[topic] > 0 and core_bus.published[topic] == 0, topic
            assert bus.published[topics.TIME] == core_bus.published[topics.TIME] > 0     # one answer per marker
        engine.close()
        if own:
            assert core_bus.participant is None         # the engine closes the core's participant
            assert any(isinstance(strip, Disposed) for strip in strips.take())      # its withdrawal reached the console
        console.close()
        return logged

    own = run(True)
    assert own == run(False) and len(own) > 300


def test_a_core_participant_needs_the_dds_bus() -> None:
    """
    Phase 0-6c5x: an in-process bus has no participants to join: a core of its own there is refused before the
    engine makes a reader on the bus.
    """
    bus = InProcessBus()
    with pytest.raises(ValueError, match="DDS"):
        SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=True, core_participant=True)
    assert not any(bus.has_readers(topic) for topic in topics.TYPES)


def test_a_core_participant_publishes_what_the_bus_retains_on_dds() -> None:
    """
    Phase 0-6c5x: the core's participant keeps the topics the simulator's bus publishes with no reader
    (`retain`, python -m sim): a console that joins later gets the core's strips and MOA states.
    """
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus

    bus = DdsBus()
    bus.retain = topics.RETAINED
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=True,
                              core_participant=True)
    assert engine.core_shared_bus.retain == topics.RETAINED
    for _ in range(30):
        engine.tick()
    assert engine.core_shared_bus.published[topics.FLIGHT_STRIPS] > 0
    assert engine.core_shared_bus.published[topics.MOA_BOARD] > 0
    engine.close()


def test_a_core_driven_by_the_markers_runs_the_same_session() -> None:
    """
    Phase 0-6c5t: a core that learns the session from the bus (its SessionInfo, rebuilt from the settings) and
    runs each part of its tick on the simulator's markers (runtime.core_side, as a core in a process of its own
    does) runs the same session as the core the coordinator calls, with a radar picture of its own.
    """

    def run(split: bool) -> list:
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=split, gate_core=split)
        engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
        assert (engine.core_side is not None) == split and (engine.core_gate is not None) == split
        assert (engine.sim_side is not None) == split and (engine.sim_gate is not None) == split    # 0-6c5v
        logged = []
        for tick in range(600):
            if tick == 300:
                engine.reset()      # the session again: the core side opens it again on its marker
                engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
            step = engine.tick()
            logged.extend((e.id, e.kind, json.dumps(e.data, default=str, sort_keys=True)) for e in step.events)
            seen = step.observation.aircraft_states
            logged.append(sorted((str(k), s.location.latitude, s.location.longitude) for k, s in seen.items()))
        if split:
            assert engine.core_side.session == engine._session_info
            assert engine.core.clock is not engine.clock        # its own, set from the markers (0-6c5u)
            assert engine.core.clock.tick == engine.clock.tick == 300
            assert engine.observation_picture is engine.core_side.picture is not engine.observation_model.picture
        engine.close()
        return logged

    split = run(True)
    assert split == run(False) and len(split) > 600


def test_a_core_driven_by_the_markers_takes_the_tick_rate_from_the_session() -> None:
    """
    Phase 0-6c6c (user decision "세션 알림에 실음"): the markers carry a tick and a time, not the tick's length;
    the session announcement carries the tick rate and the core side sets its own clock from it, so a 2 Hz
    session runs as the core the coordinator calls runs it. A session that announces no tick rate is refused.
    """

    def run(split: bool) -> list:
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), clock=SimulationClock(tick_rate=2),
                                  split_core=split, gate_core=split, ai_wao=True)
        assert engine._session_info.tick_rate_hz == 2
        logged = []
        for _ in range(400):
            step = engine.tick()
            logged.extend((e.id, e.kind, json.dumps(e.data, default=str, sort_keys=True)) for e in step.events)
            seen = step.observation.aircraft_states
            logged.append(sorted((str(k), s.location.latitude, s.location.longitude) for k, s in seen.items()))
        if split:
            assert engine.core.clock is not engine.clock and engine.core.clock.tick_rate == 2
            assert engine.core.clock.time == engine.clock.time == 200.0
        engine.close()
        return logged

    split = run(True)
    assert split == run(False) and len(split) > 400

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True, gate_core=True)
    silent = v1.SessionInfo(**{**vars(engine._session_info), "tick_rate_hz": 0})
    with pytest.raises(ValueError, match="no tick rate"):
        engine.core_side._open(silent)
    engine.close()
    with pytest.raises(ValueError, match="tick_rate_hz"):      # not a whole number of Hz
        SimulationEngine(world=World(), scenario=WAOScenario(seed=7), clock=SimulationClock(tick_rate=0.5))


def test_a_core_side_answers_each_marker_once() -> None:
    """
    Phase 0-6c5t: the core side answers each of the simulator's markers it reads on the bus with its own
    (BETWEEN_TICKS -> BETWEEN_TAKEN, INPUT_COMPLETE -> COMMANDS_DONE, FLIGHT_DONE -> TICK_DONE), in order.
    """
    bus = InProcessBus()
    marks = bus.reader(topics.TIME)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=True)
    for _ in range(2):
        engine.tick()
    engine.take_between_ticks()
    phases = [(m.sender, m.phase) for m in marks.take()]
    p = v1.TickPhase
    between = [("sim", p.PHASE_BETWEEN_TICKS), ("core", p.PHASE_BETWEEN_TAKEN)]
    tick = [("sim", p.PHASE_INPUT_COMPLETE), ("core", p.PHASE_COMMANDS_DONE),
            ("sim", p.PHASE_FLIGHT_DONE), ("core", p.PHASE_TICK_DONE)]
    # the session's start (its SessionInfo, then the simulator's operations placed), two ticks, a round trip
    assert phases == between * 2 + tick * 2 + between
    assert engine.core_side.pump() == 0     # nothing left to answer
    engine.close()


def test_a_core_side_gets_the_truth_losses_only_in_a_truth_comparison() -> None:
    """
    Phase 0-6c5t: in one process the coordinator hands a core side the tick's simulated losses before the
    simulator's FLIGHT_DONE; the core reads them only in an STCA TRUTH comparison (bridge T16), as before.
    """
    for source, given in (("OBSERVED", 0), ("TRUTH", 1)):
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True)
        engine.core.stca_source = source
        truth = [SimpleNamespace(first_aircraft_id=None, second_aircraft_id=None)]
        engine.simulator.evaluate_separation = lambda tick, now, truth=truth: truth     # a loss in the ground truth
        losses = []
        predict = engine.core.predict_conflicts
        engine.core.predict_conflicts = lambda observation, g, predict=predict, losses=losses: (
            losses.append(len(g)), predict(observation, g))[1]
        for _ in range(3):
            engine.tick()
        assert losses == [given] * 3
        engine.close()


def test_a_marker_the_core_side_does_not_get_stops_the_tick() -> None:
    """Phase 0-6c5t: the coordinator never joins another tick's core result (a marker that does not come)."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True)
    engine.tick()
    pump = engine.core_side.pump
    engine.core_side.pump = lambda expected=0: pump(expected=expected + 1, timeout_s=0.05)
    with pytest.raises(TimeoutError):
        engine.tick()
    engine.close()


def test_the_simulator_reads_what_the_core_sends_once_the_cores_marker_counted_it() -> None:
    """
    Phase 0-6c5v: with a core side the simulator reads the core's clearances, state and events through a gate
    of its own; a message of the core reaches it only with the core's next marker, which counts it.
    """
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True)
    engine.tick()
    assert set(engine.sim_gate._readers) == topics.FROM_CORE
    engine.core.send_state(v1.CoreStatePoint.CSP_OPERATIONS)       # on the core's own (counting) bus
    states = engine.simulator._core_state
    assert states.take() == []
    engine._sim_sent_between()      # the core's answer, PHASE_BETWEEN_TAKEN, counts it
    assert engine.sim_side.last.phase == v1.TickPhase.PHASE_BETWEEN_TAKEN
    assert [state.point for state in states.take()] == [v1.CoreStatePoint.CSP_OPERATIONS]
    engine.close()


def test_the_simulator_gets_the_cores_answer_also_to_a_message_it_refused() -> None:
    """
    Phase 0-6c5v: a core side that refuses a message between ticks sends its state and its marker, then raises;
    the simulator still takes that state, and the markers of both sides stay paired for the next tick.
    """
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True)
    engine.tick()
    core = engine.core

    def refuse() -> None:
        core.send_state(v1.CoreStatePoint.CSP_OPERATIONS)
        raise ValueError("refused")

    core.take_between_ticks = refuse
    taken: list = []
    _record(engine.simulator._core_state, "take", taken)
    with pytest.raises(ValueError, match="refused"):
        engine.take_between_ticks()
    assert [state.point for state in taken] == [v1.CoreStatePoint.CSP_OPERATIONS]
    del core.take_between_ticks         # (the tick's start takes what came between ticks too)
    engine.tick()
    last = engine.sim_side.last
    assert (last.phase, last.stamp.tick) == (v1.TickPhase.PHASE_TICK_DONE, engine.clock.tick)
    assert engine.sim_side._pending == [] and engine.sim_side._time.take() == []
    engine.close()


def test_the_simulator_waits_for_the_cores_answer_to_its_last_marker() -> None:
    """
    Phase 0-6c5v: the simulator admits the core's markers in order up to the answer to its last marker; an
    earlier answer that came late is admitted first and does not stand for it.
    """
    from bus.gate import GatedBus
    from runtime.event_stream import EventStream
    from runtime.sim_side import SimSide

    bus = InProcessBus()
    side = SimSide(GatedBus(bus, topics.FROM_CORE), bus)
    marks = EventStream(bus)
    p = v1.TickPhase
    marks.time_sync(1, 1.0, p.PHASE_BETWEEN_TAKEN, "core", [])      # the answer to an earlier marker, late
    with pytest.raises(TimeoutError):
        side.wait(p.PHASE_INPUT_COMPLETE, 2, timeout_s=0.05)
    assert side.last.phase == p.PHASE_BETWEEN_TAKEN
    marks.time_sync(2, 2.0, p.PHASE_COMMANDS_DONE, "core", [])
    side.wait(p.PHASE_INPUT_COMPLETE, 2)
    assert (side.last.phase, side.last.stamp.tick) == (p.PHASE_COMMANDS_DONE, 2)
    side.close()


def test_a_checkpoint_comparison_hands_the_simulator_the_cores_state_with_a_marker() -> None:
    """Phase 0-6c5v: out of the tick's order, the core's state of the end of the tick goes with a round trip."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), split_core=True)
    engine.tick()
    taken: list = []
    _record(engine.simulator._core_state, "take", taken)
    engine.refresh_relationships()
    assert [state.point for state in taken] == [v1.CoreStatePoint.CSP_TICK_END]
    assert engine.sim_side.last.phase == v1.TickPhase.PHASE_BETWEEN_TAKEN
    engine.close()


def test_a_core_side_waits_for_the_session_its_marker_announces() -> None:
    """
    Phase 0-6c5w: the marker that closes a session counts it; a core side that has the marker before the
    SessionInfo (DDS between two processes) waits for it, and one that never gets it stops, its marker sent;
    a marker that announces none opens none.
    """
    from runtime.core_process import CoreProcess
    from runtime.event_stream import EventStream
    from scenario.session_rebuild import session_plan

    announcing = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    info = announcing._session_info
    announcing.close()
    announced = [v1.TopicCount(topic=topics.SESSION, count=1)]
    p = v1.TickPhase
    for comes in (True, False):
        bus = InProcessBus()
        process = CoreProcess(bus, session_plan)
        marks = bus.reader(topics.TIME)
        if comes:
            bus.publish(topics.SESSION, info)
        session = process.side._session
        take, looks = session.take, []

        def late(take=take, looks=looks) -> list:
            looks.append(1)
            return take() if len(looks) > 2 else []     # it comes only at the third look

        session.take = late
        EventStream(bus).time_sync(0, 0.0, p.PHASE_BETWEEN_TICKS, "sim", announced)
        if comes:
            assert process.side.pump(expected=1) == 1
            # (the pump looks once more after its markers, for a withdrawn session, 0-6c6d)
            assert process.side.session == info and len(looks) == 4
        else:
            with pytest.raises(TimeoutError, match="session"):
                process.side.pump(expected=1, timeout_s=0.05)
            assert process.side.session is None
            # a session that comes after is not opened by a marker that does not announce it
            bus.publish(topics.SESSION, info)
            EventStream(bus).time_sync(0, 0.0, p.PHASE_BETWEEN_TICKS, "sim", [])
            assert process.side.pump(expected=1) == 1 and process.side.session is None
        assert [(m.sender, m.phase) for m in marks.take()][-1] == ("core", p.PHASE_BETWEEN_TAKEN)
        process.close()


def test_a_core_process_opens_the_session_on_a_bus_of_its_own() -> None:
    """
    Phase 0-6c5u: a core built from a bus and the rebuild only (its own world and clock, no ground truth) opens
    the session the simulator announces and answers the marker that closes it; it stops reading on close.
    """
    from runtime.core_process import CoreProcess
    from runtime.event_stream import EventStream
    from scenario.session_rebuild import session_plan

    announcing = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    info = announcing._session_info
    announcing.close()
    bus = InProcessBus()
    process = CoreProcess(bus, session_plan)
    states, marks = bus.reader(topics.CORE_STATE), bus.reader(topics.TIME)
    bus.publish(topics.SESSION, info)
    EventStream(bus).time_sync(0, 0.0, v1.TickPhase.PHASE_BETWEEN_TICKS, "sim",
                               [v1.TopicCount(topic=topics.SESSION, count=1)])      # it announces the session
    loops = iter(range(3))
    process.run(stop=lambda: next(loops, None) is None)
    assert process.side.session == info and process.world.operations.trainee_position == info.trainee_position
    assert process.core.truth is None and not process.core.reads_ground_truth
    assert [(m.sender, m.phase) for m in marks.take()] == [("sim", v1.TickPhase.PHASE_BETWEEN_TICKS),
                                                           ("core", v1.TickPhase.PHASE_BETWEEN_TAKEN)]
    assert [state.point for state in states.take()] == [v1.CoreStatePoint.CSP_START]
    process.close()
    assert not bus.has_readers(topics.SESSION) and not bus.has_readers(topics.PLOTS)


def test_a_core_process_ends_its_own_session() -> None:
    """
    Phase 0-6c6d: a core process sends its session's runways as it opens it, and ends the session itself: when
    the simulator withdraws the announcement it withdraws what it sent and lets go of the session, and a marker
    that announces another session ends the old one before it opens the new one.
    """
    from bus.inproc import Disposed
    from runtime.core_process import CoreProcess
    from runtime.event_stream import EventStream
    from scenario.session_rebuild import session_plan

    announcing = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    info = announcing._session_info
    announcing.close()
    bus = InProcessBus()
    process = CoreProcess(bus, session_plan)
    side, runways = process.side, bus.reader(topics.AERODROMES)
    announced = [v1.TopicCount(topic=topics.SESSION, count=1)]

    def announce() -> None:
        bus.publish(topics.SESSION, info)
        EventStream(bus).time_sync(0, 0.0, v1.TickPhase.PHASE_BETWEEN_TICKS, "sim", announced)
        assert side.pump(expected=1) == 1

    announce()
    first = process.world.operations
    sent = runways.take()
    assert sent and not any(isinstance(message, Disposed) for message in sent)
    bases = {message.base_id for message in sent}
    # the simulator announces the session again (a reset): the old one ends before the new one opens
    announce()
    again = runways.take()
    assert process.world.operations is not first and side.session == info
    assert {m.message.base_id for m in again if isinstance(m, Disposed)} == bases
    assert {m.base_id for m in again if not isinstance(m, Disposed)} == bases and isinstance(again[0], Disposed)
    assert not first.flight_data._last
    # the simulator withdraws the session and announces no other: the core ends it on its next pump
    second = process.world.operations
    bus.dispose(topics.SESSION, info)
    assert side.pump() == 0
    assert side.session is None and side.picture is None and process.world.operations is None
    assert {m.message.base_id for m in runways.take() if isinstance(m, Disposed)} == bases
    assert not second.flight_data._last
    # withdrawn and announced again before the core looks (an engine closed and another started on the bus): the
    # marker ends the old session, which stays open until then
    announce()
    runways.take()
    third = process.world.operations
    bus.dispose(topics.SESSION, info)
    bus.publish(topics.SESSION, info)
    assert side.pump() == 0 and process.world.operations is third
    EventStream(bus).time_sync(0, 0.0, v1.TickPhase.PHASE_BETWEEN_TICKS, "sim", announced)
    assert side.pump(expected=1) == 1 and process.world.operations not in (third, None) and side.session == info
    runways.take()
    # a step that ends the session and raises still answers the marker that announced the next one
    marks = bus.reader(topics.TIME)
    def failing() -> None:
        raise RuntimeError("withdraw")

    side.end_session, ended = failing, side.end_session
    EventStream(bus).time_sync(0, 0.0, v1.TickPhase.PHASE_BETWEEN_TICKS, "sim", announced)
    with pytest.raises(RuntimeError, match="withdraw"):
        side.pump(expected=1)
    assert [(m.sender, m.phase) for m in marks.take()][-1] == ("core", v1.TickPhase.PHASE_BETWEEN_TAKEN)
    side.end_session = ended
    # closed with a session open: the core withdraws what it sent
    process.close()
    assert {m.message.base_id for m in runways.take() if isinstance(m, Disposed)} == bases
    assert not bus.has_readers(topics.SESSION) and not bus.has_readers(topics.PLOTS)


def test_each_tick_marker_counts_what_its_side_published() -> None:
    """
    Phase 0-6c5m: every message the engine publishes during the ticks is
    counted by exactly one side's marker, the side that sent it (the
    sides' bus.counting views).
    """

    bus = InProcessBus()
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    events, marks = bus.reader(topics.EVENTS), bus.reader(topics.TIME)       # the core's events are published
    sides = {"core": engine.core_bus, "sim": engine.sim_bus}
    before = Counter({topic: n for topic, n in bus.published.items() if topic != topics.TIME})
    pending_before = {sender: Counter(side.pending()) for sender, side in sides.items()}
    counted = {"core": Counter(), "sim": Counter()}
    for _ in range(600):
        engine.tick()
        for mark in marks.take():
            counted[mark.sender].update({entry.topic: entry.count for entry in mark.sent})
    events.take()
    for sender, side in sides.items():
        counted[sender].update(side.pending())
        counted[sender].subtract(pending_before[sender])
    published = Counter({topic: n for topic, n in bus.published.items() if topic != topics.TIME})
    published.subtract(before)
    # nothing published past the counts (keyed topics are not counted but the announced ones, 0-6c5w; a publish
    # that raised is counted by the bus and not by the side, which this session does not do)
    published = Counter({topic: n for topic, n in published.items() if topic not in topics.KEYED - topics.ANNOUNCED})
    assert +published == +(counted["core"] + counted["sim"])
    assert {topics.CLEARANCE, topics.CORE_STATE, topics.EVENTS} <= set(+counted["core"])
    assert {topics.PLOTS, topics.SIM_EVENTS, topics.COMMAND_PROGRESS} <= set(+counted["sim"])
    assert not set(+counted["core"]) & set(+counted["sim"])                # one side writes each topic


def _delay(text: str) -> v1.Coordination:
    return v1.Coordination(
        stamp=v1.Stamp(tick=5, time_s=5.0), kind=v1.CoordinationKind.CO_MOA_DELAY, origin=v1.Origin.ORIGIN_SIM,
        from_position="WC-MOA 1", to_position="", callsign="A", moa_id="MOA 1", base_id="", ssr_code=None,
        value=None, value2=None, text=text, cleared=None, order=None,
    )


def test_the_core_numbers_a_step_s_messages_in_the_order_the_simulator_sent_them() -> None:
    """Phase 0-6c3b2: events and coordination of a step, by sequence over both topics; a later step waits."""
    bus, world = InProcessBus(), World()

    def apply(world, message) -> None:
        world.emit(SimEvent(tick=5, kind="APPLIED", sim_time=5.0, data={"text": message.text}))

    world.operations = SimpleNamespace(coordination=SimpleNamespace(apply=apply))
    progress: list = []
    link, outbox = SimulatorLink(world, bus, progress.extend), SimOutbox(bus)
    with outbox.step(v1.SimStep.SS_LAUNCH):
        outbox.emit(SimEvent(tick=5, kind="FIRST", sim_time=5.0, target="A", cause="4.2", data={"n": (1, 2)}))
        with outbox.step(v1.SimStep.SS_REPORT):
            outbox.emit(SimEvent(tick=5, kind="LATER", sim_time=5.0))
        outbox.coordinate(_delay("second"))
    with outbox.step(v1.SimStep.SS_LAUNCH):
        outbox.emit(SimEvent(tick=5, kind="THIRD", sim_time=5.0))
    with outbox.step(v1.SimStep.SS_MOTION):
        outbox.progress("5.c1", "COMPLETED", 5, 5.0)

    link.take(v1.SimStep.SS_LAUNCH)
    first, second, third = world.drain_events()
    assert [(e.id, e.kind) for e in (first, second, third)] == [("5.1", "FIRST"), ("5.2", "APPLIED"), ("5.3", "THIRD")]
    assert (first.target, first.source, first.cause, first.origin) == ("A", None, "4.2", "sim")
    assert first.data == {"n": [1, 2]}                     # as the session log has it (JSON)
    link.take(v1.SimStep.SS_REPORT)
    assert [(e.id, e.kind) for e in world.drain_events()] == [("5.4", "LATER")]
    assert progress == []
    link.take(v1.SimStep.SS_MOTION)
    assert progress == [("5.c1", "COMPLETED", 5)]



def test_a_coordination_message_the_core_refuses_does_not_keep_the_rest_of_the_step_from_it() -> None:
    """Phase 0-6c3b2: the simulator acted on the whole step, so the core applies the rest, then raises."""
    bus, world = InProcessBus(), World()

    def apply(world, message) -> None:
        if message.text == "bad":
            raise ValueError("refused")
        world.emit(SimEvent(tick=5, kind="APPLIED", sim_time=5.0, data={"text": message.text}))

    world.operations = SimpleNamespace(coordination=SimpleNamespace(apply=apply))
    progress: list = []
    link, outbox = SimulatorLink(world, bus, progress.extend), SimOutbox(bus)
    with outbox.step(v1.SimStep.SS_LAUNCH):
        outbox.coordinate(_delay("bad"))
        outbox.emit(SimEvent(tick=5, kind="AFTER", sim_time=5.0))
        outbox.coordinate(_delay("good"))

    with pytest.raises(ValueError, match="refused"):
        link.take(v1.SimStep.SS_LAUNCH)
    assert [(e.id, e.kind) for e in world.drain_events()] == [("5.1", "AFTER"), ("5.2", "APPLIED")]
    link.take(v1.SimStep.SS_LAUNCH)                        # nothing of the step is left to apply again
    assert world.drain_events() == []

def test_the_simulator_sends_its_events_unnumbered_and_the_core_numbers_them() -> None:
    """Phase 0-6c3b2: nothing on the simulator's side numbers an event (World.emit); the core does."""
    simulator_side = [*(ROOT / "sim").glob("*.py"), ROOT / "scenario" / "wao_scenario.py",
                      ROOT / "runtime" / "state_events.py"]
    for path in simulator_side:
        assert "world.emit(" not in path.read_text(encoding="utf-8"), path.name
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    sent = engine.bus.reader(topics.SIM_EVENTS)
    numbered = []
    for _ in range(600):
        numbered.extend(e for e in engine.tick().events if getattr(e, "origin", "") == "sim")
    messages = sent.take()
    assert all(m.event_id == "" and m.order is not None for m in messages)
    assert [m.order.seq for m in messages] == sorted(m.order.seq for m in messages)
    assert {"TURN_STARTED", "ALTITUDE_CHANGED", "COMMAND_COMPLETED"} <= {m.kind for m in messages}
    # numbered in the order sent (COMMAND_SUPERSEDED is the core's since 0-6c3c1)
    in_order = [(m.stamp.tick, m.kind, m.target or None) for m in messages]
    assert [(e.tick, e.kind, e.target) for e in numbered] == in_order



def test_the_core_supersedes_its_commands_and_the_simulator_reports_their_progress() -> None:
    """Phase 0-6c3c1: a clearance names its COMMAND_EXECUTED; the progress comes back as messages."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
    clearances = engine.bus.reader(topics.CLEARANCE)
    progress = engine.bus.reader(topics.COMMAND_PROGRESS)
    events = []
    for _ in range(600):
        events.extend(engine.tick().events)
    executed = {e.id: e for e in events if e.kind == "COMMAND_EXECUTED"}
    sent = clearances.take()
    assert sent and all(executed[c.executed_event].data["command_id"] == c.command_id for c in sent)
    superseded = [e for e in events if e.kind == "COMMAND_SUPERSEDED"]
    assert superseded and all(e.origin == "core" and e.cause in executed for e in superseded)
    records = engine.core.command_log.records
    assert all(records[e.data["command_id"]].status == "CANCELLED" for e in superseded)
    reported = progress.take()
    assert {m.order.step for m in reported} == {v1.SimStep.SS_MOTION}
    assert {m.status for m in reported} >= {v1.CommandStatus.CS_EXECUTING, v1.CommandStatus.CS_COMPLETED}
    for message in reported:
        if message.status == v1.CommandStatus.CS_COMPLETED:
            assert records[message.command_id].status == "COMPLETED"


def test_earlier_engine_attributes_reach_their_side() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.stca_hold_s = 3.0
    engine.scoring_enabled = False
    assert engine.core.stca_hold_s == 3.0 and engine.simulator.scoring_enabled is False
    assert engine.command_queue is engine.core.command_queue
    assert engine.last_conflicts is engine.simulator.last_conflicts
    assert engine.result().final_score is None


def test_both_sides_are_built_from_the_session_plan_and_the_result_reads_the_copy() -> None:
    """Phase 0-6c4a: each side builds from the session plan (the core from its rebuild, 0-6c5o), not from the other."""
    from operations.sortie import SortieStatus

    scenario = WAOScenario(seed=7)
    engine = SimulationEngine(world=World(), scenario=scenario)
    ops, simulated = engine.operations, engine.simulator.operations
    plan = scenario.plan
    assert simulated.plan is plan and scenario.simulated is simulated
    assert list(simulated.script.sorties) == [s.callsign for s in plan.sorties] == list(ops.sorties)
    # the core changes its own copies; the plan stays as built
    callsign = next(iter(ops.sorties))
    assert all(ops.sorties[s.callsign] is not s for s in plan.sorties)
    ops.sorties[callsign].planned_moa = "MOA TEST"
    assert next(s for s in plan.sorties if s.callsign == callsign).planned_moa != "MOA TEST"
    # nothing on the simulator's side reads the core's object
    for path in ("sim/engine.py", "sim/operations.py", "sim/pilot.py", "sim/core_view.py"):
        assert "world.operations" not in (ROOT / path).read_text(encoding="utf-8"), path
    source = (ROOT / "runtime" / "relationships.py").read_text(encoding="utf-8")
    assert "world.operations" not in source[source.index("class TruthRelationships"):]
    for path in ("scenario/wao_scenario.py", "scenario/wao_training_scenario.py"):
        text = (ROOT / path).read_text(encoding="utf-8")
        assert ".sorties.values()" not in text.replace("script.sorties.values()", ""), path

    # the result: the trainee's sorties as the simulator's copy of the core's state shows them
    mine = [s.callsign for s in simulated.script.sorties.values()
            if not s.initial_moa_occupant and simulated.airspace.position_for_base(s.base_id) == "WAO1"]
    assert scenario.result(engine.world).reason == f"0/{len(mine)} sorties handed to weapons control"
    for name in mine:
        ops.sorties[name].status = SortieStatus.COMPLETE
    assert scenario.result(engine.world).reason.startswith("0/")        # not until the core sends its state
    engine.core.send_state(v1.CoreStatePoint.CSP_TICK_END)
    engine.simulator.take_core_state()
    assert scenario.result(engine.world).reason == f"{len(mine)}/{len(mine)} sorties handed to weapons control"
    assert scenario.completed(engine.world)


def test_a_session_plan_names_each_sortie_once() -> None:
    """Phase 0-6c4a: the core keeps the sorties by callsign and the script lists them, so a plan names each once."""
    from operations.sortie import Sortie
    from scenario.session_plan import SessionPlan

    sortie = Sortie(callsign="FALCON01", base_id="SUWON", aircraft_type="F5E", formation_size=2,
                    planned_moa="MOA 88", takeoff_time=60.0, mission_duration_s=2400.0)
    with pytest.raises(ValueError, match="twice"):
        SessionPlan(airspace=None, trainee_position="WAO1", sorties=(sortie, sortie))


def test_the_simulator_sends_the_plots_and_the_core_builds_the_picture() -> None:
    """Phase 0-6c4b: the observation model's two halves are two calls, one on each side."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    model = engine.observation_model
    calls = []
    generate, track = model.generator.generate, model.picture.track
    model.generator.generate = lambda *a, **k: (calls.append("plots"), generate(*a, **k))[1]
    model.picture.track = lambda *a: (calls.append("track"), track(*a))[1]
    plots = engine.bus.reader(topics.PLOTS)
    for _ in range(3):
        engine.tick()
    assert calls == ["plots", "track"] * 3
    assert [batch.stamp.tick for batch in plots.take()] == [1, 2, 3]
    calls.clear()
    model.picture.track({}, engine.time)             # the core's half alone: no plots of its own
    assert calls == ["track"]
    source = (ROOT / "runtime" / "simulation_engine.py").read_text(encoding="utf-8")
    assert ".observation_model.observe(" not in source


def test_each_side_has_its_own_half_of_the_radar_network() -> None:
    """Phase 0-6c5c: the simulator plots with its half, the core tracks with its own, built from the site records."""
    import inspect

    from operations.radar_sites import sensor_statuses
    from runtime.observation_model import RadarPicture, RadarPlotting

    bus = InProcessBus()
    sites = bus.reader(topics.SENSOR_STATUS)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
    model = engine.observation_model
    assert isinstance(engine.observation_plotting, RadarPlotting) and engine.observation_plotting is model.plotting
    assert isinstance(engine.observation_picture, RadarPicture) and engine.observation_picture is model.picture
    # the core's tracker knows the sites from the records, as the simulator announces them
    announced = sites.take()
    assert [(s.sac, s.sic, s.code) for s in announced] == [(s.sac, s.sic, s.code) for s in sensor_statuses(model.sites)]
    alone = RadarPicture(sites=model.sites, bus=InProcessBus())
    assert alone.tracker._sites == model.tracker._sites and alone.tracker._rotation_s == model.tracker._rotation_s
    assert "generator" not in inspect.getsource(RadarPicture)
    assert "tracker" not in inspect.getsource(RadarPlotting)
    for _ in range(3):
        engine.tick()
    assert model.tracker.tracks                     # the core's half took the simulator's plots on the bus


def test_the_instructors_runway_and_wind_go_through_the_simulator_also_in_a_replay() -> None:
    """Phase 0-6c4c: the simulator host and the replay of a log tell the core like the instructor did live."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    simulated, core = engine.simulator.operations, engine.operations
    base = next(iter(core.runways))
    simulated.instructor_wind(engine.world, base, 360.0, 15.0)    # a replayed record: as recorded
    assert core.runways[base].wind.speed_kt != 15.0 or core.runways[base].wind.direction_deg != 360.0
    engine.take_between_ticks()
    assert (core.runways[base].wind.direction_deg, core.runways[base].wind.speed_kt) == (360.0, 15.0)
    replay = (ROOT / "replay" / "replay_session.py").read_text(encoding="utf-8")
    assert ".set_wind(" not in replay and ".set_active_runway(" not in replay
    host = (ROOT / "sim" / "host.py").read_text(encoding="utf-8")
    assert "world.operations" not in host               # the host reads the core's through the engine (0-6c5b)


def test_the_core_looks_the_live_flights_routes_up_itself() -> None:
    """Phase 0-6c4d (the user's choice): the core's ADS-B flights take origin / destination from its own lookup."""
    lookup = SimpleNamespace(get=lambda callsign: None, request=lambda *a: None)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), route_lookup=lookup)
    assert engine.operations.adsb.routes is lookup
    engine.reset()
    assert engine.operations.adsb.routes is lookup                  # bound again for the new session
    assert SimulationEngine(world=World(), scenario=WAOScenario(seed=7)).operations.adsb.routes is None
    for name in ("wao_scenario.py", "wao_training_scenario.py", "drill_scenario.py"):
        assert "live_traffic, \"routes\"" not in (ROOT / "scenario" / name).read_text(encoding="utf-8")


def test_a_sessions_core_gets_no_ground_truth_and_each_graph_its_own_side() -> None:
    """Phase 0-6c5: the core of a session never gets the truth's losses; the graphs get their side's engine."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    assert not engine.core.reads_ground_truth
    losses, sides, truth = [], set(), [SimpleNamespace(first_aircraft_id=None, second_aircraft_id=None)]
    engine.simulator.evaluate_separation = lambda tick, now: truth          # a loss in the ground truth
    predict = engine.core.predict_conflicts
    engine.core.predict_conflicts = lambda observation, given: (losses.append(given), predict(observation, given))[1]
    for graph in (engine.core_world.relationships, engine.world.truth_relationships):
        update = graph.update
        graph.update = lambda side, graph=graph, update=update: (
            sides.add((type(graph).__name__, type(side).__name__)), update(side))[1]
    for _ in range(30):
        engine.tick()
    assert losses == [[]] * 30
    assert sides == {("CoreRelationships", "CoreEngine"), ("TruthRelationships", "SimulatorEngine")}
    assert SimulationEngine(world=World()).core.reads_ground_truth          # no flight plans: one process only
    engine.core.stca_source = "TRUTH"                                       # a comparison run: one process only
    assert engine.core.reads_ground_truth


def test_a_sessions_core_has_a_world_of_its_own() -> None:
    """Phase 0-6c5b: the core builds its operations from the plan in its own world; it sees no aircraft."""
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    core, simulated = engine.core_world, engine.world
    assert core is not simulated and engine.core.world is core and engine.simulator.world is simulated
    assert core.operations is engine.operations and simulated.operations is None
    for _ in range(300):
        engine.tick()
    assert len(simulated) > 0 and len(core) == 0             # the aircraft are the simulator's only
    assert engine.core.truth is simulated and engine.core._simulated(next(iter(simulated)).id) is None
    assert core.catalog.built and not simulated.catalog.built
    assert simulated.pending_events == [] and simulated.relationships.active == {}
    engine.reset()
    assert engine.core_world is core and core.operations is engine.operations is not None
    assert simulated.operations is None
    for name in ("wao_scenario.py", "wao_training_scenario.py"):
        assert "world.operations" not in (ROOT / "scenario" / name).read_text(encoding="utf-8")
    plain = SimulationEngine(world=World())                  # no flight plans: one world (one process only)
    assert plain.core_world is plain.world and plain.core.reads_ground_truth


def test_a_scenario_with_a_plan_must_say_it_builds_one() -> None:
    """Phase 0-6c5b: a session plan in a shared world would put the core's operations beside the aircraft."""

    class Undeclared(WAOScenario):
        builds_session_plan = False

    with pytest.raises(ValueError, match="builds_session_plan"):
        SimulationEngine(world=World(), scenario=Undeclared(seed=7))


def test_the_simulator_scores_the_core_events_it_reads_on_the_bus() -> None:
    """Phase 0-6c5g: the score reads the core's events as the core published them (EVENTS), not its objects."""
    from runtime.event_stream import event_message
    from runtime.sim_event import EventKind

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    published, taken = [], []
    publish = engine.events.publish
    engine.events.publish = lambda events: (published.append([e.id for e in events if e.id]), publish(events))[1]
    take = engine.simulator.take_core_events

    def take_and_note():
        got = take()
        taken.append([e.id for e in got])
        return got

    engine.simulator.take_core_events = take_and_note
    for _ in range(60):
        assert "rejected" not in engine.tick().score_result.breakdown
    assert published == taken and any(taken)            # every event the core published, the tick it did

    # an event on the bus reaches the score, though the core never made it
    rejected = SimEvent(tick=60, kind=EventKind.COMMAND_REJECTED, sim_time=60.0, id="60.99")
    engine.bus.publish(topics.EVENTS, event_message(rejected))
    assert "rejected" in engine.tick().score_result.breakdown
    assert SimulationEngine(world=World()).simulator.take_core_events() == []      # no session: none read


@pytest.mark.parametrize("split", [False, True])
def test_a_new_session_scores_none_of_the_last_ones_events_on_dds(split: bool) -> None:
    """
    Phase 0-6c5g: EVENTS is transient-local on DDS; a session on a bus that outlives it reads none of its events.
    Behind the simulator's gate (0-6c5v) the history it dropped is not released with the core's next marker.
    """
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus

    bus = DdsBus()
    first = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split)
    for _ in range(90):     # (events at other ticks than the next session's)
        first.tick()
    assert bus.published[topics.EVENTS] > 0
    first.close()
    second = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=split)
    assert second.simulator.take_core_events() == []
    taken: list = []
    _record(second.simulator, "take_core_events", taken)
    for _ in range(60):
        second.tick()
        assert {event.tick for event in taken} <= {second.clock.tick}     # this tick's events only
        taken.clear()
    second.close()


def test_the_simulator_learns_its_events_ids_from_the_cores_messages() -> None:
    """Phase 0-6c5h: the core's Event message of a simulator event carries its order; the truth part's are its own."""
    from recording.test.test_session_recorder import LiveScheduledFeed
    from runtime.simulation_step_result import is_simulator_event
    from sim.live_traffic import LiveTrafficManager
    from traffic.test.test_live_traffic import SAMPLE, FakeProvider

    manager = LiveTrafficManager(LiveScheduledFeed(FakeProvider([SAMPLE]), interval_s=10.0), clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7, live_traffic=manager))
    sent = []
    emit = engine.simulator.outbox.emit
    engine.simulator.outbox.emit = lambda event: (sent.append(event), emit(event))[1]
    messages = engine.bus.reader(topics.EVENTS)
    own = []
    for _ in range(60):
        result = engine.tick()
        published = messages.take()
        assert [m.event_id for m in published if m.order is not None] == [e.id for e in result.truth.events]
        assert [e.id for e in result.events if is_simulator_event(e)] == [e.id for e in result.truth.events]
        assert all(m.order is None for m in published if m.event_id not in {e.id for e in result.truth.events})
        own += result.truth.events
    assert own and all(any(e is s for s in sent) for e in own)          # the very events it sent, numbered
    assert engine.simulator.outbox.sent == {}                             # none left waiting for an id
