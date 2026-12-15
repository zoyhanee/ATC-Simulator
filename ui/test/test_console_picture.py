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


def _modules_and_attributes(path: Path) -> tuple[set, set]:
    tree = ast.parse(path.read_text())
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    return imported, {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}


def test_the_command_window_strip_bay_and_console_views_read_only_the_picture() -> None:
    paths = ("ui/command_window.py", "ui/strip_bay.py", "console/flight.py", "console/day_plan.py")
    for path in (ROOT / p for p in paths):
        imported, attributes = _modules_and_attributes(path)
        assert not {m for m in imported if m and m.split(".")[0] in ("runtime", "operations", "sim", "core", "scenario")}
        assert not attributes & {"engine", "world", "operations", "last_observation", "navigation", "metadata"}


def _texts(app, monkeypatch) -> list[str]:
    texts: list[str] = []
    draw_text = app._text
    monkeypatch.setattr(app, "_text", lambda text, *a, **k: (texts.append(str(text)), draw_text(text, *a, **k))[1])
    return texts


def test_the_selected_flight_is_its_track_and_strip_not_the_aircraft(app, monkeypatch) -> None:
    from knowledge.location import Location

    app.reset()
    track = None
    for _ in range(200):
        app.step()
        track = next((t for t in app.picture.tracks.values() if t.callsign and t.velocity_known
                      and app.picture.strip_of(t.callsign) is not None), None)
        if track is not None:
            break
    assert track is not None
    app.selected = track.callsign
    flight = app._selected()
    assert flight.state.location.altitude == track.altitude_ft and flight.track is track
    # the simulated aircraft moves away; the panels keep showing the system track
    aircraft = app.flight_aircraft(track.callsign)
    location = aircraft.state.location
    aircraft.state.location = Location(location.latitude, location.longitude, 77_700.0)
    texts = _texts(app, monkeypatch)
    app.command_window.open(0)
    app._draw()
    fl = f"FL {round(track.altitude_ft / 100):03d}"
    assert any(text.startswith(fl) for text in texts)
    assert not any("777" in text for text in texts)
    app.command_window.close()


def test_an_unknown_speed_gives_no_arrival_verdict(app, monkeypatch) -> None:
    import dataclasses

    from console.flight import state_of

    flight = next(f for f in map(app.flight, (t.callsign for t in app.picture.tracks.values())) if f and f.state)
    track = dataclasses.replace(flight.track, velocity_known=False, ground_speed_kt=0.0)
    info = dataclasses.replace(flight.info, assigned_moa=None)          # every MOA is a reassignment
    unknown = dataclasses.replace(flight, track=track, state=state_of(track, flight.strip), info=info)
    texts = _texts(app, monkeypatch)
    app._draw_reassign_menu(10, 10, unknown, unknown.info)
    rows = [text for text in texts if "NM" in text]
    assert rows and all("SPEED ?" in text or "INACTIVE" in text or "RSV" in text for text in rows)
    assert app._eta(unknown.state, 50.0) == "-:--:--"


def test_the_radar_line_names_the_track_source(app) -> None:
    import dataclasses

    from bus import v1

    track = next(t for t in app.picture.tracks.values())
    ideal = dataclasses.replace(track, source=v1.TrackSource.TRACK_IDEAL.value)
    adsb = dataclasses.replace(track, source=v1.TrackSource.TRACK_ADSB.value, sac=0, sic=0)
    assert app.radar_line(None) == "" and app.radar_line(ideal) == ""
    assert app.radar_line(adsb).startswith("ADS-B plot ")


def test_a_lost_track_drops_the_pending_clearance(app, monkeypatch) -> None:
    import dataclasses

    flight = next(f for f in map(app.flight, (t.callsign for t in app.picture.tracks.values())) if f and f.state)
    app.selected = flight.callsign
    app.clearance.bind(flight)
    app.clearance.heading = 90.0
    lost = dataclasses.replace(flight, track=None, state=None)
    monkeypatch.setattr(app, "_selected", lambda: lost)
    sent = []
    monkeypatch.setattr(app, "submit", lambda command, *a, **k: sent.append(command))
    monkeypatch.setattr(app, "human_decision", lambda *a, **k: sent.append("decision"))
    app.send_clearance()
    assert not sent and not app.clearance.pending


def test_a_commit_needs_a_published_target(app, monkeypatch) -> None:
    flight = next(f for f in map(app.flight, (t.callsign for t in app.picture.tracks.values())) if f and f.state)
    app.selected = flight.callsign
    sent = []
    monkeypatch.setattr(app, "submit", lambda command, *a, **k: sent.append(command))
    app.cmd_commit("NOSUCH99")
    assert not sent
