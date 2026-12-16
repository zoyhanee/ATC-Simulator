"""
The AI WAO next to the simulator (phase 0-5b): one AI at a position, the agent named as who
staffs it, no command twice while the core has not answered, and python -m agent as a process
of its own on DDS.
"""

import os
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

import pytest

from agent.runner import BusAgent
from bus import InProcessBus, default_bus, topics, v1
from console import control
from console.sim_link import SimLink
from scenario.session_setup import SessionSetup
from scenario.sortie_plan import WAOSessionConfig
from sim.host import SimulatorHost

ROOT = Path(__file__).resolve().parents[2]


def _staffed(reader) -> list[str]:
    return [event.source for event in reader.take() if event.kind == "CONTROLLER_STAFFED"]


def test_the_agent_holds_back_while_the_simulators_ai_is_on():
    config = WAOSessionConfig(position="WAO1", seed=1, difficulty="HARD")
    host = SimulatorHost(InProcessBus(), SessionSetup(scenario="WAO1", config=config, ai=True, seed=1), record=False)
    try:
        events = host.bus.reader(topics.EVENTS)
        link, agent = SimLink(host.bus), BusAgent(host.bus)
        staffed = []
        for _ in range(400):
            host.step()
            agent.step()
            staffed += _staffed(events)
        assert agent.simulator_ai and agent.sent == 0 and agent.acting_position == "WAO1"
        assert staffed == ["RuleBasedWAO@WAO1"]                  # the simulator's own
        link.set_ai(False)
        host.poll()
        for _ in range(800):
            host.step()
            agent.step()
            staffed += _staffed(events)
        assert not agent.simulator_ai and agent.sent > 0 and agent.failed == 0
        # a human once the simulator's AI is off, the agent from its first input
        assert staffed == ["RuleBasedWAO@WAO1", "HUMAN@WAO1", "RuleBasedWAO@WAO1"]
    finally:
        host.close()


def _input(input_id: str, callsign: str) -> v1.ControlInput:
    return v1.ControlInput(stamp=v1.Stamp(tick=5, time_s=5.0), input_id=input_id, issuer="WAO1",
                           origin=v1.Origin.ORIGIN_AI, decision=[], commands=[control.accept_handoff(callsign)],
                           agent="RuleBasedWAO", decision_ref=None)


def _tick_done(bus, tick: int) -> None:
    bus.publish(topics.TIME, v1.TimeSync(stamp=v1.Stamp(tick=tick, time_s=float(tick)), mode=v1.ClockMode.CLOCK_LOCKSTEP,
                                         speed=1.0, phase=v1.TickPhase.PHASE_TICK_DONE, sender="core", sent=[]))


def test_a_flight_gets_no_command_while_its_last_is_unanswered():
    bus = InProcessBus()
    agent = BusAgent(bus)
    ready, held = agent._unpending([_input("a", "FALCON A")])
    assert [i.input_id for i in ready] == ["a"] and not held
    agent._sent(ready, 5)
    # the picture has not caught up with the first: the same command again is held, another flight's goes
    ready, held = agent._unpending([_input("b", "FALCON A"), _input("c", "TIGER B")])
    assert [i.input_id for i in ready] == ["c"] and held == {"FALCON A"} and agent.held == 1
    agent._sent(ready, 6)
    bus.publish(topics.CONTROL_RESULT, v1.ControlResult(stamp=v1.Stamp(tick=7, time_s=7.0), input_id="a",
                                                        issuer="WAO1", decision_event_id="", outcomes=[]))
    _tick_done(bus, 6)
    agent._read()
    assert "a" in agent.pending                                  # answered at 7, which has not ended
    _tick_done(bus, 7)
    agent._read()
    assert "a" not in agent.pending and "c" in agent.pending
    assert agent._unpending([_input("d", "FALCON A")])[0]
    agent.close()


def test_a_decision_held_back_is_not_remembered():
    """The rule-based agent marks a conflict resolved when it decides; held back, it decides again."""
    from controller.rule_based_wao import RuleBasedWAO, _Memory

    wao = RuleBasedWAO(None, "WAO1")
    wao._memory["FALCON A"] = _Memory(moa_id="M1")
    saved = wao.remember(["FALCON A", "TIGER B"])
    wao._memory["FALCON A"].resolved_pairs.add("pair")
    wao._memory["TIGER B"] = _Memory(moa_id="M2")
    wao.rationale["TIGER B"] = "transit"
    wao.restore(saved)
    assert wao._memory == {"FALCON A": _Memory(moa_id="M1")} and "TIGER B" not in wao.rationale


@pytest.fixture
def processes(monkeypatch):
    pytest.importorskip("cyclonedds")
    monkeypatch.setenv("ATC_BUS", "dds")
    monkeypatch.setenv("ATC_BUS_PARTITION", f"atc-test-{uuid.uuid4().hex[:8]}")
    env = os.environ.copy()
    started = [
        subprocess.Popen([sys.executable, "-m", "agent", "--quiet", "--max-seconds", "150"], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
        subprocess.Popen([sys.executable, "-m", "sim", "--scenario", "WAO1", "--difficulty", "HARD", "--seed", "1",
                          "--paused", "--no-record", "--max-seconds", "150"], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL),
    ]
    yield
    for process in started:
        process.terminate()
    for process in started:
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def test_the_agent_controls_a_simulator_in_another_process(processes):
    bus = default_bus()
    link = SimLink(bus)
    events, results = bus.reader(topics.EVENTS), bus.reader(topics.CONTROL_RESULT)
    deadline = time.monotonic() + 30.0
    while not link.ready and time.monotonic() < deadline:
        link.update()
        time.sleep(0.05)
    assert link.ready, "no simulator answered"
    link.set_speed(32)
    link.resume()
    kinds, makers, outcomes, staffed, tick = Counter(), Counter(), Counter(), [], 0
    deadline = time.monotonic() + 90.0
    while tick < 700 and time.monotonic() < deadline:
        link.update()
        for event in events.take():
            tick = max(tick, event.stamp.tick)
            kinds[event.kind] += 1
            if event.kind == "DECISION_MADE":
                makers[event.source] += 1
            if event.kind == "CONTROLLER_STAFFED":
                staffed.append(event.source)
        for result in results.take():
            if ":AI." in result.input_id:                        # the agent's
                outcomes.update(v1.CommandStatus(o.status).name for o in result.outcomes)
        time.sleep(0.05)
    assert tick >= 700
    assert staffed == ["HUMAN@WAO1", "RuleBasedWAO@WAO1"]
    assert makers["RuleBasedWAO@WAO1"] > 0 and kinds["HANDOFF_ACCEPTED"] > 0 and kinds["HANDOFF_OFFERED"] > 0
    assert outcomes["CS_ACKNOWLEDGED"] > 0 and outcomes["CS_REJECTED"] <= 1, outcomes
