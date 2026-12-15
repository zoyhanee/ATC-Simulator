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
from operations.operations import CivilFlight
from ui.app import ConsoleApp
from ui.labels import LabelPlacer


@pytest.fixture(scope="module")
def app():
    console = ConsoleApp(record=False)
    yield console
    console.close()
    pygame.quit()


def add_dense_traffic(app, count=60, seed=1):
    rng = random.Random(seed)
    ops = app.host.operations
    for i in range(count):
        callsign = f"TST{i:03d}"
        aircraft = Aircraft(
            id=ops.aircraft_id_for(callsign),
            callsign=callsign,
            aircraft_type="A320",
            category=AircraftCategory.CIVIL,
            state=AircraftState(
                location=Location(36.6 + rng.uniform(-0.25, 0.25), 126.3 + rng.uniform(-0.3, 0.3), 30000),
                heading=rng.uniform(0, 360),
                ground_speed=450,
            ),
        )
        # a civil flight with a plan: the core correlates its radar track by the SSR code
        # (phase 0-3e: a track with neither a plan nor an ADS-B identity is not shown)
        aircraft.metadata["transponder_3a"] = ops.ssr_code_for(callsign)
        app.host.engine.world.add_entity(aircraft)
        # the core's flight plan of it: a command for a flight the core does not manage is rejected (phase 0-6b1)
        ops.civil_flights.append(CivilFlight(callsign, "A320", 0.0, [], 30000.0, 450.0, spawned=True,
                                             aircraft_id=aircraft.id))
        ops.handoff.assign(aircraft.id, "ACC")
        ops.register_callsign(aircraft.id, aircraft.callsign)
    for _ in range(13):         # the console shows the observation: let the radar plot them (one rotation)
        app.step()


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
    moved = app.tracks.layouts[layout.track_number].block_rect
    assert layout.track_number in app.tracks.manual_offsets
    assert abs(moved.centerx - target[0]) <= 2 and abs(moved.centery - target[1]) <= 2

    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=moved.center))
    app._mouse_up(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=moved.center))
    assert layout.track_number not in app.tracks.manual_offsets


def test_right_click_symbol_opens_details_and_sets_identity(app) -> None:
    app._draw()
    layout = next(l for l in app.tracks.layouts.values() if l.callsign.startswith("TST"))
    pos = (int(layout.pos[0]), int(layout.pos[1]))
    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=3, pos=pos))
    app._mouse_up(pygame.event.Event(pygame.MOUSEBUTTONUP, button=3, pos=pos))
    assert app.popup == layout.callsign

    app._draw()
    button = next(b for b in app.buttons if b.label == "H")
    app._mouse_down(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=button.rect.center))
    app.step()
    assert app.host.operations.identity_of(app.host.operations.flight_id_of(layout.callsign)) == "H"
    app._draw()
    assert app.tracks.layouts[layout.track_number].symbol == "H"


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
    app.settle()                 # the simulator loads the session (SimControl SC_LOAD)
    ops = app.host.operations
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
    app.settle()


def test_strip_bay_docks_under_the_scope_and_selects(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", difficulty="SURGE", seed=4), "SIM", True)

    app.settle()
    for _ in range(1500):
        app.step()
    app.bay.enabled = True
    app._draw()
    height = app.screen.get_height()
    assert app.view.rect.bottom <= height - 200
    airborne = [(r, callsign) for r, flying, callsign in app.bay._hits if flying]
    assert airborne
    rect, callsign = airborne[0]
    app._mouse_down(type("E", (), {"button": 1, "pos": rect.center})())
    assert app.selected == callsign
    app.bay.toggle()
    app._draw()
    assert app.view.rect.bottom == height
    app.bay.toggle()


def _key(app, key=0, ch="", mod=0):
    app._key(type("E", (), {"key": key, "unicode": ch, "mod": mod})())


def test_command_window_sends_heading_altitude_speed_in_one_go(app) -> None:
    import pygame as pg

    from commands.mcrc_commands import AcceptHandoffCommand
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)

    app.settle()
    ops = app.host.operations
    target = None
    for _ in range(1500):
        app.step()
        target = next((
            a for a in app.host.engine.world.aircraft()
            if ops.handoff.offered_to(a.id) == "WAO1" and app.picture.track_of(a.callsign) is not None
        ), None)
        if target:
            break
    app.selected = target.callsign
    window = app.command_window
    # C opens the window; before the hand-off it is read-only
    _key(app, pg.K_c, "c")
    app._draw()
    assert window.visible and window.rect is not None and not window.can_command(app.flight(target.callsign))
    assert app.view.rect.contains(window.rect)
    layout = app.tracks.layout_of(target.callsign)
    assert layout is not None                             # opens beside the selected track
    assert min(abs(window.rect.left - layout.pos[0]), abs(window.rect.right - layout.pos[0])) <= 44
    _key(app, 0, "2")
    assert not window.values["HDG"]                       # no entry without control
    labels = {b.label: b for b in app.buttons}
    assert labels["ACCEPT K"].enabled and not labels["SEND Enter"].enabled
    labels["ACCEPT K"].action()
    app.step()
    app._draw()
    assert window.can_command(app.flight(target.callsign))
    # one transmission: heading, altitude and speed
    for ch in "270L":
        _key(app, 0, ch)
    _key(app, pg.K_TAB)
    for ch in "200":
        _key(app, 0, ch)
    _key(app, pg.K_s, "s")                                  # jump to SPD
    for ch in "M.80":
        _key(app, 0, ch)
    assert window.values == {"HDG": "270L", "ALT": "200", "SPD": "M.80"}
    app._draw()
    _key(app, pg.K_RETURN, "\r")
    assert not window.pending
    app.step()
    assert target.state.target_heading == 270.0 and target.state.turn_direction == "L"
    assert target.state.target_altitude == 20000.0 and target.state.target_mach == 0.80
    log = [text for _t, text, _c in app.event_log if text.startswith("ME ")]
    assert log and "TURN LEFT HEADING 270" in log[-1] and "FL200" in log[-1]
    # wheel on a field steps it, Esc clears then closes
    app._draw()
    window.wheel(window.field_rects["ALT"].center, 1)
    assert window.values["ALT"] == "210"
    _key(app, pg.K_ESCAPE)
    assert window.visible and not window.pending
    _key(app, pg.K_ESCAPE)
    assert not window.visible
    # bad entry is not sent
    _key(app, pg.K_a, "a")
    assert window.visible and window.focus == 1
    for ch in "99999":
        _key(app, 0, ch)
    _key(app, pg.K_RETURN, "\r")
    assert window.pending                                   # kept for correction
    window.close()


def test_console_draws_the_radar_picture_not_the_truth(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)

    app.settle()
    for _ in range(200):
        app.step()
    app.view.set_range(400)
    app._draw()
    observation = app.host.engine.last_observation
    assert observation.model == "RADAR_NET"
    tracks = app.host.engine.observation_model.tracker.tracks
    by_number = {t.track_number: t for t in tracks.values()}
    shown = 0
    for number, layout in app.tracks.layouts.items():
        track = by_number[number]          # a system track of the core, at its position
        assert layout.pos == app.view.to_screen(track.latitude, track.longitude)
        shown += 1
    assert shown > 0


def test_console_commands_are_recorded_as_human_decisions(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)

    app.settle()
    ops = app.host.operations
    target = None
    for _ in range(1500):
        app.step()
        target = next((
            a for a in app.host.engine.world.aircraft()
            if ops.handoff.offered_to(a.id) == "WAO1" and app.picture.track_of(a.callsign) is not None
        ), None)
        if target:
            break
    app.selected = target.callsign
    app.cmd_accept()
    result_events = []
    app.host.engine.recorder = None
    result = app.host.engine.tick()
    result_events += result.events
    decision = next(e for e in result_events if getattr(e, "kind", "") == "DECISION_MADE")
    assert decision.data["objective"] == "ACCEPT_HANDOFF" and decision.source == "HUMAN@WAO1"
    command = next(e for e in result_events if getattr(e, "kind", "") == "COMMAND_EXECUTED")
    assert command.cause == decision.id
    # a clearance with an explicit intent is one decision for all its commands
    app._draw()
    composer = app.clearance
    flight = app.flight(target.callsign)
    composer.bind(flight)
    composer.nudge_heading(flight, 30)
    composer.nudge_altitude(flight, 4000)
    composer.intent = "SEPARATION"
    app.send_clearance()
    result = app.host.engine.tick()
    decisions = [e for e in result.events if getattr(e, "kind", "") == "DECISION_MADE"]
    commands = [e for e in result.events if getattr(e, "kind", "") == "COMMAND_EXECUTED"]
    assert len(decisions) == 1 and len(commands) == 2
    assert decisions[0].data["objective"] == "SEPARATION"
    assert decisions[0].data["rationale"].startswith(target.callsign + ", TURN")
    assert all(c.cause == decisions[0].id for c in commands)


def test_cdcm_buttons_and_commit_pick(app) -> None:
    from scenario.sortie_plan import WAOSessionConfig

    app.apply_setup("WAO1", WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, seed=3), "SIM", False)

    app.settle()
    ops = app.host.operations
    sortie = None
    for _ in range(1500):
        app.step()
        sortie = next((s for s in ops.sorties.values()
                       if s.airborne_time is not None and not s.initial_moa_occupant and s.cdcm_code is None
                       and app.picture.track_of(s.callsign) is not None), None)
        if sortie:
            break
    app.selected = sortie.callsign
    app._draw()
    buttons = {b.label: b for b in app.buttons}
    assert buttons["CDCM I"].enabled and buttons["CDCM A"].enabled
    assert not buttons["COMMIT"].enabled             # only for I
    buttons["CDCM I"].action()
    app.step()
    assert ops.identity_of(sortie.aircraft_id) == "I" and sortie.cdcm_by == "WAO1"
    app._draw()
    buttons = {b.label: b for b in app.buttons}
    assert buttons["COMMIT"].enabled
    buttons["COMMIT"].action()
    assert app.commit_pick
    target = next(a for a in app.host.engine.world.aircraft()
                  if a.id != sortie.aircraft_id and app.picture.track_of(a.callsign) is not None)
    app.cmd_commit(target.callsign)
    app.step()
    assert ops.commits.get(sortie.aircraft_id) == target.id and not app.commit_pick
    app._draw()
    assert "CNX CMT" in {b.label for b in app.buttons}
