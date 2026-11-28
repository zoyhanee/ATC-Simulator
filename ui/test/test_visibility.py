"""
Scope readability: data blocks never overlap other text or symbols,
manual (right-drag) placement, right-click details and identity.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import random

import pygame
import pytest

from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from ui.app import ConsoleApp
from ui.labels import LabelPlacer


@pytest.fixture(scope="module")
def app():
    console = ConsoleApp(record=False)
    yield console
    console._stop_live()
    pygame.quit()


def add_dense_traffic(app, count=60, seed=1):
    rng = random.Random(seed)
    ops = app.operations
    for i in range(count):
        aircraft = Aircraft(
            callsign=f"TST{i:03d}",
            aircraft_type="A320",
            category=AircraftCategory.CIVIL,
            state=AircraftState(
                location=Location(36.6 + rng.uniform(-0.25, 0.25), 126.3 + rng.uniform(-0.3, 0.3), 30000),
                heading=rng.uniform(0, 360),
                ground_speed=450,
            ),
        )
        app.engine.world.add_entity(aircraft)
        ops.handoff.assign(aircraft.id, "ACC")
        ops.register_callsign(aircraft.id, aircraft.callsign)
    app.step()      # the console shows the observation: let the radar plot them


def test_blocks_never_overlap_text_or_symbols(app) -> None:
    for _ in range(300):
        app.step()
    add_dense_traffic(app)
    app.view.set_range(120)
    app.view.center_on(36.6, 126.3)
    app.layers.enabled["LABELS"] = True
    app._draw()

    layouts = list(app.tracks.layouts.values())
    blocks = [l.block_rect for l in layouts if l.block_rect is not None]
    symbols = [pygame.Rect(int(l.pos[0]) - 6, int(l.pos[1]) - 7, 12, 14) for l in layouts]
    assert len(blocks) > 20
    for i, a in enumerate(blocks):
        for b in blocks[i + 1:]:
            assert not a.colliderect(b)
        for s in symbols:
            assert not a.colliderect(s)
    # what did not fit is hidden, never drawn on top of something else
    assert len(blocks) + app.tracks.hidden_blocks <= len(layouts)


def test_label_placer_rejects_overlap() -> None:
    placer = LabelPlacer(pygame.Rect(0, 0, 100, 100))
    assert placer.try_place(pygame.Rect(10, 10, 20, 10))
    assert not placer.try_place(pygame.Rect(15, 12, 20, 10))
    assert not placer.try_place(pygame.Rect(95, 95, 20, 10))  # out of bounds


def test_right_drag_moves_block_and_right_click_resets(app) -> None:
    app._draw()
    layout = next(l for l in app.tracks.layouts.values() if l.block_rect is not None)
    rect = layout.block_rect
    start = (rect.centerx, rect.centery)
    target = (start[0] + 60, start[1] + 40)

    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=start))
    app._mouse_motion(pygame.event.Event(pygame.MOUSEMOTION, pos=target, rel=(60, 40), buttons=(0, 0, 1)))
    app._mouse_up(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=target))
    app._draw()
    moved = app.tracks.layouts[layout.aircraft_id].block_rect
    assert layout.aircraft_id in app.tracks.manual_offsets
    assert abs(moved.centerx - target[0]) <= 2 and abs(moved.centery - target[1]) <= 2

    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=moved.center))
    app._mouse_up(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=moved.center))
    assert layout.aircraft_id not in app.tracks.manual_offsets


def test_right_click_symbol_opens_details_and_sets_identity(app) -> None:
    app._draw()
    layout = next(
        l for l in app.tracks.layouts.values()
        if app.engine.world.get_entity(l.aircraft_id).callsign.startswith("TST")
    )
    pos = (int(layout.pos[0]), int(layout.pos[1]))
    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=pos))
    app._mouse_up(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=pos))
    assert app.popup_id == layout.aircraft_id

    app._draw()
    button = next(b for b in app.buttons if b.label == "H")
    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))
    app.step()
    assert app.operations.identity_of(layout.aircraft_id) == "H"
    app._draw()
    assert app.tracks.layouts[layout.aircraft_id].symbol == "H"


def test_airspace_labels_hidden_by_default() -> None:
    from ui.chart_layers import LAYERS

    defaults = {key: default for key, _l, default, _d in LAYERS}
    assert defaults["LABELS"] is False


def test_setup_screen_starts_a_wao_session(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.setup.open()
    app.setup.set_scenario("WAO3")
    app.setup.set_difficulty("HARD")
    app.setup.nudge_daily("GUNSAN", 10.0)
    app._draw()
    assert any(b.label == "NEXT: FLIGHT PLAN" for b in app.buttons)
    # only the setup screen takes clicks while it is open
    assert not any(b.label == "RESET" for b in app.buttons)
    app.setup.start()
    assert not app.setup.visible
    # WAO sessions go through the day flight-plan editor
    editor = app.plan_editor
    assert editor.visible and editor.base in ("GUNSAN", "GWANGJU")
    app._draw()
    assert any(b.label == "CONFIRM & START" for b in app.buttons)
    count = len(editor.entries())
    editor.add()
    assert len(editor.entries()) == count + 1
    added = editor.current()
    # a 1-min interval to the previous take-off blocks the confirmation
    previous = [e for e in editor.entries() if e.takeoff_s < added.takeoff_s][-1]
    editor.update(takeoff_s=previous.takeoff_s + 60)
    editor.confirm_and_start()
    assert editor.visible and "2분" in editor.message
    editor.delete()
    assert len(editor.entries()) == count
    editor.confirm_and_start()
    assert not editor.visible
    ops = app.operations
    assert ops.trainee_position == "WAO3"
    assert ops.session_config["difficulty"] == "HARD"
    # the plan was generated with the setup's per-wing target
    assert ops.day_plan.generation["daily"]["GUNSAN"] == app.setup.config.daily_sorties["GUNSAN"]
    assert ops.session_config["daily_sorties"]["GUNSAN"] == ops.day_plan.aircraft_count("GUNSAN")
    # the scope shows the WAO 3 sector (south-west)
    gunsan = ops.airspace.bases["GUNSAN"].location
    gx, gy = app.view.to_screen(gunsan.latitude, gunsan.longitude)
    assert app.view.rect.collidepoint(gx, gy)
    assert app.view.range_nm < 400
    app._draw()
    app.setup.set_scenario("WAO1")
    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1"), "SIM", False)


def test_strip_bay_docks_under_the_scope_and_selects(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", difficulty="SURGE", seed=4), "SIM", True)
    for _ in range(1500):
        app.step()
    app.bay.enabled = True
    app._draw()
    height = app.screen.get_height()
    assert app.view.rect.bottom <= height - 200
    airborne = [(r, aid) for r, aid, _ in app.bay._hits if aid is not None]
    assert airborne
    rect, aircraft_id = airborne[0]
    app._mouse_down(type("E", (), {"button": 1, "pos": rect.center})())
    assert app.selected_id == aircraft_id
    app.bay.toggle()
    app._draw()
    assert app.view.rect.bottom == height
    app.bay.toggle()


def test_clearance_panel_sends_heading_altitude_speed(app) -> None:
    import pygame as pg

    from commands.mcrc_commands import AcceptHandoffCommand
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)
    ops = app.operations
    target = None
    for _ in range(1500):
        app.step()
        target = next((a for a in app.engine.world.aircraft() if ops.handoff.offered_to(a.id) == "WAO1"), None)
        if target:
            break
    app.submit(AcceptHandoffCommand(aircraft_id=target.id, issuer="WAO1"))
    app.step()
    app.selected_id = target.id
    app._draw()
    labels = {b.label for b in app.buttons}
    assert {"PICK", "CRZ", "SEND (Enter)"} <= labels
    composer = app.clearance
    composer.nudge_altitude(target, 6000)
    composer.nudge_heading(target, 20)
    # Enter sends the pending clearance
    app._key(type("E", (), {"key": pg.K_RETURN, "unicode": "\r"})())
    assert not composer.pending
    app.step()
    assert target.state.target_altitude == composer.current_altitude(target)
    assert any(text.startswith("ME ") and "MAINTAIN" in text for _t, text, _c in app.event_log)
    # typed speed with S: Mach
    app._key(type("E", (), {"key": pg.K_s, "unicode": "s"})())
    for ch in "M80":
        app._key(type("E", (), {"key": 0, "unicode": ch})())
    app._key(type("E", (), {"key": pg.K_RETURN, "unicode": "\r"})())
    app.step()
    assert target.state.target_mach == 0.80


def test_console_draws_the_radar_picture_not_the_truth(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)
    for _ in range(200):
        app.step()
    app.view.set_range(400)
    app._draw()
    observation = app.engine.last_observation
    assert observation.model == "RADAR"
    shown = 0
    for aircraft_id, layout in app.tracks.layouts.items():
        seen = observation.aircraft_states[aircraft_id]
        assert layout.pos == app.view.to_screen(seen.location.latitude, seen.location.longitude)
        shown += 1
    assert shown > 0
    assert set(app.tracks.layouts) <= set(observation.aircraft_states)


def test_console_commands_are_recorded_as_human_decisions(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)
    ops = app.operations
    target = None
    for _ in range(1500):
        app.step()
        target = next((a for a in app.engine.world.aircraft() if ops.handoff.offered_to(a.id) == "WAO1"), None)
        if target:
            break
    app.selected_id = target.id
    app.cmd_accept()
    result_events = []
    app.engine.recorder = None
    result = app.engine.tick()
    result_events += result.events
    decision = next(e for e in result_events if getattr(e, "kind", "") == "DECISION_MADE")
    assert decision.data["objective"] == "ACCEPT_HANDOFF" and decision.source == "HUMAN@WAO1"
    command = next(e for e in result_events if getattr(e, "kind", "") == "COMMAND_EXECUTED")
    assert command.cause == decision.id
    # a clearance with an explicit intent is one decision for all its commands
    app._draw()
    composer = app.clearance
    composer.bind(target)
    composer.nudge_heading(target, 30)
    composer.nudge_altitude(target, 4000)
    composer.intent = "SEPARATION"
    app.send_clearance()
    result = app.engine.tick()
    decisions = [e for e in result.events if getattr(e, "kind", "") == "DECISION_MADE"]
    commands = [e for e in result.events if getattr(e, "kind", "") == "COMMAND_EXECUTED"]
    assert len(decisions) == 1 and len(commands) == 2
    assert decisions[0].data["objective"] == "SEPARATION"
    assert decisions[0].data["rationale"].startswith(target.callsign + ", TURN")
    assert all(c.cause == decisions[0].id for c in commands)
