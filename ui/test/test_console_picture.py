"""
Phase 0-4b: the scope draws the core's bus messages (console.picture),
keyed by system track number and callsign, not the simulated aircraft.
"""

import ast
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from ui import theme
from ui.app import ConsoleApp

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def app():
    console = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT", ai_enabled=True)   # the AI takes the hand-off; the encounter follows
    yield console
    console._stop_live()
    pygame.quit()


def test_the_track_renderer_reads_only_the_picture() -> None:
    tree = ast.parse((ROOT / "ui" / "tracks.py").read_text())
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not {m for m in imported if m and m.split(".")[0] in ("runtime", "operations", "sim", "core", "scenario")}
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert not attributes & {"engine", "world", "operations", "state", "last_conflicts", "last_predictions"}


def test_a_new_track_shows_no_speed_until_it_is_estimated(app) -> None:
    app.reset()
    new = None
    for _ in range(400):
        app.step()
        new = next((t for t in app.picture.tracks.values() if not t.velocity_known), None)
        if new is not None:
            break
    assert new is not None
    app.view.set_range(60)
    app.view.center_on(new.latitude, new.longitude)
    app._draw()
    layout = app.tracks.layouts[new.track_number]
    assert layout.lines[1].endswith(" --") and layout.vector_end == layout.pos


def test_blocks_come_from_the_strips_and_alerts_from_the_core(app) -> None:
    app.reset()
    alert = None
    for _ in range(400):
        app.step()
        if app.picture.alerts:
            alert = next(iter(app.picture.alerts.values()))
            break
    assert alert is not None
    app.view.set_range(200)
    track = app.picture.track_of(alert.first)
    app.view.center_on(track.latitude, track.longitude)
    app._draw()
    for callsign in (alert.first, alert.second):
        layout = app.tracks.layout_of(callsign)
        assert layout is not None and layout.ring == theme.ALERT
        strip = app.picture.strip_of(callsign)
        assert layout.lines[0].startswith(strip.callsign) and layout.symbol == strip.identity
    # select by a click on the symbol: the flight's callsign
    layout = app.tracks.layout_of(alert.first)
    app._select_at(*layout.pos)
    assert app.selected == alert.first
    app._draw()
    assert app.tracks.layout_of(alert.first).selected


def test_the_ground_truth_is_the_instructor_overlay(app, monkeypatch) -> None:
    app._draw()
    callsigns = [t.callsign for t in app.picture.tracks.values() if t.callsign][:2]
    assert len(callsigns) == 2
    monkeypatch.setattr(type(app), "truth_conflicts", lambda self: [tuple(callsigns)])
    drawn = []
    monkeypatch.setattr(app.tracks, "draw_truth_lines", lambda _app, pairs: drawn.append(pairs))
    app.layers.enabled["INSTR"] = False
    app._draw()
    assert drawn == []
    app.layers.enabled["INSTR"] = True
    app._draw()
    assert drawn == [[tuple(callsigns)]]
    app.layers.enabled["INSTR"] = False
