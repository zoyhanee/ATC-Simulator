"""
Phase 0-4d2: the console steers the simulator only through the control channel
(SimControl / SimStatus / InstructorPicture, console.sim_link); it pumps the in-process
simulator (sim.host) in a few places only, which 0-4d3 moves to a process of its own.
"""

import ast
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from ui.app import ConsoleApp

ROOT = Path(__file__).resolve().parents[2]
PUMPS = {"__init__", "step", "settle", "_drive", "close", "main", "_run_console"}   # where the console runs the in-process host


def test_the_console_touches_the_simulator_only_where_it_pumps_it() -> None:
    tree = ast.parse((ROOT / "ui" / "app.py").read_text())
    misuse = []
    for function in ast.walk(tree):
        if not isinstance(function, ast.FunctionDef) or function.name in PUMPS:
            continue
        misuse += [f"{function.name}:{node.lineno}" for node in ast.walk(function)
                   if isinstance(node, ast.Attribute) and node.attr == "host"]
    assert misuse == []
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    imported |= {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    forbidden = ("runtime.simulation_engine", "runtime.world", "controller", "recording", "replay",
                 "sim.live_traffic", "traffic.feed", "scenario.wao_scenario", "scenario.drill_scenario")
    assert not {m for m in imported if m and m.startswith(forbidden)}
    for name in ("command_window.py", "setup_screen.py", "plan_editor.py", "tracks.py", "strip_bay.py"):
        attributes = {node.attr for node in ast.walk(ast.parse((ROOT / "ui" / name).read_text()))
                      if isinstance(node, ast.Attribute)}
        assert not attributes & {"host", "engine", "operations", "agent", "recorder", "live_manager"}, name


@pytest.fixture(scope="module")
def app():
    console = ConsoleApp(record=False, scenario_name="WAO1", ai_enabled=False)
    yield console
    console.close()
    pygame.quit()


def test_pause_speed_and_step_keys_send_requests(app) -> None:
    app.settle()
    assert not app.paused and app.sim.speed == 4
    app.change_speed(1)
    app.toggle_pause()
    app.settle()
    assert app.paused and app.sim.speed == 8
    time_s = app.picture.time_s
    app._key(type("E", (), {"key": pygame.K_n, "unicode": "n", "mod": 0})())
    app.settle()
    assert app.picture.time_s == time_s + 1.0
    app.step()                                   # headless: one tick, also while paused
    assert app.picture.time_s == time_s + 2.0 and app.paused
    app._draw()
    assert any(b.label == "PAUSED" for b in app.buttons)
    app.toggle_pause()
    app.change_speed(-1)
    app.settle()


def test_the_instructor_sets_a_runway_while_paused(app) -> None:
    app.toggle_pause()
    app.settle()
    base = next(b for b, s in app.picture.aerodromes.items() if s.active_runway)
    app.selected_base = base
    app._draw()
    current = app.picture.aerodromes[base].active_runway
    choices = [b for b in app.buttons if b.label.startswith("RWY ") and b.label != f"RWY {current}"]
    assert choices
    wind = app.picture.aerodromes[base].wind_speed_kt
    time_s = app.picture.time_s
    choices[0].action()
    app._nudge_wind(0.0, 4.0)
    app.settle()
    state = app.picture.aerodromes[base]
    assert app.picture.time_s == time_s           # shown at once, while paused
    assert state.manual and f"RWY {state.active_runway}" == choices[0].label
    assert state.wind_speed_kt == pytest.approx(wind + 4.0)
    app._set_runway(None)
    app.toggle_pause()
    app.settle()
    assert not app.picture.aerodromes[base].manual and not app.paused
    app.selected_base = None


def test_ai_and_the_instructor_overlay_come_from_the_simulator(app) -> None:
    app.toggle_ai()
    app.settle()
    assert app.ai_enabled and app.sim.status.ai_enabled
    app.layers.enabled["INSTR"] = True
    for _ in range(600):
        app.step()
        if app.sim.instructor is not None and app.sim.instructor.ai_notes and app.sim.instructor.routes:
            break
    truth = app.sim.instructor
    assert truth is not None and truth.stamp.time_s == app.picture.time_s
    callsign = truth.ai_notes[0].callsign
    assert app.ai_note(callsign) == truth.ai_notes[0].rationale
    app.selected = truth.routes[0].callsign
    app._draw()                                   # the route of the truth, drawn without the engine
    app.layers.enabled["INSTR"] = False
    app.toggle_ai()
    app.step()
    assert not app.ai_enabled and app.ai_note(callsign) is None
    app.selected = None
