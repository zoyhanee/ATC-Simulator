"""
Display settings and radar picture on the scope: speed vector length,
track history (radar plots of the last N seconds, default 40 s) and
symbol size are the controller's to choose (F3 panel, V key) and are
kept between sessions; Shift+click on a history dot tells which radar
site plotted it; the radar sites are a chart layer.
"""

import json
import math
import os

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame
import pytest

from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.location import Location
from runtime.observation_model import make_observation_model
from ui import theme
from ui.app import ConsoleApp
from ui.display_settings import HISTORY_SECONDS, SYMBOL_SIZES, VECTOR_SECONDS, DisplaySettings
from ui.tracks import HistoryDot, history_window


# ----------------------------------------------------------------------
# Settings model
# ----------------------------------------------------------------------

def test_defaults_are_a_short_vector_and_40_s_of_history() -> None:
    settings = DisplaySettings()
    assert settings.vector_s == 30 and settings.vector_label() == "30 s"
    assert settings.history_s == 40 and settings.history_label() == "40 s"
    assert settings.symbol_size == "M"


def test_step_stops_at_the_ends_and_v_cycles_through_off() -> None:
    settings = DisplaySettings()
    for _ in range(10):
        settings.step("history_s", +1)
    assert settings.history_s == max(HISTORY_SECONDS)
    for _ in range(10):
        settings.step("history_s", -1)
    assert settings.history_s == 0 and settings.history_label() == "OFF"
    for _ in range(10):
        settings.step("symbol_size", -1)
    assert settings.symbol_size == SYMBOL_SIZES[0]

    settings.vector_s = VECTOR_SECONDS[-1]
    settings.cycle_vector()
    assert settings.vector_s == 0 and settings.vector_label() == "OFF" and settings.vector_minutes == 0.0
    settings.cycle_vector()
    assert settings.vector_s == 15


def test_settings_are_saved_and_bad_or_old_values_fall_back(tmp_path) -> None:
    path = str(tmp_path / "sub" / "display.json")
    settings = DisplaySettings(vector_s=60, history_s=90, symbol_size="L")
    assert settings.save(path)
    assert DisplaySettings.load(path) == settings

    with open(path, "w", encoding="utf-8") as handle:
        # an older file (dot count / spacing) and values that are not options
        json.dump({"vector_s": 7, "history_dots": 10, "history_interval_s": 8, "symbol_size": "HUGE"}, handle)
    assert DisplaySettings.load(path) == DisplaySettings()

    with open(path, "w", encoding="utf-8") as handle:
        handle.write("{not json")
    assert DisplaySettings.load(path) == DisplaySettings()
    assert DisplaySettings.load(str(tmp_path / "missing.json")) == DisplaySettings()


def test_history_window_is_time_based_without_the_current_plot() -> None:
    trail = [HistoryDot(float(t), 0.0, 0.0) for t in range(21)]
    assert [d.time for d in history_window(trail, 20.0, 5.0)] == [19.0, 18.0, 17.0, 16.0, 15.0]
    assert [d.time for d in history_window(trail, 30.0, 12.0)] == [19.0, 18.0]
    assert history_window(trail, 20.0, 0.0) == []
    assert history_window(trail[:1], 0.0, 40.0) == []


# ----------------------------------------------------------------------
# Console
# ----------------------------------------------------------------------

@pytest.fixture(scope="module")
def app():
    console = ConsoleApp(record=False)
    yield console
    console.close()
    pygame.quit()


def add_track(app, callsign="DSP001", heading=90.0, speed=480.0, lat=36.6, lon=126.3):
    aircraft = Aircraft(
        id=app.host.operations.aircraft_id_for(callsign),
        callsign=callsign,
        aircraft_type="A320",
        category=AircraftCategory.CIVIL,
        state=AircraftState(location=Location(lat, lon, 30000), heading=heading, ground_speed=speed),
    )
    # a civil flight with a plan: the core correlates its radar track by the SSR code
    # (phase 0-3e: a track with neither a plan nor an ADS-B identity is not shown)
    aircraft.metadata["transponder_3a"] = app.host.operations.ssr_code_for(callsign)
    app.host.engine.world.add_entity(aircraft)
    app.host.operations.handoff.assign(aircraft.id, "ACC")
    app.host.operations.register_callsign(aircraft.id, aircraft.callsign)
    return aircraft


def test_console_starts_with_the_defaults(app) -> None:
    assert app.display == DisplaySettings()
    assert app.tracks.symbol_px == app.display.symbol_px
    assert app.layers.enabled["RADAR"]


def test_vector_length_follows_the_setting(app) -> None:
    aircraft = add_track(app, "DSPVEC")
    for _ in range(25):         # first plot when a beam passes it, speed from the plots (phase 0-3d)
        app.step()
    app.view.set_range(60)
    app.view.center_on(36.6, 126.3)
    for seconds in (30, 0, 120):
        app.display.vector_s = seconds
        app._draw()
        layout = app.tracks.layout_of(aircraft.callsign)
        length_px = math.hypot(layout.vector_end[0] - layout.pos[0], layout.vector_end[1] - layout.pos[1])
        speed = app.picture.track_of(aircraft.callsign).ground_speed_kt
        assert length_px == pytest.approx(speed * seconds / 3600.0 * app.view.scale, abs=1.0)
    app.display.vector_s = 30
    app.host.engine.world.remove_entity(aircraft.id)


def test_v_key_cycles_the_vector_and_saves(app) -> None:
    app.display.vector_s = 30
    app._key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=0, unicode="v"))
    assert app.display.vector_s == 60
    assert DisplaySettings.load().vector_s == 60
    app.display.vector_s = 30


def focus(app, aircraft, range_nm=30):
    track = app.picture.track_of(aircraft.callsign)
    app.view.set_range(range_nm)
    app.view.center_on(track.latitude, track.longitude)
    app._draw()


def track_number(app, aircraft) -> int:
    """The system track of a test aircraft (the console's key)."""
    return app.picture.track_of(aircraft.callsign).track_number


def test_history_shows_the_last_40_s_in_the_track_colour(app) -> None:
    aircraft = add_track(app, "DSPHIS", heading=0.0, speed=600.0)
    for _ in range(70):
        app.step()
    focus(app, aircraft)
    now = app.host.engine.time
    number = track_number(app, aircraft)
    dots = [d for x, y, n, d in app.tracks.drawn_dots if n == number]
    assert len(dots) >= 5
    assert all(now - 40.0 - 1e-6 <= d.time < now for d in dots)
    layout = app.tracks.layouts[number]
    near = max(dots, key=lambda d: d.time)
    far = min(dots, key=lambda d: d.time)
    near_px = app.screen.get_at(tuple(int(v) for v in app.view.nm_to_screen(near.x, near.y)))[:3]
    far_px = app.screen.get_at(tuple(int(v) for v in app.view.nm_to_screen(far.x, far.y)))[:3]
    assert near_px != theme.RADAR_BG and far_px != theme.RADAR_BG
    assert sum(abs(a - b) for a, b in zip(near_px, layout.symbol_color)) < sum(
        abs(a - b) for a, b in zip(far_px, layout.symbol_color)
    )
    # 12 s instead of 40 s: fewer dots, none older
    app.display.history_s = 12
    app._draw()
    short = [d for x, y, n, d in app.tracks.drawn_dots if n == number]
    assert 0 < len(short) < len(dots) and all(now - d.time <= 12.0 + 1e-6 for d in short)
    app.display.history_s = 40
    app.host.engine.world.remove_entity(aircraft.id)


def test_shift_click_on_a_history_dot_names_the_radar_site(app) -> None:
    # radar network picture: every plot comes from a long-range site
    model = make_observation_model("RADAR_NET", seed=5)
    model.reset()
    model.attach_bus(app.host.engine.bus)          # its system tracks reach the console's picture
    app.host.engine.observation_model = model
    app.host.engine._bind_observation()
    aircraft = add_track(app, "DSPSITE", heading=45.0, speed=450.0, lat=36.4, lon=127.4)
    for _ in range(45):
        app.step()
    focus(app, aircraft, 20)
    number = track_number(app, aircraft)
    dots = [(x, y, d) for x, y, n, d in app.tracks.drawn_dots if n == number]
    assert dots and all(d.site for _x, _y, d in dots)
    sites = {s.code for s in app.radar_sites}
    assert {d.site for _x, _y, d in dots} <= sites
    assert len({d.site for _x, _y, d in dots}) >= 2       # overlapping sites

    x, y, dot = dots[len(dots) // 2]
    assert app.show_plot_info_at((x + 2, y + 1))
    assert app.plot_info[0] == number and app.plot_info[1].site is not None
    app._draw()                                           # popup + line of sight
    site = app.radar_site(app.plot_info[1].site)
    assert site is not None and app.plot_info[1].plot.range_nm > 0
    # quality of the track names the site of its last plot
    quality = app.host.engine.last_observation.quality[aircraft.id]
    assert quality.site in sites
    # Esc closes it; a click far from any dot finds nothing
    app._key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0, unicode=""))
    assert app.plot_info is None
    assert not app.show_plot_info_at((app.view.rect.x + 3, app.view.rect.y + 3))
    app.host.engine.world.remove_entity(aircraft.id)


def test_radar_sites_layer_and_site_coverage(app) -> None:
    site = app.radar_site("YMS")
    assert site is not None
    app.view.set_range(400)
    app.view.center_on(site.latitude, site.longitude)
    app.layers.enabled["RADAR"] = True
    app._draw()
    sx, sy = app.view.to_screen(site.latitude, site.longitude)
    assert app.screen.get_at((int(sx), int(sy)))[:3] == theme.RADAR_SITE
    assert app.radar_site_at(sx + 2, sy) is site
    app.selected = None
    app._select_at(sx + 2, sy)
    assert app.radar_site_selected == "YMS"
    app._draw()                                           # coverage rings
    app._select_at(sx + 2, sy)
    assert app.radar_site_selected is None
    app.layers.enabled["RADAR"] = False
    app._draw()
    assert app.screen.get_at((int(sx), int(sy)))[:3] != theme.RADAR_SITE
    app.layers.enabled["RADAR"] = True


def test_display_panel_changes_settings_with_buttons(app) -> None:
    app.show_display = False
    app._key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F3, mod=0, unicode=""))
    assert app.show_display
    app._draw()
    panel = app._display_rect()
    plus = sorted((b for b in app.buttons if b.label == "+" and panel.contains(b.rect)), key=lambda b: b.rect.y)
    minus = [b for b in app.buttons if b.label == "-" and panel.contains(b.rect)]
    assert len(plus) == 3 and len(minus) == 3          # vector, history, symbol

    before = app.tracks.symbol_px
    plus[2].action()
    assert app.display.symbol_size == "L"
    assert app.tracks.symbol_px > before and app.font_symbol.get_height() > 14
    plus[1].action()
    assert app.display.history_s == 60
    assert DisplaySettings.load().symbol_size == "L"

    # clicks on the panel do not reach the scope underneath
    app.selected = None
    inside = (panel.x + 20, panel.bottom - 4)
    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=inside))
    assert app.selected is None

    default = next(b for b in app.buttons if b.label == "DEFAULT")
    default.action()
    assert app.display == DisplaySettings()
    assert app.tracks.symbol_px == DisplaySettings().symbol_px
    app._draw()
    close = next(b for b in app.buttons if b.label == "x")
    close.action()
    assert not app.show_display


def test_data_block_keeps_clear_of_its_own_history_and_vector(app) -> None:
    for heading in (45.0, 225.0, 135.0):
        aircraft = add_track(app, f"DSPB{int(heading):03d}", heading=heading, speed=520.0)
        app.display.vector_s = 60
        for _ in range(45):
            app.step()
        focus(app, aircraft)
        layout = app.tracks.layout_of(aircraft.callsign)
        assert layout.history_end is not None
        assert layout.block_rect is not None
        assert not layout.covers_own_lines(layout.block_rect)
        app.host.engine.world.remove_entity(aircraft.id)
    app.display.vector_s = 30
