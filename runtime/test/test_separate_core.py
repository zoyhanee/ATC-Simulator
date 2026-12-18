"""
The core in a process of its own (phase 0-6c6e, user decision "따로 띄움"): python -m corehost answers the
markers of a simulator whose engine builds no core (SimulationEngine.separate_core), over DDS.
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


def _start_core(partition: str) -> subprocess.Popen:
    env = dict(os.environ, ATC_BUS="dds", ATC_BUS_PARTITION=partition)
    return subprocess.Popen([sys.executable, "-m", "corehost", "--no-routes", "--max-seconds", "300"], cwd=ROOT,
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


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


def test_a_core_in_a_process_of_its_own_needs_a_session_on_dds_and_no_recording() -> None:
    def engine(**kwargs) -> SimulationEngine:
        options = {"world": World(), "scenario": WAOScenario(seed=7), "bus": InProcessBus(), "separate_core": True}
        options.update(kwargs)
        return SimulationEngine(**options)

    with pytest.raises(ValueError, match="DDS"):
        engine()
    with pytest.raises(ValueError, match="session's scenario"):
        engine(scenario=None)
    bus = SimpleBus()
    with pytest.raises(ValueError, match="not recorded"):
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


def test_a_host_whose_core_runs_apart_neither_records_nor_replays_yet() -> None:
    from sim.host import SimulatorHost

    with pytest.raises(ValueError, match="neither records nor replays"):
        SimulatorHost(InProcessBus(), separate_core=True)
