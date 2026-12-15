"""
Phase 0-4d3: the console and the simulator in two processes. A console that does not own the
simulator (`remote`) reads and sends only on the bus: here first on the in-process bus next to
a console that pumps the simulator, then against `python -m sim` on DDS.
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from bus import v1
from scenario.session_setup import SessionSetup
from scenario.sortie_plan import WAOSessionConfig
from ui.app import ConsoleApp

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def owner():
    console = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT", ai_enabled=False)
    yield console
    console.close()


def test_a_console_that_joins_later_sees_the_session(owner) -> None:
    for _ in range(70):                              # the drill's first track at tick 63
        owner.step()
    joined = ConsoleApp(remote=True, bus=owner.host.bus)
    joined._sync()
    assert joined.host is None and joined.sim.ready
    assert joined.scenario_name == "DRILL-CONFLICT" and joined.session_setup.scenario == "DRILL-CONFLICT"
    assert joined.picture.session is not None and joined.picture.plans == owner.picture.plans
    owner.step()
    joined._sync()
    assert joined.picture.tick == owner.picture.tick == 71
    assert joined.picture.tracks and set(joined.picture.tracks) == set(owner.picture.tracks)
    joined.close()                                   # the simulator is not its to stop
    owner.step()
    assert owner.picture.tick == 72


def test_the_track_history_is_the_same_when_ticks_come_in_batches(owner) -> None:
    # a console in another process reads several ticks at once; it still gets every tick's dots
    joined = ConsoleApp(remote=True, bus=owner.host.bus)
    joined._sync()
    for _ in range(90):
        owner.step()                                 # the owner reads after every tick
    joined._sync()                                   # the other console once for all 90
    assert owner.trails
    assert {n: [d.time for d in t] for n, t in joined.trails.items()} == \
        {n: [d.time for d in t] for n, t in owner.trails.items()}


def test_the_setup_screen_holds_the_simulator(owner) -> None:
    owner.settle()
    assert not owner.paused
    tick = owner.picture.tick
    owner.setup.open()
    owner._drive(5.0)
    assert owner.picture.tick == tick and owner.sim.status.state == v1.SimRunState.SR_PAUSED
    owner.setup.close()
    owner._drive(1.0)
    assert not owner.paused and owner.picture.tick > tick
    owner.toggle_pause()                             # paused by the trainee: it stays paused
    owner._drive(0.0)
    owner.setup.open()
    owner._drive(1.0)
    owner.setup.close()
    owner._drive(1.0)
    assert owner.paused


# -- two processes on DDS ------------------------------------------------------------------


@pytest.fixture
def simulator(monkeypatch):
    pytest.importorskip("cyclonedds")
    partition = f"atc-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("ATC_BUS", "dds")
    monkeypatch.setenv("ATC_BUS_PARTITION", partition)
    process = subprocess.Popen(
        [sys.executable, "-m", "sim", "--scenario", "DRILL-CONFLICT", "--paused", "--no-record", "--max-seconds", "120"],
        cwd=ROOT, env=os.environ.copy(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    yield process
    process.terminate()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()


def test_a_console_steers_a_simulator_in_another_process(simulator) -> None:
    console = ConsoleApp(remote=True)
    try:
        assert console._await(lambda: console.sim.ready, 30.0), "no simulator answered"
        assert console.paused and console.scenario_name == "DRILL-CONFLICT"
        for _ in range(70):                          # the drill's first track at tick 63
            console.step()
        assert console.picture.tick == 70 and console.picture.tracks
        # a console joining the paused simulator has its picture at once (kept on DDS)
        paused = ConsoleApp(remote=True)
        try:
            assert paused._await(lambda: paused.sim.ready and paused.picture.tick == 70 and paused.picture.tracks, 15.0)
            assert paused.paused and set(paused.picture.tracks) == set(console.picture.tracks)
        finally:
            paused.close()
        console.layers.enabled["INSTR"] = True       # the instructor's picture comes only when read
        console.settle()
        assert console._await(lambda: console.sim.instructor is not None)
        console.change_speed(1)
        console.settle()
        assert console.sim.status.speed == 8
        # a load: the simulator starts the new session, the console follows it
        config = WAOSessionConfig(position="WAO3", seed=3, duration_s=1800.0)
        console.apply_setup("WAO3", config, "SIM", False)
        console.settle()
        assert console._await(lambda: console.picture.trainee_position == "WAO3", 15.0)
        assert SessionSetup.from_json(console.sim.setup_json).scenario == "WAO3"
        assert console._await(lambda: "WAO3" in console.event_log[0][1] if console.event_log else False, 15.0)
        # a second console joining now gets the session and the simulator's state, not the old
        # session's last tracks (still in the DDS history: the new session has not ticked yet)
        late = ConsoleApp(remote=True)
        try:
            assert late._await(lambda: late.sim.ready and late.picture.trainee_position == "WAO3", 15.0)
            assert late.picture.plans and late.picture.session.session_id == console.picture.session.session_id
            late.settle()
            assert late.picture.tick < 70 and "WAO3" in late.event_log[0][1]
        finally:
            late.close()
        console.step()
        tick = console.picture.tick
        console.step()
        assert tick < 70 and console.picture.tick == tick + 1     # the new session's ticks go on
    finally:
        console.close()
    assert simulator.poll() is None                  # the consoles leave, the simulator runs on
    # the simulator stops: a console sees it gone, not a frozen picture
    watcher = ConsoleApp(remote=True)
    try:
        assert watcher._await(lambda: watcher.sim.ready, 15.0)
        simulator.terminate()
        simulator.wait(10)
        assert watcher._await(lambda: not watcher.sim.ready, 10.0)
    finally:
        watcher.close()
        pygame.quit()
