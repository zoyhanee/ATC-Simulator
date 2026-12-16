"""The session log in two parts: core and truth (phase 0-6a), joined back by recording.merge."""

import argparse
import json

import pytest

from recording.merge import MergeError, first_difference, main, merge_parts
from recording.parts import part_paths
from recording.test.test_session_recorder import record_live_session

SIM_KINDS = {
    "LOSS_OF_SEPARATION", "SEPARATION_RESTORED", "LIVE_TRAFFIC_SNAPSHOT", "TURN_STARTED", "HEADING_CHANGED",
    "CLIMB_STARTED", "DESCENT_STARTED", "ALTITUDE_CHANGED", "SPEED_CHANGED", "HOLDING_STARTED",
    "COMMAND_COMPLETED", "AIRCRAFT_SPAWNED", "AIRCRAFT_REMOVED",
}

# relationships only the simulated world shows (runtime.relationships.TruthRelationships)
TRUTH_PREDICATES = {"locatedIn", "holdsAt", "navigatesTo", "follows", "contains", "conflictsWith"}


def _text(path) -> list[str]:
    with open(path, encoding="utf-8") as f:
        return f.read().splitlines()


def _lines(path):
    return [json.loads(line) for line in _text(path)]


def _records(path, record_type):
    out = []
    for line in _lines(path)[1:]:
        out.extend(r for r in line["records"] if r["type"] == record_type)
    return out


@pytest.fixture(scope="module")
def headless_log(tmp_path_factory):
    """A rule-based WAO1 session with encounters: decisions, commands, STCA, hand-offs, a note."""
    from tools.run_headless import run

    out = str(tmp_path_factory.mktemp("parts") / "s.jsonl")
    args = argparse.Namespace(position="WAO1", difficulty="HARD", start="09:00", duration=8.0, script=False,
                              plan=None, civil=None, civil_start=0.0,
                              no_separation=False, encounters=True, scoring=True, parts=True)
    run(args, 1, out, verbose=False)
    return out


def test_merged_parts_are_the_session_log(headless_log) -> None:
    core, truth = part_paths(headless_log)
    assert first_difference(core, truth, headless_log) is None
    kinds = {r["type"] for r in _lines(headless_log)}
    assert {"header", "event", "radar", "catalog", "checkpoint", "footer"} <= kinds


def test_core_part_holds_no_ground_truth(headless_log) -> None:
    core, _truth = part_paths(headless_log)
    first = _lines(core)[0]
    assert first["part"] == "core" and first["header"]["type"] == "header"
    for sweep in _records(core, "radar"):
        assert "score" not in sweep
        for track in sweep["tracks"]:
            # what the controller saw and the core's flight data, no true state
            assert set(track) <= {"id", "seen", "owner", "offered_to", "assigned_moa", "identity", "planned_moa"}
    for checkpoint in _records(core, "checkpoint"):
        assert "aircraft" not in checkpoint and checkpoint["operations"] is not None
        # no relationship only the simulated world shows (T18)
        assert not {r["p"] for r in checkpoint["relationships"]} & TRUTH_PREDICATES
    kinds = {e["kind"] for e in _records(core, "event")}
    assert {"DECISION_MADE", "COMMAND_EXECUTED", "HANDOFF_OFFERED"} <= kinds
    assert not kinds & (SIM_KINDS - {"COMMAND_COMPLETED", "AIRCRAFT_SPAWNED", "AIRCRAFT_REMOVED"})


def test_truth_part_holds_the_simulation(headless_log) -> None:
    _core, truth = part_paths(headless_log)
    first = _lines(truth)[0]
    assert first["part"] == "truth" and set(first["header"]) == {"schema_version", "scenario", "seed", "created_utc"}
    sweeps = _records(truth, "radar")
    assert sweeps and all("score" in s and "moas" not in s and "alerts" not in s for s in sweeps)
    assert all("seen" not in t and "owner" not in t for s in sweeps for t in s["tracks"])
    checkpoints = _records(truth, "checkpoint")
    assert all(set(c) == {"type", "tick", "time", "aircraft", "relationships"} for c in checkpoints)
    predicates = {r["p"] for c in checkpoints for r in c["relationships"]}
    assert "locatedIn" in predicates and predicates <= TRUTH_PREDICATES
    # Route contains Waypoint; Sector contains Airport is the core's
    assert all(r["s"].startswith("Route:") for c in checkpoints for r in c["relationships"] if r["p"] == "contains")
    kinds = {e["kind"] for e in _records(truth, "event")}
    assert kinds and kinds <= SIM_KINDS
    assert "CLIMB_STARTED" in kinds
    assert _lines(truth)[-1]["phase"] == "footer"


def test_parts_are_off_by_default(tmp_path) -> None:
    path = tmp_path / "live.jsonl"
    record_live_session(path, ticks=30)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["live.jsonl"]


def test_live_traffic_is_truth(tmp_path) -> None:
    path = tmp_path / "live.jsonl"
    record_live_session(path, ticks=30, parts=True)
    core, truth = part_paths(str(path))
    assert first_difference(core, truth, str(path)) is None
    assert {"LIVE_TRAFFIC_SNAPSHOT", "AIRCRAFT_SPAWNED"} <= {e["kind"] for e in _records(truth, "event")}
    assert not {e["kind"] for e in _records(core, "event")} & {"LIVE_TRAFFIC_SNAPSHOT", "AIRCRAFT_SPAWNED"}
    adsb = [t for s in _records(truth, "radar") for t in s["tracks"] if t.get("src") == "ADSB"]
    assert adsb and all("hex" in t and "rpt_age_s" in t for t in adsb)


def _session_with_note(path, parts):
    from recording.session_recorder import SessionRecorder
    from runtime.simulation_engine import SimulationEngine
    from runtime.world import World
    from scenario.wao_scenario import WAOScenario

    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    recorder = SessionRecorder(str(path), scenario="WAO1", seed=7, position="WAO1", controller="HUMAN", parts=parts)
    recorder.note("SESSION_START", 0.0, by="test")
    engine.recorder = recorder
    for tick in range(12):
        engine.tick()
        if tick in (3, 9):
            recorder.note("AI_TOGGLED", engine.time, enabled=tick == 3)
    recorder.close(engine.result())
    return _lines(path)


def test_notes_keep_their_place(tmp_path) -> None:
    path = tmp_path / "n.jsonl"
    records = _session_with_note(path, parts=True)
    notes = [i for i, r in enumerate(records) if r["type"] == "note"]
    assert len(notes) == 3 and notes[0] == 1               # before the first tick: right after the header
    # the note made after tick 4 follows the records up to that tick and precedes tick 5's
    before = [r["tick"] for r in records[:notes[1]] if "tick" in r]
    after = [r["tick"] for r in records[notes[1] + 1:] if "tick" in r]
    assert max(before) <= 4 < min(after)
    core, truth = part_paths(str(path))
    assert first_difference(core, truth, str(path)) is None


def test_cli_writes_the_merged_log(tmp_path, capsys) -> None:
    path = tmp_path / "c.jsonl"
    records = _session_with_note(path, parts=True)
    core, truth = part_paths(str(path))
    out = tmp_path / "merged.jsonl"
    assert main([core, truth, "-o", str(out)]) == 0
    assert _lines(out) == records
    assert main([core, truth, "--check", str(path)]) == 0
    assert "identical" in capsys.readouterr().out


def test_merge_refuses_parts_of_different_sessions(tmp_path) -> None:
    a = tmp_path / "a.jsonl"
    b = tmp_path / "b.jsonl"
    _session_with_note(a, parts=True)
    _session_with_note(b, parts=True)
    core_a, _ = part_paths(str(a))
    _, truth_b = part_paths(str(b))
    core_lines = _text(core_a)
    with pytest.raises(MergeError, match="different sessions"):
        list(merge_parts(core_lines, _text(truth_b)))
    with pytest.raises(MergeError, match="not a truth part"):
        list(merge_parts(core_lines, core_lines))


def test_merge_refuses_a_radar_record_in_one_part(tmp_path) -> None:
    path = tmp_path / "r.jsonl"
    _session_with_note(path, parts=True)
    core, truth = part_paths(str(path))
    lines = _text(truth)
    cut = []
    for line in lines:
        value = json.loads(line)
        if value.get("phase") == "step":
            value["records"] = [r for r in value["records"] if r["type"] != "radar"]
            if not value["records"]:
                continue
        cut.append(json.dumps(value))
    with pytest.raises(MergeError, match="only in the core part"):
        list(merge_parts(_text(core), cut))


def test_a_killed_session_merges_up_to_a_checkpoint(tmp_path) -> None:
    from recording.merge import merge_files

    path = tmp_path / "k.jsonl"
    records = _session_with_note(path, parts=True)
    core, truth = part_paths(str(path))
    # killed: the truth part stops mid-line after its first checkpoint, the core part goes on
    lines = _text(truth)
    first_checkpoint = next(i for i, line in enumerate(lines) if '"phase": "checkpoint"' in line)
    cut = tmp_path / "cut.truth.ndjson"
    cut.write_text("\n".join(lines[:first_checkpoint + 1]) + "\n" + lines[first_checkpoint + 1][:40])
    out = tmp_path / "merged.jsonl"
    with pytest.raises(MergeError):
        merge_files(core, str(cut), str(out))
    assert not out.exists()                               # nothing half-written
    count = merge_files(core, str(cut), str(out), partial=True)
    merged = _lines(out)
    assert count == len(merged) and merged[-1]["type"] in ("checkpoint", "note")
    # the merged part is the start of the log
    assert merged == records[:len(merged)]


def test_unknown_event_origin_counts_as_core() -> None:
    from types import SimpleNamespace

    from recording.parts import CORE, TRUTH, event_origin

    assert event_origin(SimpleNamespace(origin="sim")) == TRUTH
    assert event_origin(SimpleNamespace(origin="instructor")) == CORE
    assert event_origin(object()) == CORE


def test_alert_pair_names_an_aircraft_no_longer_simulated() -> None:
    from recording.merge import merge_radar

    core = {"tick": 5, "time": 5.0, "tracks": [], "moas": [],
            "alerts": [{"ids": ["a", "b"], "time_to_los_s": 30, "cpa_nm": 1.2}]}
    truth = {"tick": 5, "time": 5.0, "score": None, "callsigns": {"b": "KAL1"},
             "tracks": [{"id": "a", "lat": 1, "lon": 2, "alt_ft": 3, "hdg": 4, "gs_kt": 5, "vs_fpm": 0,
                         "cfl_ft": None, "sel_hdg": None, "fuel_min": None}]}
    radar = merge_radar(core, truth)
    # "a" has no simulated data (no callsign known); "b" left the simulation
    assert radar["alerts"][0]["pair"] == [None, "KAL1"]
    assert radar["tracks"][0]["callsign"] == "a" and radar["tracks"][0]["src"] == "SIM"


def test_each_part_records_its_checkpoint_from_its_sides_engine(tmp_path) -> None:
    """Phase 0-6c5e: the checkpoint's graphs are brought up to the tick in it; the core hands its state once."""
    from pathlib import Path

    from bus import topics, v1
    from recording.session_recorder import SessionRecorder
    from runtime.simulation_engine import SimulationEngine
    from runtime.world import World
    from scenario.wao_scenario import WAOScenario

    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    engine.recorder = SessionRecorder(str(tmp_path / "c.jsonl"), scenario="WAO1", seed=7, position="WAO1",
                                      controller="HUMAN", checkpoint_interval_s=5.0, parts=True)
    states = engine.bus.reader(topics.CORE_STATE)
    for _ in range(12):
        engine.tick()
        # at a checkpoint tick too: once after the commands, once at the end of the tick
        assert [m.point for m in states.take()] == [v1.CoreStatePoint.CSP_COMMANDS, v1.CoreStatePoint.CSP_TICK_END]
    engine.recorder.close(engine.result())
    core, truth = part_paths(str(tmp_path / "c.jsonl"))
    assert len(_records(core, "checkpoint")) == len(_records(truth, "checkpoint")) == 3     # at 1, 6 and 11 s
    for record in _records(truth, "checkpoint"):
        assert record["relationships"] and {r["p"] for r in record["relationships"]} <= TRUTH_PREDICATES
    parts = (Path(__file__).parents[1] / "parts.py").read_text(encoding="utf-8")
    assert "send_state" not in parts and "core_world" not in parts and "engine.core" not in parts


def test_each_part_records_its_sides_step_result(tmp_path) -> None:
    """Phase 0-6c5f: the core part reads the core's part of a tick's result, the truth part the simulator's."""
    from recording.session_recorder import SessionRecorder
    from recording.test.test_session_recorder import LiveScheduledFeed
    from runtime.simulation_engine import SimulationEngine
    from runtime.simulation_step_result import (
        CoreStepResult,
        TruthStepResult,
        is_simulator_event,
    )
    from runtime.world import World
    from scenario.wao_scenario import WAOScenario
    from sim.live_traffic import LiveTrafficManager
    from traffic.test.test_live_traffic import SAMPLE, FakeProvider

    # real traffic: the simulator's events (LIVE_TRAFFIC_SNAPSHOT) and the core's (the flights it files)
    manager = LiveTrafficManager(LiveScheduledFeed(FakeProvider([SAMPLE]), interval_s=10.0), clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager))
    recorder = SessionRecorder(str(tmp_path / "s.jsonl"), scenario="WAO1", seed=7, position="WAO1",
                               controller="HUMAN", parts=True)
    engine.recorder = recorder
    seen = {"core": [], "truth": []}

    def spy(name):
        part = getattr(recorder, name)

        class Spy(type(part)):
            def __call__(self, step):
                seen[name].append(step)
                return super().__call__(step)

        part.__class__ = Spy

    spy("core")
    spy("truth")
    results = [engine.tick() for _ in range(30)]
    recorder.close(engine.result())

    assert all(type(step) is CoreStepResult for step in seen["core"])
    assert all(type(step) is TruthStepResult for step in seen["truth"])
    assert not hasattr(seen["truth"][0], "observation") and not hasattr(seen["core"][0], "aircraft_states")
    assert not any(is_simulator_event(e) for step in seen["core"] for e in step.events)
    assert all(is_simulator_event(e) for step in seen["truth"] for e in step.events)
    assert any(step.events for step in seen["truth"]) and any(step.events for step in seen["core"])
    for result, core, truth in zip(results, seen["core"], seen["truth"], strict=True):
        assert result.core is core and result.truth is truth
        assert core.time == truth.time == result.observation.time
        assert sorted(e.id for e in result.events) == sorted(e.id for e in [*core.events, *truth.events])
