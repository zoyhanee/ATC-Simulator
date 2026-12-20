"""
The core in a process of its own (phase 0-6c6e, user decision "따로 띄움"): python -m corehost answers the
markers of a simulator whose engine builds no core (SimulationEngine.separate_core), over DDS. A recorded
session's core writes its part of the log, the simulator the truth part (0-6c6f, "코어가 자기 부분을 씀").
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bus import InProcessBus, topics
from bus.inproc import Disposed
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario

ROOT = Path(__file__).resolve().parents[2]


def _sim_log(step) -> list:
    """What the simulator's side of a tick shows: its events (as the core numbered them) and the true positions."""
    logged = [(e.id, e.kind, json.dumps(e.data, default=str, sort_keys=True)) for e in step.truth.events]
    logged.append(sorted((str(k), s.location.latitude, s.location.longitude) for k, s in step.aircraft_states.items()))
    return logged


def _start_core(partition: str, *options: str) -> subprocess.Popen:
    env = dict(os.environ, ATC_BUS="dds", ATC_BUS_PARTITION=partition)
    return subprocess.Popen([sys.executable, "-m", "corehost", "--no-routes", "--max-seconds", "300", *options],
                            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def test_a_core_in_a_process_of_its_own_runs_the_same_session() -> None:
    """
    The simulator waits for python -m corehost, which opens the session from its announcement, builds the AI WAO
    it announces and answers each marker: the simulator's side of every tick is the same as with the core in its
    process, also across a reset; a console reads the core's strips, which the core withdraws as the session ends.
    """
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus

    def run(bus, separate: bool) -> list:
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, split_core=not separate,
                                  separate_core=separate, ai_wao=True)
        assert (engine.core is None and engine.operations is None) == separate
        logged = []
        for tick in range(300):
            if tick == 150:
                engine.reset()      # the session again: the core ends the old one and opens the new on its marker
            logged.extend(_sim_log(engine.tick()))
        engine.close()
        return logged

    bus = DdsBus()
    console = DdsBus(partition=bus.partition)       # a console in a process of its own
    strips = console.reader(topics.FLIGHT_STRIPS)
    core = _start_core(bus.partition)
    try:
        separate = run(bus, True)
        seen = strips.take()
    finally:
        core.terminate()
        output = core.communicate(timeout=60)[0]
    console.close()
    bus.close()
    assert "session WAOScenario/7 opened" in output and "Error" not in output, output
    assert separate == run(InProcessBus(), False) and len(separate) > 300
    assert any(not isinstance(strip, Disposed) for strip in seen)       # the core's strips reached the console
    assert any(isinstance(strip, Disposed) for strip in seen)           # and their withdrawal at the reset


def test_a_simulator_without_its_core_stops_waiting() -> None:
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus

    bus = DdsBus()
    with pytest.raises(TimeoutError, match="python -m corehost"):
        SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, separate_core=True, ai_wao=True,
                         core_wait_s=0.3)
    bus.close()


def test_a_recorded_session_merges_from_the_two_processes_parts(tmp_path) -> None:
    """
    A recorded session with python -m corehost: the core writes the core part under the announced name and header,
    the simulator the truth part (with the console's notes); merged, they are the log the one-process recorder
    writes, record for record.
    """
    pytest.importorskip("cyclonedds")
    from bus.dds import DdsBus
    from recording.merge import merge_parts
    from recording.session_recorder import (
        SessionRecorder,
        TruthPartRecorder,
        session_header,
    )

    header = session_header(scenario="WAO1-SCRIPT", seed=7, position="WAO1", controller="AI",
                            checkpoint_interval_s=60.0)

    def run(bus, separate: bool, path: Path) -> None:
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus, separate_core=separate,
                                  ai_wao=True, recorded=True, checkpoint_interval_s=60.0, record_name=path.stem,
                                  record_header=header)
        engine.recorder = (TruthPartRecorder if separate else SessionRecorder)(str(path), header=header)
        for tick in range(200):
            if tick == 100:
                engine.recorder.note("AI_TOGGLED", engine.time, enabled=True)
            engine.tick()
        engine.recorder.close(engine.result())
        engine.close()

    bus = DdsBus()
    core = _start_core(bus.partition, "--log-dir", str(tmp_path / "core"))
    try:
        run(bus, True, tmp_path / "sim" / "session_t.jsonl")
    finally:
        core.terminate()
        output = core.communicate(timeout=60)[0]
    bus.close()
    core_part = tmp_path / "core" / "session_t.core.ndjson"
    assert f"recording the core part in {core_part}" in output and "Error" not in output, output
    run(InProcessBus(), False, tmp_path / "one.jsonl")

    with open(core_part, encoding="utf-8") as core, \
            open(tmp_path / "sim" / "session_t.truth.ndjson", encoding="utf-8") as truth:
        merged = list(merge_parts(core, truth))
    with open(tmp_path / "one.jsonl", encoding="utf-8") as log:
        expected = [json.loads(line) for line in log]
    assert merged == expected
    kinds = [record["type"] for record in merged]
    assert kinds.count("checkpoint") == 4 and "note" in kinds and kinds[-1] == "footer"


def test_a_core_part_goes_only_under_a_plain_name(tmp_path) -> None:
    """The name a session announces comes from the bus: a path in it is refused, the part stays in its directory."""
    from bus import v1
    from recording.parts import core_part_recorder, record_json

    recorder_for = core_part_recorder(str(tmp_path))
    header = {"radar_interval_s": 4.0, "checkpoint_interval_s": 60.0}

    def info(text: str):
        return v1.SessionInfo(**{**_info_fields(), "record_json": text})

    for name in ("../x", "/tmp/x", ".hidden", "a/b", "a..b", "", "NUL", "com1.x"):
        with pytest.raises(ValueError, match="plain file name"):
            recorder_for(info(json.dumps({"name": name, "header": header})))
    with pytest.raises(ValueError, match="not JSON"):
        recorder_for(info(""))
    with pytest.raises(ValueError, match="plain file name"):
        record_json("../x", header)
    recorder = recorder_for(info(record_json("session_x", header)))
    recorder.close()
    assert recorder.path == str(tmp_path / "session_x.core.ndjson")
    assert os.listdir(tmp_path) == ["session_x.core.ndjson"]


def _info_fields() -> dict:
    from bus import v1

    return {"session_id": "s", "mode": v1.SystemMode.MODE_TRAINING, "trainee_position": "WAO1", "scenario": "s",
            "seed": 1, "start_clock_s": 0.0, "observation_model": "RADAR_NET", "schema_version": "1.5",
            "config_json": "{}", "has_clock": False, "moas": [], "test_areas": [], "setup": "", "live_civil": False,
            "ai_wao": False, "ai_resolve_conflicts": True, "recorded": True, "checkpoint_interval_s": 60.0,
            "tick_rate_hz": 1, "record_json": ""}


def test_a_core_in_a_process_of_its_own_needs_a_session_on_dds_and_its_log() -> None:
    def engine(**kwargs) -> SimulationEngine:
        options = {"world": World(), "scenario": WAOScenario(seed=7), "bus": InProcessBus(), "separate_core": True}
        options.update(kwargs)
        return SimulationEngine(**options)

    with pytest.raises(ValueError, match="DDS"):
        engine()
    with pytest.raises(ValueError, match="session's scenario"):
        engine(scenario=None)
    bus = SimpleBus()
    with pytest.raises(ValueError, match="log's name and header"):
        engine(bus=bus, recorded=True)
    with pytest.raises(ValueError, match="no controllers"):
        engine(bus=bus, controllers=[object()])
    assert bus.readers == 0         # refused before it made any reader on the bus


class SimpleBus(InProcessBus):
    """An in-process bus that says it is DDS (a partition), counting the readers made on it."""

    partition = "t"

    def __init__(self) -> None:
        super().__init__()
        self.readers = 0

    def reader(self, topic: str):
        self.readers += 1
        return super().reader(topic)


def test_a_host_whose_core_runs_apart_does_not_replay_yet(tmp_path) -> None:
    from sim.host import SimulatorHost

    with pytest.raises(ValueError, match="does not replay"):
        SimulatorHost(InProcessBus(), separate_core=True, replay_session=str(tmp_path / "x.jsonl"))
