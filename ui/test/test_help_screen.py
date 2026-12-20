"""
The help screen (F1): the desktop app shows it at its first start and never again once closed;
while it is open, keys and clicks are its own.
"""

import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

import userdata
from ui import help_screen
from ui.app import ConsoleApp


@pytest.fixture
def data_folder(monkeypatch, tmp_path):
    monkeypatch.setenv(userdata.DATA_DIR_ENV, str(tmp_path))
    return tmp_path


def key(app: ConsoleApp, code: int) -> None:
    pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=code, mod=0, unicode=""))
    app._handle_events()


def test_first_start_shows_it_once(data_folder) -> None:
    app = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT", first_run_help=True)
    try:
        assert app.help.visible
        app._draw()
        key(app, pygame.K_ESCAPE)
        assert not app.help.visible
        assert help_screen.load_state(str(data_folder / "app_state.json")) == {"help_seen": True}
    finally:
        app.close()
    again = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT", first_run_help=True)
    try:
        assert not again.help.visible
    finally:
        again.close()


def test_the_source_tree_console_does_not_open_it_by_itself(data_folder) -> None:
    app = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT")
    try:
        assert not app.help.visible
        key(app, pygame.K_F1)
        assert app.help.visible
        paused = app.paused
        key(app, pygame.K_SPACE)            # its own: the session is not paused or run under it
        assert app.paused == paused and app.help.visible
        key(app, pygame.K_F1)
        assert not app.help.visible
    finally:
        app.close()


def test_its_close_button_closes_it(data_folder) -> None:
    app = ConsoleApp(record=False, scenario_name="DRILL-CONFLICT")
    try:
        app.help.open()
        app._draw()
        close = next(b for b in app.buttons if b.label.startswith("CLOSE"))
        assert [b.label for b in app.buttons] == [close.label]    # only its own buttons while open
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=close.rect.center))
        app._handle_events()
        assert not app.help.visible
    finally:
        app.close()


def test_a_state_file_it_cannot_read_is_a_first_start(tmp_path) -> None:
    path = tmp_path / "app_state.json"
    path.write_text("not json", encoding="utf-8")
    assert help_screen.load_state(str(path)) == {}
    assert help_screen.save_state({"help_seen": True}, str(path))
    assert help_screen.load_state(str(path)) == {"help_seen": True}
