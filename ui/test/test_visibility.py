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
    assert any(b.label == "START (Enter)" for b in app.buttons)
    # only the setup screen takes clicks while it is open
    assert not any(b.label == "RESET" for b in app.buttons)
    app.setup.start()
    assert not app.setup.visible
    ops = app.operations
    assert ops.trainee_position == "WAO3"
    assert ops.session_config["difficulty"] == "HARD"
    assert ops.session_config["daily_sorties"]["GUNSAN"] == app.setup.config.daily_sorties["GUNSAN"]
    # the scope shows the WAO 3 sector (south-west)
    gunsan = ops.airspace.bases["GUNSAN"].location
    gx, gy = app.view.to_screen(gunsan.latitude, gunsan.longitude)
    assert app.view.rect.collidepoint(gx, gy)
    assert app.view.range_nm < 400
    app._draw()
    app.setup.set_scenario("WAO1")
    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1"), "SIM", False)
