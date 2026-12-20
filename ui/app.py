"""
MCRC WAO training console (Pygame).

Controls
--------
Mouse wheel / + -      zoom (10 - 1500 NM)
Left/middle drag       pan (on empty scope)          Arrow keys  pan
Home                   whole KADIZ view      W  back to the WAO sector view
F2                     session setup (WAO position, difficulty, sorties/h)
                       -> NEXT: day flight plan of all wings (add / edit /
                          delete, 2 min airborne interval) -> CONFIRM & START
Left click             select track / base
Right click symbol     track details + identity (ID) buttons
Right drag data block  move the data block (right click it: auto placement)
T                      airspace / route / fix labels on-off
1-0                    chart layers on-off
Space                  pause / run      N  single step (paused)
, .                    slower / faster  I  toggle AI WAO
V                      speed vector length OFF / 15 s / 30 s / 1 / 2 / 4 min
F3                     display settings: speed vector, track history
                       (seconds of radar plots), symbol size -- kept
Shift + left click     on a history dot: which radar site plotted it
                       (time, range / bearing from the site, Mode C)
Left click radar site  coverage rings of the site (RADAR SITE layer)
B                      flight strips / MOA timeline on-off (click a strip: select)
F                      centre the scope on the selected track
Clearance (selected own aircraft): HDG / ALT / SPD fields in the panel,
                         -/+ buttons or mouse wheel, PICK = click a point on
                         the scope for a heading, Enter = SEND, Esc = clear
Selected aircraft (own): H (or C) heading  A altitude(FL)  S speed (M85 / 450)  D direct MOA
                         L hold     O hand-off to weapons control
                         K accept hand-off   M reassign menu   R resume nav
F1                     help (controls, data sources); the desktop app shows it at its first start
"""

from __future__ import annotations

import argparse
import copy
import itertools
import json
import math
import os
import signal
import subprocess
import sys
import time as wallclock
from collections import deque
from dataclasses import dataclass
from typing import Callable

import pygame

from bus import default_bus, v1
from knowledge.location import Location
from knowledge.geodesy import distance_nm, initial_bearing_deg
from runtime.sim_event import EventKind
from scenario.sortie_plan import DIFFICULTIES, WAOSessionConfig, fmt_clock
from operations.adiz import adiz_name_at
from operations.data.korea_mcrc import wao_view
from ui.help_screen import HelpScreen
from ui.setup_screen import SetupScreen
from ui.plan_editor import PlanEditor
from operations.day_plan import DayPlan
from ui.strip_bay import BAY_H, StripBay
from ui.clearance import ClearanceComposer
from ui.command_window import CommandWindow
from knowledge.atmosphere import kt_to_mach
from ui import theme
from operations.data.korea_mcrc import transit_altitude
from traffic.providers import ATTRIBUTION
from traffic.reports import ADSB_SOURCE
from ui.chart_layers import LAYERS, ChartLayers
from knowledge.identity import IDENTITIES, identity
from ui.geodata import load_coastline, project_polygon
from ui.labels import LabelPlacer, place_text
from console import control
from console.control import ConsoleControl
from console.flight import ConsoleFlight, console_flight, moa_free_at, moa_reserved_by_other
from console.statics import ConsoleStatics
from console.picture import ConsolePicture
from console.sim_link import SimLink
from scenario.session_setup import SessionSetup
from sim.cli import add_session_arguments, host_from_args, use_dds
from sim.host import DRILL_IDS, SPEEDS, WAO_IDS, SimulatorHost
from ui.tracks import HistoryDot, PlotRef, TrackRenderer, flight_name
from ui.display_settings import HISTORY_SECONDS, DisplaySettings
from ui.radar_view import RadarView

DEFAULT_SIZE = (1600, 900)
TOP_BAR_H = 34
PANEL_W = 400
FPS = 30
REMOTE_WAIT_S = 5.0                        # headless: the longest wait for a simulator in another process
SETTLE_QUIET_S = 0.2                       # headless: reading on after its answers (a new session's messages)
REMOTE_START_S = 30.0                      # headless: the longest wait for a simulator to answer at all
TRAIL_SAMPLE_S = 4.0                       # history sampling without radar plots (IDEAL)
HISTORY_KEEP_S = max(HISTORY_SECONDS) + 2.0
DISPLAY_PANEL_W = 236
KOREAN_FONTS = "applesdgothicneo,malgungothic,nanumgothic,notosanscjkkr,notosanscjksc,unifont"


@dataclass
class Button:
    rect: pygame.Rect
    label: str
    action: Callable[[], None]
    enabled: bool = True
    active: bool = False


def _short_position(position: str | None) -> str:
    if not position:
        return "-"
    if position.startswith("WC-"):
        return "WC"
    if position.startswith("AREA-"):
        return "AREA"
    if position.startswith("APP-"):
        return "APP"
    return position


def fmt_time(seconds: float) -> str:
    seconds = max(0, int(seconds))
    return f"{seconds // 3600:01d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}"


def fmt_fl(altitude_ft: float | None) -> str:
    if altitude_ft is None:
        return "---"
    return f"{int(round(altitude_ft / 100.0)):03d}"


class ConsoleApp:
    def __init__(
        self,
        size=DEFAULT_SIZE,
        scenario_name: str = "WAO1",
        seed: int = 7,
        record: bool = True,
        ai_enabled: bool = False,
        traffic_mode: str = "SIM",
        replay_path: str | None = None,
        live_interval_s: float = 10.0,
        live_url: str | None = None,
        session: WAOSessionConfig | None = None,
        show_setup: bool = False,
        replay_session: str | None = None,
        scoring: bool = False,
        host: SimulatorHost | None = None,
        remote: bool = False,
        bus=None,
        first_run_help: bool = False,
    ) -> None:
        pygame.init()
        pygame.display.set_caption("MCRC WAO Training Console")
        self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
        self.clock = pygame.time.Clock()

        mono = "menlo,consolas,dejavusansmono,couriernew,monospace"
        self.font = pygame.font.SysFont(mono, 13)
        self.font_small = pygame.font.SysFont(mono, 11)
        self.font_big = pygame.font.SysFont(mono, 16, bold=True)
        self.font_tiny = pygame.font.SysFont(mono, 10)
        self._mono = mono
        self.display = DisplaySettings.load()
        self.show_display = False
        self.font_symbol = pygame.font.SysFont(mono, self.display.symbol_px, bold=True)
        # Hangul-capable fonts (setup screen)
        self.font_ko = pygame.font.SysFont(KOREAN_FONTS, 14)
        self.font_ko_small = pygame.font.SysFont(KOREAN_FONTS, 12)
        self.font_ko_big = pygame.font.SysFont(KOREAN_FONTS, 18, bold=True)
        self.tracks = TrackRenderer(self.font, self.font_small, self.font_symbol, self.display.symbol_px)
        # right-click popup (a flight's callsign) / right-drag state
        self.popup = None
        self._right = None

        # the simulator side (engine, scenario, civil traffic, AI WAO, recorder, replay, pacing):
        # the console steers it only with SimControl on the bus (sim.host, phase 0-4d2). It runs
        # in this process, pumped by the main loop (_drive), or (`remote`, 0-4d3) in a process
        # of its own (python -m sim) that the console joins on the bus (DDS).
        # a bus the console made for itself is closed with it (another process's simulator)
        self._own_bus = remote and bus is None
        self.child: subprocess.Popen | None = None      # the simulator a console started (--spawn-sim)
        if remote:
            host = None
            bus = bus if bus is not None else default_bus()
        elif host is None:
            config = session or WAOSessionConfig(seed=seed)
            if scenario_name in WAO_IDS:
                config.position = scenario_name
            # score and penalties: off until the score rules are settled (--scoring);
            # civil traffic: SIM (scripted), LIVE (adsb.lol), REPLAY (session log)
            host = SimulatorHost(
                default_bus(), SessionSetup(scenario=scenario_name, config=config, traffic=traffic_mode,
                                            ai=ai_enabled, seed=seed),
                record=record, scoring=scoring, replay_session=replay_session, replay_path=replay_path,
                live_interval_s=live_interval_s, live_url=live_url,
            )
        self.host = host
        if host is not None:
            bus = host.bus
        self.bus = bus
        # what the console draws: the core's bus messages only (phase 0-4b)
        self.picture = ConsolePicture(bus)
        # what the console sends: ControlInput on the bus (phase 0-4c)
        self.control = ConsoleControl(bus, self.picture, None)
        # training control and the instructor's screen: SimControl / SimStatus (phase 0-4d2)
        self.sim = SimLink(bus)
        self._sessions_seen = 0
        self._setup_cache: tuple[str, SessionSetup] | None = None

        self.view = RadarView(self._radar_rect(), range_nm=420.0)
        self.view.center_on(36.6, 126.0)
        self.coastline = load_coastline(self.view)
        self.layers = ChartLayers(self.view)
        self.selected_base: str | None = None

        self.running = True

        # the selected flight: its callsign (the console's key, phase 0-4b)
        self.selected: str | None = None
        self.commit_pick = False
        self.input_mode: str | None = None
        self.clearance = ClearanceComposer()
        self.command_window = CommandWindow(self)
        self.input_buffer = ""
        self.show_reassign = False
        self.message = ""
        self.message_until = 0.0

        self.buttons: list[Button] = []
        self.event_log: deque = deque(maxlen=16)
        # track history: system track number -> deque of HistoryDot (its positions at its plots)
        self.trails: dict = {}
        self._next_trail = 0.0
        self._next_trail_prune = 0.0
        # Shift+click on a history dot: (track number, HistoryDot)
        self.plot_info = None
        # radar site whose coverage is shown (click on the site)
        self.radar_site_selected: str | None = None
        self._radar_sites = None
        self._dragging = False
        self._drag_moved = False
        self._drag_last = (0, 0)
        self._last_click = None

        # day flight plan of all wings (edited before the session, the plan editor's)
        # the plan editor's own copy: its edits reach the simulator only with a load (SC_LOAD);
        # taken from the simulator's first SimSetup (_sync)
        self.day_plan: DayPlan | None = None
        self._plan_taken = False
        # the setup screen opens once the simulator has answered (its setup is the screen's start)
        self._setup_wanted = show_setup
        # the setup screen and the plan editor hold the simulator (a pause the console asked for)
        self._holding = False
        self._resume_after_hold = False
        self.bay = StripBay(self)
        # static data from the data files, named by the session on the bus (console.statics, 0-4d)
        self.statics = ConsoleStatics()
        self.moa_shapes: dict = {}
        self._sync()
        self.setup = SetupScreen(self)
        self.plan_editor = PlanEditor(self)
        # the help screen (F1); the desktop app shows it at its first start, over the setup screen
        self.help = HelpScreen(self)
        if first_run_help:
            self.help.open_first_time()
        self._open_setup_when_ready()

    # ------------------------------------------------------------------
    # Scenario / engine
    # ------------------------------------------------------------------

    def _radar_rect(self) -> pygame.Rect:
        width, height = self.screen.get_size()
        bay = getattr(self, "bay", None)
        bottom = BAY_H if bay is not None and bay.visible else 0
        return pygame.Rect(0, TOP_BAR_H, width - PANEL_W, height - TOP_BAR_H - bottom)

    def _bay_rect(self) -> pygame.Rect:
        width, height = self.screen.get_size()
        return pygame.Rect(0, height - BAY_H, width - PANEL_W, BAY_H)

    @property
    def position(self) -> str | None:
        """The trainee's position, from the session on the bus (SessionInfo)."""
        picture = getattr(self, "picture", None)
        return (picture.trainee_position or None) if picture is not None else None

    # -- the simulator's session, from its SimStatus (phase 0-4d2) --

    @property
    def scenario_name(self) -> str:
        status = self.sim.status
        return status.scenario if status is not None else ""

    @property
    def session_setup(self) -> SessionSetup:
        """The running session's setup as the simulator reports it (the setup screen's first values)."""
        text = self.sim.setup_json or ""
        if self._setup_cache is None or self._setup_cache[0] != text:
            self._setup_cache = (text, SessionSetup.from_json(text) if text else SessionSetup())
        return self._setup_cache[1]

    @property
    def session(self) -> WAOSessionConfig:
        return self.session_setup.config

    @property
    def traffic_mode(self) -> str:
        status = self.sim.status
        return status.traffic if status is not None else "SIM"

    @property
    def ai_enabled(self) -> bool:
        return self.sim.ai_enabled

    @property
    def replay(self) -> bool:
        """A recorded session is replayed: its commands come from the log."""
        return self.sim.replay

    @property
    def paused(self) -> bool:
        return self.sim.paused

    @property
    def speed_locked(self) -> bool:
        """Live traffic runs in real time only."""
        return self.sim.status is not None and self.sim.status.speed_locked

    @property
    def is_wao(self) -> bool:
        return self.scenario_name in WAO_IDS or self.scenario_name in ("WAO1-SCRIPT", *DRILL_IDS)

    @property
    def _live_feed(self) -> bool:
        """Civil traffic from an ADS-B feed (live or recorded)."""
        return self.sim.status is not None and self.sim.status.live_level != v1.LiveLevel.LIVE_NONE

    # -- reading the bus --

    def _sync(self) -> None:
        """
        Apply what arrived on the bus: the core's picture, the simulator's status and the
        instructor's picture; a new session resets the console's view of the old one.
        """

        self.picture.update()
        self.sim.update()
        for note in self.sim.take_refusals():
            self.flash(f"SIM: {note}"[:60])
        if not self.sim.ready or not self.sim.caught_up(self.picture.session_ns):
            # a console that joins first, or a load, may bring the session before the simulator's
            # status and setup: its session line and events wait for them (they stay in the picture)
            return
        if self.picture.sessions != self._sessions_seen:
            self._sessions_seen = self.picture.sessions
            self._on_session()
        elif self.statics.update(self.picture.session):
            self._project_moas()
        # the event line from the core's Event messages (0-4d), not the tick's own result
        for event in self.picture.take_events():
            self._log_event(event)
        if not self._plan_taken and self.sim.setup_json is not None:
            self._plan_taken = True
            self.day_plan = copy.deepcopy(self.session_setup.config.day_plan)
        self._collect_history()
        self._open_setup_when_ready()

    def _open_setup_when_ready(self) -> None:
        if self._setup_wanted and self.sim.ready and getattr(self, "setup", None) is not None:
            self._setup_wanted = False
            self.setup.open()

    def _project_moas(self) -> None:
        airspace = self.airspace
        self.moa_shapes = ({moa_id: project_polygon(self.view, moa.polygon) for moa_id, moa in airspace.moas.items()}
                           if airspace is not None else {})

    def _on_session(self) -> None:
        """A session started (its SessionInfo): the console starts over with its static data."""
        self.statics.update(self.picture.session)
        self._project_moas()
        self.selected_base = None
        self.tracks.reset()
        self.popup = None

        self.selected = None
        self.input_mode = None
        self.show_reassign = False
        self.event_log.clear()
        self.trails.clear()
        self._next_trail = 0.0
        self._next_trail_prune = 0.0
        self.plot_info = None
        self._radar_sites = None
        self.bay.invalidate()
        self.view.rect = self._radar_rect()
        self.fit_sector_view()
        self._log(0.0, self._session_line(), theme.TEXT_DIM)

    def _session_line(self) -> str:
        traffic = "" if not self.is_wao else f", traffic {self.traffic_mode}"
        setup = self.session_setup
        if self.scenario_name in WAO_IDS:
            cfg = setup.config
            seed = cfg.seed
            detail = f"{cfg.difficulty}, {fmt_clock(cfg.start_clock_s)}L, {cfg.duration_s / 60:.0f} min"
            # the trainee's sorties in the day plan on the bus (not the background ones)
            own = [p for p in self.picture.plans.values()
                   if p.category == v1.Category.CAT_MILITARY and not p.background]
            detail += f", {len(own)} formations / {sum(p.formation_size for p in own)} sorties planned"
        else:
            seed, detail = setup.seed, ""
        return f"Scenario {self.scenario_name} loaded (seed {seed}{traffic}{', ' + detail if detail else ''})"

    def sim_clock(self, sim_time: float) -> str:
        """
        Local time of a simulation time (sessions with a clock),
        otherwise T+h:mm:ss.
        """

        if not self.picture.has_clock:
            return fmt_time(sim_time)
        clock = int(self.picture.session.start_clock_s + sim_time) % 86400
        return f"{clock // 3600:02d}:{clock % 3600 // 60:02d}:{clock % 60:02d}"

    def fit_sector_view(self) -> None:
        """
        Scope range / centre on the trainee WAO's bases and MOAs.
        """

        airspace, position = self.airspace, self.position
        if airspace is None or position not in airspace.wao_positions:
            return
        lat, lon, width_nm, height_nm = wao_view(airspace, position)
        rect = self.view.rect
        aspect = rect.width / max(1, rect.height)
        self.view.set_range(max(width_nm, height_nm * aspect))
        self.view.center_on(lat, lon)

    def apply_setup(self, scenario: str, config: WAOSessionConfig, traffic_mode: str, ai: bool) -> None:
        """
        Start a session with the settings of the setup screen.
        """

        setup = SessionSetup(scenario=scenario, config=config, traffic=traffic_mode, ai=ai, seed=config.seed)
        self.sim.load(setup.to_json())

    def send(self, commands, objective=None, rationale=None, issuer=None) -> bool:
        """
        Send commands (bus v1.Command, by callsign) with the trainee's
        decision as one ControlInput (console.control, phase 0-4c); the
        core takes it at its next tick. False: nothing went (replay).
        """

        if self.replay:
            self.flash("REPLAY: commands come from the log")
            return False
        self.control.position = self.position
        try:
            return self.control.send(list(commands), objective, rationale, issuer) is not None
        except Exception as exc:  # noqa: BLE001 - a value outside the contract: say so, keep running
            self.flash(f"not sent: {exc}"[:60])
            return False

    # -- driving the simulator: in this process (pumped), or in its own (0-4d3) --

    def step(self) -> None:
        """
        Headless and tests: one tick of the simulator, also while paused (the SimControls sent
        so far first). A simulator in another process is paused and stepped (SC_STEP), and the
        console waits for the tick's picture.
        """
        self.sim.want_instructor(self.instructor or self.ai_enabled)
        if self.host is not None:
            self.host.poll(self._sync)
            if not self.host.step(self._sync):
                self._sync()
            return
        if not self.sim.paused:
            self.sim.pause()
        tick = self.picture.tick
        request = self.sim.step()
        if not self._await(lambda: self.sim.answered(request), REMOTE_START_S):
            raise TimeoutError("the simulator did not answer a step")
        self._await(lambda: self.picture.tick > tick or self.sim.finished or not self.sim.ready)

    def settle(self) -> None:
        """
        Headless and tests: carry out the SimControls sent so far, with no tick. A simulator in
        this process answers at once (SimStatus, a new SessionInfo); one in another process is
        waited for (its answers, then what follows them on the bus).
        """
        self.sim.want_instructor(self.instructor or self.ai_enabled)
        if self.host is not None:
            self.host.pump(0.0, on_tick=self._sync, advance=False)
            self._sync()
            return
        # a load can take a while; the link gives a request up on its own (no answer)
        if not self._await(lambda: not self.sim.pending, REMOTE_START_S):
            raise TimeoutError("the simulator did not answer")
        self._await(lambda: False, SETTLE_QUIET_S)

    def _await(self, done, timeout_s: float = REMOTE_WAIT_S) -> bool:
        """Read the bus until `done()` or the timeout (a simulator in another process)."""
        deadline = wallclock.monotonic() + timeout_s
        while True:
            self._check_child()
            self._sync()
            if done():
                return True
            if wallclock.monotonic() >= deadline:
                return False
            wallclock.sleep(0.005)

    def _check_child(self) -> None:
        """A simulator the console started that stopped (a bad option, a crash) ends the console."""
        if self.child is not None and self.child.poll() is not None:
            raise SystemExit(f"the simulator stopped (exit code {self.child.returncode})")

    def _drive(self, dt: float) -> None:
        """The main loop's frame: the simulator runs the ticks due, or (another process) what it sent is read."""
        self._check_child()
        self.sim.want_instructor(self.instructor or self.ai_enabled)
        self._hold(self.setup.visible or self.plan_editor.visible)
        if self.host is not None:
            self.host.pump(dt, on_tick=self._sync)
        self._sync()

    def _hold(self, overlay: bool) -> None:
        """
        The setup screen and the plan editor hold the simulator: a pause while one is open, and
        the run again when it closes, if it was running (a load from it runs anyway).
        """
        if overlay and not self._holding:
            self._holding = True
            # a simulator that has not answered yet is held too (it runs unless told otherwise)
            self._resume_after_hold = not self.sim.ready or not (self.sim.paused or self.sim.finished)
            if self._resume_after_hold:
                self.sim.pause()
        elif not overlay and self._holding:
            self._holding = False
            if self._resume_after_hold:
                self.sim.resume()

    def _collect_history(self) -> None:
        """
        Track history from the system tracks (console.picture): a dot at
        the track's position each time it got a new plot, with the radar
        site of that plot. A picture without plots (IDEAL) is sampled
        every TRAIL_SAMPLE_S.
        """

        picture = self.picture
        # every tick's tracks, also when several came at once (a simulator in another process)
        for now, tracks in picture.take_batches():
            self._history_of(now, tracks)
        now = picture.time_s
        if now >= self._next_trail_prune:
            self._next_trail_prune = now + 30.0
            for number in [n for n in self.trails if n not in picture.tracks]:
                del self.trails[number]

    def _history_of(self, now: float, tracks: list) -> None:
        sample = now >= self._next_trail
        if sample:
            self._next_trail = now + TRAIL_SAMPLE_S
        for track in tracks:
            if track.source == v1.TrackSource.TRACK_IDEAL.value:
                if not sample:
                    continue
            elif track.plot_age_s > 0.5:
                continue                 # no new plot this tick
            number = track.track_number
            trail = self.trails.get(number)
            if trail and trail[-1].time >= now - 1e-6:
                continue
            x, y = self.view.project(track.latitude, track.longitude)
            self._add_history(number, HistoryDot(now - track.plot_age_s, x, y, self._plot_ref(track)), now)

    def _plot_ref(self, track) -> PlotRef | None:
        """
        Radar site of the track's last plot (SensorStatus), with range and
        bearing from it. None when no site is known (IDEAL, single RADAR):
        the track's altitude there is not a Mode C reply.
        """

        status = self.picture.sensors.get((track.sac, track.sic)) if track.sac or track.sic else None
        if status is None:
            return None
        site = Location(status.lat_deg, status.lon_deg)
        target = Location(track.latitude, track.longitude)
        return PlotRef(status.code, distance_nm(site, target), initial_bearing_deg(site, target), track.altitude_ft)

    def _add_history(self, track_number, dot: HistoryDot, now: float) -> None:
        trail = self.trails.get(track_number)
        if trail is None:
            trail = self.trails[track_number] = deque()
        trail.append(dot)
        while trail and trail[0].time < now - HISTORY_KEEP_S:
            trail.popleft()

    @property
    def radar_sites(self) -> tuple:
        """Radar sites of the session's SensorStatus messages (the default list without a radar network)."""
        key = tuple(self.picture.sensors.values())
        if self._radar_sites is None or self._radar_sites[0] != key:
            self._radar_sites = (key, self.statics.radar_sites(self.picture.sensors))
        return self._radar_sites[1]

    def radar_site(self, code: str | None):
        return next((s for s in self.radar_sites if s.code == code), None) if code else None

    def show_plot_info_at(self, pos) -> bool:
        """Shift+click: details of the history dot under the cursor."""
        self.plot_info = self.tracks.dot_at(*pos)
        return self.plot_info is not None

    # ------------------------------------------------------------------
    # Event log
    # ------------------------------------------------------------------

    def radar_line(self, track) -> str:
        """The track's last plot: source and site, age, accuracy (console.picture); "" for an IDEAL picture."""
        if track is None or track.source == v1.TrackSource.TRACK_IDEAL.value:     # the batch carries the enum's value
            return ""
        source = {v1.TrackSource.TRACK_ADSB.value: "ADS-B", v1.TrackSource.TRACK_FUSED.value: "FUSED"}.get(
            track.source, "RADAR")
        code = self.picture.site_code(track.sac, track.sic) if track.sac or track.sic else None
        site = f" {code}" if code else ""
        return f"{source}{site} plot {track.plot_age_s:.0f}s ago  ±{track.sigma_nm:.2f}NM"

    @property
    def airspace(self):
        """Static airspace data (bases, MOAs, chart, ADIZ) from the data files, as the session names it (0-4d)."""
        return self.statics.airspace

    def runways(self) -> dict:
        """Each base's runway in use and wind, from the core's AerodromeState messages (console.statics)."""
        return {base_id: self.statics.runway(state) for base_id, state in self.picture.aerodromes.items()}

    def _log(self, time: float, text: str, color) -> None:
        self.event_log.append((time, text, color))

    def _log_event(self, event: v1.Event) -> None:
        """One line of the event log from an Event message of the bus (0-4d)."""
        kind = event.kind
        if not kind or kind == EventKind.LIVE_TRAFFIC_SNAPSHOT:
            return
        if event.source == ADSB_SOURCE:
            return
        d = json.loads(event.data_json or "{}")
        t = event.stamp.time_s
        if kind == EventKind.DECISION_MADE:
            if str(event.source or "").startswith("RuleBasedWAO"):
                conf = d.get("confidence")
                self._log(t, f"AI > {d.get('callsign')} {d.get('objective')}: {d.get('rationale')}"
                          + (f" ({conf:.0%})" if conf is not None and conf < 1 else ""), theme.OFFERED_OUT)
            return
        if kind == EventKind.COMMAND_EXECUTED:
            if d.get("command") in ("AcceptHandoffCommand", "OfferHandoffCommand", "ReassignMOACommand",
                                    "CommitCommand", "CancelCommitCommand"):
                return      # shown as their own events
            if d.get("origin") == "RuleBasedWAO" and d.get("decision"):
                return      # shown as its decision
            if d.get("origin") == "HUMAN" and d.get("command") in (
                    "HeadingCommand", "AltitudeCommand", "SpeedCommand", "ResumeCruiseCommand"):
                return      # shown as the R/T line of the clearance
            params = " ".join(
                f"{k}={v['identifier'] if isinstance(v, dict) and 'identifier' in v else v}"
                for k, v in d.get("params", {}).items() if v is not None
            )
            who = "AI" if d.get("origin") == "RuleBasedWAO" else ("ME" if d.get("origin") == "HUMAN" else "")
            self._log(t, f"{who} {d.get('callsign')} {d.get('command', '').replace('Command', '')} {params}", theme.TEXT_DIM)
        elif kind == EventKind.COMMAND_REJECTED:
            self._log(t, f"REJECT {d.get('callsign')} {d.get('command')}: {d.get('error')}", theme.LOS)
        elif kind == EventKind.HANDOFF_OFFERED:
            color = theme.PENDING if d.get("to_position") == self.position else theme.TEXT
            self._log(t, f"HO {d.get('callsign')} {d.get('from_position')} -> {d.get('to_position')}", color)
        elif kind == EventKind.HANDOFF_ACCEPTED:
            self._log(t, f"HO OK {d.get('callsign')} -> {d.get('to_position')} ({d.get('delay_s')}s)", theme.OWN)
        elif kind == EventKind.MOA_DELAY_REPORTED:
            self._log(t, f"DELAY {d.get('moa')} {d.get('occupant')} until {self.sim_clock(d.get('new_release_time') or 0)}", theme.ALERT)
        elif kind == EventKind.MOA_REASSIGNED:
            self._log(t, f"REASSIGN {d.get('callsign')} {d.get('from_moa')} -> {d.get('to_moa')}", theme.ALERT)
        elif kind == EventKind.MOA_RELEASED:
            self._log(t, f"{d.get('moa')} released by {d.get('callsign')}", theme.MOA_FREE)
        elif kind == EventKind.MISSION_STARTED:
            self._log(t, f"{d.get('callsign')} mission in {d.get('moa')}", theme.WEAPONS)
        elif kind == EventKind.LOSS_OF_SEPARATION:
            self._log(t, f"LOS {' / '.join(d.get('callsigns', []))} {d.get('horizontal_nm')}NM {d.get('vertical_ft')}ft", theme.LOS)
        elif kind == EventKind.CONFLICT_PREDICTED:
            self._log(t, f"STCA {' / '.join(d.get('callsigns', []))} in {d.get('time_to_los_s')}s", theme.ALERT)
        elif kind == EventKind.AIRCRAFT_SPAWNED:
            rwy = f" RWY {d['runway']}" if d.get("runway") else ""
            self._log(t, f"{d.get('callsign')} airborne {d.get('base') or ''}{rwy}", theme.TEXT_DIM)
        elif kind == EventKind.TRACK_IDENTITY_CHANGED:
            if d.get("identity") in ("I", "A") and self._military(d.get("callsign")):
                return      # shown as the CDCM event
            why = f" ({d['adiz'] or 'no ADIZ'})" if d.get("automatic") else ""
            self._log(t, f"ID {d.get('callsign')} {d.get('previous')} -> {d.get('identity')}{why}", identity(d.get('identity')).color)
        elif kind == EventKind.CDCM:
            mark = "" if d.get("correct") or d.get("responsible") != self.position else f" (expected {d.get('expected')})"
            self._log(t, f"CDCM {d.get('callsign')} {d.get('code')} by {event.source}{mark}", identity(d.get('code')).color)
        elif kind == EventKind.CDCM_OVERDUE:
            self._log(t, f"CDCM OVERDUE {d.get('callsign')} ({d.get('elapsed_s'):.0f}s after airborne)", theme.ALERT)
        elif kind == EventKind.COMMIT_ASSIGNED:
            self._log(t, f"COMMIT {d.get('callsign')} > {d.get('target_callsign')} ({d.get('target_identity')})", theme.COMMIT)
        elif kind == EventKind.COMMIT_CANCELLED:
            self._log(t, f"COMMIT CNX {d.get('callsign')} > {d.get('target_callsign')} ({d.get('reason')})", theme.TEXT)
        elif kind == EventKind.ACTIVE_RUNWAY_CHANGED:
            self._log(t, f"{d.get('base')} RWY {d.get('previous')} -> {d.get('active')} ({d.get('source') or event.source}, {d.get('wind')})", theme.RUNWAY_ACTIVE)

    def flash(self, text: str) -> None:
        self.message = text
        self.message_until = wallclock.time() + 4.0

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self, max_seconds: float | None = None, screenshot: str | None = None) -> None:
        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            self._handle_events()
            self._drive(dt)
            self._draw()
            pygame.display.flip()

        self.close()
        pygame.quit()

    def close(self) -> None:
        """
        Stop a simulator in this process (its recorder and civil-traffic feed) when the console
        closes; one in its own process runs on (another console may join it), let go if the
        setup screen or plan editor held it.
        """
        if self.host is not None:
            self.host.close()
            return
        if self._holding and self._resume_after_hold and self.sim.ready:
            self._holding = False
            request = self.sim.resume()
            self._await(lambda: self.sim.answered(request), 2.0)
        self.picture.close()
        self.sim.close()
        if self._own_bus:
            self.bus.close()

    def run_headless(self, sim_seconds: int, screenshot: str) -> None:
        for _ in range(sim_seconds):
            self.step()
        self._draw()
        pygame.image.save(self.screen, screenshot)
        self.close()

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def _handle_events(self) -> None:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
            elif event.type == pygame.VIDEORESIZE:
                self.screen = pygame.display.set_mode((event.w, event.h), pygame.RESIZABLE)
                self.view.rect = self._radar_rect()
            elif self.help.visible and event.type == pygame.KEYDOWN:
                self.help.key(event)
            elif self.help.visible and event.type in (pygame.MOUSEWHEEL, pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
                continue
            elif self.plan_editor.visible and event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F1:
                    self.help.open()
                else:
                    self.plan_editor.key(event)
            elif self.plan_editor.visible and event.type == pygame.MOUSEWHEEL:
                self.plan_editor.wheel(event.y)
            elif self.plan_editor.visible and event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
                continue
            elif self.setup.visible and event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F2:
                    self.setup.close()
                elif event.key == pygame.K_F1:
                    self.help.open()
                else:
                    self.setup.key(event)
            elif self.setup.visible and event.type in (pygame.MOUSEWHEEL, pygame.MOUSEMOTION, pygame.MOUSEBUTTONUP):
                continue
            elif event.type == pygame.MOUSEWHEEL and self.command_window.wheel(pygame.mouse.get_pos(), event.y):
                pass
            elif event.type == pygame.MOUSEWHEEL and self.bay.contains(pygame.mouse.get_pos()):
                self.bay.wheel(pygame.mouse.get_pos(), event.y)
            elif event.type == pygame.MOUSEWHEEL:
                mx, my = pygame.mouse.get_pos()
                if self.view.contains_screen(mx, my):
                    self.view.zoom_at(mx, my, 1.15 ** event.y)
            elif event.type == pygame.MOUSEBUTTONDOWN:
                self._mouse_down(event)
            elif event.type == pygame.MOUSEBUTTONUP:
                self._mouse_up(event)
            elif event.type == pygame.MOUSEMOTION:
                self._mouse_motion(event)
            elif event.type == pygame.KEYDOWN:
                self._key(event)

    def _mouse_down(self, event) -> None:
        if event.button in (4, 5):
            return
        if event.button == 1:
            for button in reversed(self.buttons):
                if button.rect.collidepoint(event.pos):
                    if button.enabled:
                        button.action()
                    return
        if self.help.visible:
            return
        if self.plan_editor.visible:
            if event.button == 1:
                self.plan_editor.click(event.pos)
            return
        if self.setup.visible:
            return
        if self.show_display and self._display_rect().collidepoint(event.pos):
            return
        if self.bay.contains(event.pos):
            if event.button == 1:
                self.bay.click(event.pos)
            return
        window = self.command_window
        if window.picking and event.button == 1 and self.view.contains_screen(*event.pos) \
                and not window.contains(event.pos):
            window.pick_at(*self.view.screen_to_latlon(*event.pos))
            return
        if window.mouse_down(event.pos, event.button):
            return
        if self.clearance.picking and event.button == 1 and self.view.contains_screen(*event.pos):
            aircraft = self._selected()
            if aircraft is not None and aircraft.state is not None:
                lat, lon = self.view.screen_to_latlon(*event.pos)
                self.clearance.pick(aircraft, lat, lon, origin=aircraft.state.location)
            return
        if not self.view.contains_screen(*event.pos):
            return
        if event.button == 1 and pygame.key.get_mods() & pygame.KMOD_SHIFT:
            if self.show_plot_info_at(event.pos):
                return
        if event.button == 3:
            # right-drag / right-click on a track: keyed by its system track number
            block = self.tracks.block_at(*event.pos)
            symbol = self.tracks.symbol_at(*event.pos)
            if block is not None and symbol is None:
                rect = self.tracks.layouts[block].block_rect
                self._right = ("label", block, (event.pos[0] - rect.x, event.pos[1] - rect.y), event.pos, False)
                return
            if symbol is not None:
                self._right = ("symbol", symbol, None, event.pos, False)
                return
        self._dragging = True
        self._drag_moved = False
        self._drag_last = event.pos
        self._last_click = (event.button, event.pos)

    def _mouse_motion(self, event) -> None:
        if self.command_window.mouse_motion(event.pos):
            return
        if self._right is not None:
            kind, number, grab, start, moved = self._right
            if math.hypot(event.pos[0] - start[0], event.pos[1] - start[1]) > 3:
                moved = True
            if kind == "label" and moved:
                layout = self.tracks.layouts.get(number)
                if layout is not None:
                    topleft = (event.pos[0] - grab[0], event.pos[1] - grab[1])
                    self.tracks.set_manual_offset(number, topleft, layout.pos)
            self._right = (kind, number, grab, start, moved)
            return
        if self._dragging:
            dx = event.pos[0] - self._drag_last[0]
            dy = event.pos[1] - self._drag_last[1]
            if abs(dx) + abs(dy) > 0:
                self._drag_moved = True
                self.view.pan_pixels(dx, dy)
            self._drag_last = event.pos

    def _mouse_up(self, event) -> None:
        if self.command_window.mouse_up():
            return
        if self._right is not None and event.button == 3:
            kind, number, _grab, _start, moved = self._right
            self._right = None
            if kind == "symbol" and not moved:
                self.popup = self._callsign_at_track(number)
            elif kind == "label" and not moved:
                # right-click on a data block: back to automatic placement
                self.tracks.clear_manual_offset(number)
            return
        if not self._dragging:
            return
        self._dragging = False
        if event.button == 1 and not self._drag_moved:
            self.popup = None
            self.plot_info = None
            if self.commit_pick:
                self.cmd_commit(self._callsign_at(*event.pos))
                return
            self._select_at(*event.pos)

    def _callsign_at_track(self, track_number) -> str | None:
        """The flight of a system track (its correlated callsign), None when uncorrelated."""
        track = self.picture.tracks.get(track_number) if track_number is not None else None
        return (track.callsign or None) if track is not None else None

    def _callsign_at(self, px: float, py: float) -> str | None:
        number = self.tracks.symbol_at(px, py)
        if number is None:
            number = self.tracks.block_at(px, py)
        return self._callsign_at_track(number)

    def _select_at(self, px: float, py: float) -> None:
        number = self.tracks.symbol_at(px, py)
        if number is None:
            number = self.tracks.block_at(px, py)
        self.selected = self._callsign_at_track(number)
        best = number
        self.commit_pick = False
        self.input_mode = None
        self.show_reassign = False
        self.selected_base = None
        if best is None and self.layers.enabled.get("RADAR"):
            site = self.radar_site_at(px, py)
            if site is not None:
                # click a radar site: its coverage on / off
                self.radar_site_selected = None if self.radar_site_selected == site.code else site.code
                return
        if best is None and self.airspace is not None:
            for base in self.airspace.bases.values():
                bx, by = self.view.to_screen(base.location.latitude, base.location.longitude)
                if math.hypot(bx - px, by - py) < 14.0:
                    self.selected_base = base.identifier
                    break

    def radar_site_at(self, px: float, py: float):
        best, best_d = None, 10.0
        for site in self.radar_sites:
            sx, sy = self.view.to_screen(site.latitude, site.longitude)
            d = math.hypot(sx - px, sy - py)
            if d < best_d:
                best, best_d = site, d
        return best

    def _key(self, event) -> None:
        if event.key == pygame.K_ESCAPE and self.commit_pick:
            self.commit_pick = False
            return
        if event.key == pygame.K_ESCAPE and self.plot_info is not None:
            self.plot_info = None
            return
        if self.command_window.handle_key(event):
            return
        if self.input_mode is not None:
            if event.key == pygame.K_RETURN or event.key == pygame.K_KP_ENTER:
                self._submit_input()
            elif event.key == pygame.K_ESCAPE:
                self.input_mode = None
            elif event.key == pygame.K_BACKSPACE:
                self.input_buffer = self.input_buffer[:-1]
            elif event.unicode and (event.unicode.isdigit() or event.unicode.upper() in "LRM."):
                self.input_buffer += event.unicode.upper()
            return
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and self.clearance.pending:
            self.send_clearance()
            return
        if event.key == pygame.K_ESCAPE and self.commit_pick:
            self.commit_pick = False
            return
        if event.key == pygame.K_ESCAPE and (self.clearance.pending or self.clearance.picking):
            self.clearance.clear()
            return

        key = event.key
        pan = self.view.rect.width * 0.1
        if key == pygame.K_SPACE:
            self.toggle_pause()
        elif key == pygame.K_n and self.paused:
            self.sim.step()
        elif key == pygame.K_COMMA:
            self.change_speed(-1)
        elif key == pygame.K_PERIOD:
            self.change_speed(1)
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.view.zoom_at(*self.view.rect.center, 1.25)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.view.zoom_at(*self.view.rect.center, 0.8)
        elif key == pygame.K_HOME:
            self.view.set_range(1100.0)
            self.view.center_on(35.6, 128.5)
        elif key == pygame.K_w:
            self.fit_sector_view()
        elif key == pygame.K_b:
            self.bay.toggle()
        elif key == pygame.K_F1:
            self.help.open()
        elif key == pygame.K_F2:
            self.setup.open()
        elif key == pygame.K_F3:
            self.show_display = not self.show_display
        elif key == pygame.K_LEFT:
            self.view.pan_pixels(pan, 0)
        elif key == pygame.K_RIGHT:
            self.view.pan_pixels(-pan, 0)
        elif key == pygame.K_UP:
            self.view.pan_pixels(0, pan)
        elif key == pygame.K_DOWN:
            self.view.pan_pixels(0, -pan)
        elif key == pygame.K_i:
            self.toggle_ai()
        elif event.unicode and event.unicode.isdigit() and self.layers.key_for_digit(event.unicode):
            self.layers.toggle(self.layers.key_for_digit(event.unicode))
        elif key == pygame.K_f:
            self.center_on_selected()
        elif key == pygame.K_v:
            self.display.cycle_vector()
            self.display_changed()
            self.flash(f"SPEED VECTOR {self.display.vector_label()}")
        elif key == pygame.K_ESCAPE:
            self.selected = None
            self.show_reassign = False
            self.popup = None
        elif key == pygame.K_t:
            self.layers.toggle("LABELS")
        elif self.selected is not None:
            shortcuts = {
                pygame.K_c: lambda: self.command_window.open(0),
                pygame.K_h: lambda: self.command_window.open(0),
                pygame.K_a: lambda: self.command_window.open(1),
                pygame.K_s: lambda: self.command_window.open(2),
                pygame.K_d: self.cmd_direct_moa,
                pygame.K_l: self.cmd_hold,
                pygame.K_o: self.cmd_offer_handoff,
                pygame.K_k: self.cmd_accept,
                pygame.K_m: self.toggle_reassign,
                pygame.K_r: self.cmd_resume,
            }
            action = shortcuts.get(key)
            if action:
                action()

    # ------------------------------------------------------------------
    # Commands
    # ------------------------------------------------------------------

    def truth_route(self, callsign: str | None) -> v1.TruthRoute | None:
        """Instructor only: a flight's own route or holding fix in the simulator (InstructorPicture)."""
        picture = self.sim.instructor
        if not callsign or picture is None:
            return None
        return next((route for route in picture.routes if route.callsign == callsign), None)

    def ai_note(self, callsign: str | None) -> str | None:
        """The AI WAO's last reason for a flight (the simulator's, while the AI is on)."""
        picture = self.sim.instructor
        if not callsign or picture is None or not self.ai_enabled:
            return None
        return next((note.rationale for note in picture.ai_notes if note.callsign == callsign), None)

    def _military(self, callsign: str | None) -> bool:
        """A military flight of the picture (its strip, or a sortie of the day plan)."""
        if not callsign:
            return False
        strip, plan = self.picture.strip_of(callsign), self.picture.plan_of(callsign)
        if strip is not None:
            return strip.category == v1.Category.CAT_MILITARY
        return plan is not None and plan.category == v1.Category.CAT_MILITARY

    def flight(self, callsign: str | None) -> ConsoleFlight | None:
        """A flight of the picture: its strip and system track (console.flight)."""
        return console_flight(self.picture, callsign)

    def _selected(self) -> ConsoleFlight | None:
        return self.flight(self.selected)

    def _issuer(self) -> str | None:
        return self.position

    def _start_input(self, mode: str) -> None:
        self.input_mode = mode
        self.input_buffer = ""
        self.show_reassign = False

    def _submit_input(self) -> None:
        """
        Typed field (H / A / S) -> clearance composer, then SEND the
        whole pending clearance.
        """

        aircraft = self._selected()
        mode, text = self.input_mode, self.input_buffer
        self.input_mode = None
        if aircraft is None or not text:
            return
        if aircraft.state is None:
            self.flash("no radar contact")
            return
        self.clearance.bind(aircraft)
        if not self.clearance.apply_text(aircraft, mode, text):
            self.flash("invalid value")
            return
        self.send_clearance()

    def send_clearance(self) -> None:
        """
        Issue the pending heading / altitude / speed as one
        transmission (logged with its R/T phraseology).
        """

        aircraft = self._selected()
        composer = self.clearance
        if aircraft is None or not composer.pending:
            return
        if aircraft.state is None:          # the track was lost: nothing to vector from
            composer.clear()
            self.flash("no radar contact")
            return
        composer.bind(aircraft)
        text = composer.phraseology(aircraft)
        commands = composer.commands(aircraft)
        if not self.send(commands, objective=composer.intent, rationale=text):
            return
        if self.sim.status is not None and self.sim.status.recording:
            # the R/T phraseology for the session log (the simulator's recorder)
            self.sim.note("CLEARANCE", json.dumps({
                "callsign": aircraft.callsign, "issuer": self._issuer(), "text": text,
                "commands": [control.NAMES[c.body.discriminator] + "Command" for c in commands],
            }))
        self._log(self.picture.time_s, f"ME {text}", theme.OWN)
        composer.clear()

    def _assigned_moa(self, flight):
        """The flight's assigned MOA (its strip) in the static airspace."""
        airspace = self.airspace
        if airspace is None or flight is None or not flight.info.assigned_moa:
            return None
        return airspace.moas.get(flight.info.assigned_moa)

    def cmd_cdcm(self, code: str) -> None:
        """CDCM: mission symbol I (divert-capable) / A (RTB on endurance)."""
        aircraft = self._selected()
        if aircraft is None:
            return
        self.send([control.set_identity(aircraft.callsign, code)], issuer=self._issuer() or "MCRC")

    def toggle_commit_pick(self) -> None:
        self.commit_pick = not self.commit_pick
        if self.commit_pick:
            self.flash("COMMIT: click the target track")

    def cmd_commit(self, target) -> None:
        """Commit the selected flight against a target flight (its callsign)."""
        aircraft = self._selected()
        self.commit_pick = False
        # a flight the core publishes (its strip), not any callsign
        if aircraft is None or not target or self.picture.strip_of(target) is None or target == aircraft.callsign:
            return
        self.send([control.commit(aircraft.callsign, target)], issuer=self._issuer() or "MCRC")

    def cmd_cancel_commit(self) -> None:
        aircraft = self._selected()
        if aircraft is None:
            return
        self.send([control.cancel_commit(aircraft.callsign)], issuer=self._issuer() or "MCRC")

    def cmd_accept(self) -> None:
        aircraft = self._selected()
        if aircraft:
            self.send([control.accept_handoff(aircraft.callsign)])

    def _transit_destination(self, flight):
        """A transit sortie's destination airfield (its strip) in the static airspace."""
        airspace = self.airspace
        if airspace is None or flight is None or flight.info.sortie_kind != "TRANSIT":
            return None
        return airspace.bases.get(flight.info.destination_base) if flight.info.destination_base else None

    def cmd_direct_moa(self) -> None:
        aircraft = self._selected()
        destination = self._transit_destination(aircraft) if aircraft else None
        if destination is not None:
            from knowledge.waypoint import Waypoint

            fix = Waypoint(identifier=destination.icao or destination.identifier, location=destination.location)
            self.send([control.direct_to(aircraft.callsign, fix)])
            return
        moa = self._assigned_moa(aircraft) if aircraft else None
        if moa is None:
            self.flash("no assigned MOA")
            return
        self.send([control.direct_to(aircraft.callsign, moa.entry)])

    def cmd_hold(self) -> None:
        aircraft = self._selected()
        moa = self._assigned_moa(aircraft) if aircraft else None
        if moa is None:
            self.flash("no assigned MOA")
            return
        self.send([control.hold(
            aircraft.callsign, moa.holding_fix,
            inbound_course_deg=round(initial_bearing_deg(moa.holding_fix.location, moa.entry.location), 1),
            speed_kt=300.0,
        )])

    def cmd_offer_handoff(self) -> None:
        """
        Hand off to the next position: the MOA's weapons controller,
        the test area, or (transit) the next WAO / the approach.
        """

        aircraft = self._selected()
        target = aircraft.info.next_position if aircraft is not None else None
        if target is None:
            self.flash("no next position")
            return
        self.send([control.offer_handoff(aircraft.callsign, target)])

    def cmd_resume(self) -> None:
        aircraft = self._selected()
        if aircraft:
            self.send([control.resume_navigation(aircraft.callsign)])

    def cmd_reassign(self, moa_id: str) -> None:
        aircraft = self._selected()
        airspace = self.airspace
        if aircraft is None or airspace is None:
            return
        moa = airspace.moas[moa_id]
        callsign = aircraft.callsign
        # one decision, three commands (one ControlInput)
        self.send([
            control.reassign_moa(callsign, moa_id, reason="trainee decision"),
            control.direct_to(callsign, moa.entry),
            control.altitude(callsign, transit_altitude(moa)),
        ])
        self.show_reassign = False

    def center_on_selected(self) -> None:
        track = self.picture.track_of(self.selected) if self.selected else None
        if track is not None:
            self.view.center_on(track.latitude, track.longitude)

    def toggle_reassign(self) -> None:
        self.show_reassign = not self.show_reassign
        self.input_mode = None

    def toggle_pause(self) -> None:
        if self.paused:
            self.sim.resume()
        else:
            self.sim.pause()

    def change_speed(self, delta: int) -> None:
        """One speed step up or down (live traffic: real time only)."""
        if self.speed_locked:
            return
        index = SPEEDS.index(self.sim.speed) if self.sim.speed in SPEEDS else 0
        speed = SPEEDS[max(0, min(len(SPEEDS) - 1, index + delta))]
        if speed != self.sim.speed:
            self.sim.set_speed(speed)

    def toggle_ai(self) -> None:
        status = self.sim.status
        if status is None or not status.ai_available:
            return
        enabled = not self.sim.ai_enabled
        self.sim.set_ai(enabled)
        self._log(self.picture.time_s, f"AI WAO {'ON' if enabled else 'OFF'}", theme.OFFERED_OUT)

    def toggle_live_traffic(self) -> None:
        """
        SIM <-> LIVE civil traffic (the simulator loads the scenario again).
        """

        traffic = "SIM" if self.traffic_mode != "SIM" else "LIVE"
        self.sim.set_traffic(traffic)
        self.flash(f"civil traffic: {traffic}")

    def reset(self) -> None:
        self.sim.reset()

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------

    def _text(self, text, pos, color=theme.TEXT, font=None, anchor="topleft"):
        surface = (font or self.font).render(str(text), True, color)
        rect = surface.get_rect(**{anchor: pos})
        self.screen.blit(surface, rect)
        return rect

    def _draw(self) -> None:
        self.view.rect = self._radar_rect()
        self.buttons = []
        if self.plan_editor.visible:
            self.plan_editor.draw()
            if self.help.visible:
                self.buttons = []
                self.help.draw()
            return
        self.screen.fill(theme.BACKGROUND)
        self.screen.fill(theme.RADAR_BG, self.view.rect)

        placer = LabelPlacer(self.view.rect.inflate(-2, -2))
        # fixed scope furniture first
        rect = self.view.rect
        placer.reserve(pygame.Rect(rect.right - 108, rect.y + 4, 104, 21 * (len(LAYERS) + 1) + 6))
        if self.show_display:
            placer.reserve(self._display_rect().inflate(8, 8))
        placer.reserve(pygame.Rect(rect.x, rect.bottom - 72, 320, 72))
        placer.reserve(pygame.Rect(rect.right - 300, rect.bottom - 40, 300, 40))
        # tracks claim their space before any chart label
        self.tracks.layout(
            self, placer, self.display.vector_minutes,
            trails=self.trails, history_s=self.display.history_s,
        )

        self.screen.set_clip(self.view.rect)
        if self.layers.enabled["GRID"]:
            self._draw_grid()
        if self.layers.enabled["COAST"]:
            self._draw_coastline()
        self.layers.draw_background(self, placer)
        self._draw_airspace(placer)
        self.layers.draw_runways(self, placer)
        if self.layers.enabled.get("RADAR"):
            highlight = self.plot_info[1].site if self.plot_info is not None else None
            self.layers.draw_radar_sites(self, placer, self.radar_sites, self.radar_site(self.radar_site_selected), highlight)
        self.tracks.draw_trails(self, self.trails, seconds=self.display.history_s, radius=self.display.dot_radius)
        if self.instructor:
            self._draw_routes()
            self.tracks.draw_truth_lines(self, self.truth_conflicts())
        self.tracks.draw_alert_lines(self)
        self.tracks.draw_commit_lines(self)
        self.tracks.draw(self)
        self._draw_plot_line()
        self._draw_clearance_preview()
        self._draw_scale()
        self.screen.set_clip(None)
        self._draw_layer_buttons()
        if self.show_display:
            self._draw_display_panel()
        self._draw_popup()
        self._draw_plot_info()
        self.command_window.draw()
        if self.bay.visible:
            self.bay.draw(self._bay_rect())

        self._draw_top_bar()
        self._draw_panel()
        if self.setup.visible:
            self.buttons = []
            self.setup.draw()
        if self.help.visible:
            self.buttons = []
            self.help.draw()

    def _draw_grid(self) -> None:
        r = self.view.range_nm
        step = 5.0 if r > 900 else 2.0 if r > 400 else 1.0 if r > 150 else 0.5 if r > 60 else 1.0 / 6.0
        lat0, lat1, lon0, lon1 = 28.0, 44.0, 118.0, 136.0
        lat = math.floor(lat0 / step) * step
        while lat <= lat1:
            points = []
            lon = lon0
            while lon <= lon1:
                points.append(self.view.to_screen(lat, lon))
                lon += max(step / 4.0, 0.25)
            if len(points) > 1:
                pygame.draw.lines(self.screen, theme.GRID, False, points, 1)
            lat += step
        lon = math.floor(lon0 / step) * step
        while lon <= lon1:
            points = []
            lat = lat0
            while lat <= lat1:
                points.append(self.view.to_screen(lat, lon))
                lat += max(step / 4.0, 0.25)
            if len(points) > 1:
                pygame.draw.lines(self.screen, theme.GRID, False, points, 1)
            lon += step

    def _draw_polyline(self, polyline, color, width=1, closed=False) -> None:
        to_screen = self.view.nm_to_screen
        points = [to_screen(x, y) for x, y in polyline.points]
        if len(points) > 1:
            pygame.draw.lines(self.screen, color, closed, points, width)

    def _draw_coastline(self) -> None:
        bounds = self.view.visible_bounds(5.0)
        for polyline in self.coastline:
            if polyline.visible(bounds):
                self._draw_polyline(polyline, theme.COAST)

    def _draw_airspace(self, placer: LabelPlacer) -> None:
        airspace = self.airspace
        if airspace is None:
            return
        bounds = self.view.visible_bounds(5.0)
        show_labels = self.layers.enabled["LABELS"] and self.view.range_nm <= 900

        # MOA state from the core's board messages (MoaState); shapes and fixes are static airspace data
        moas = self.picture.moas
        now = self.picture.time_s
        overlay = pygame.Surface(self.screen.get_size(), pygame.SRCALPHA)
        for moa_id, shape in self.moa_shapes.items():
            if not shape.visible(bounds):
                continue
            moa = airspace.moas[moa_id]
            status = moas.get(moa_id)
            if status is None:
                color = theme.MOA_INACTIVE
            elif not status.active:
                color = theme.MOA_INACTIVE
            elif status.occupant:
                color = theme.MOA_BUSY
            elif status.reserved_by:
                color = theme.MOA_RESERVED
            else:
                color = theme.MOA_FREE
            points = [self.view.nm_to_screen(x, y) for x, y in shape.points]
            pygame.draw.polygon(overlay, (*color, 34), points)
            pygame.draw.lines(self.screen, color, True, points, 2)
            if show_labels and status is not None:
                cx, cy = self.view.to_screen(moa.center.latitude, moa.center.longitude)
                cy += 22
                if status.occupant:
                    release = status.expected_release_s
                    remaining = "" if release is None else f" {fmt_time(release - now)}"
                    place_text(self, placer, f"{status.occupant}{remaining}", (cx, cy + 15), color, self.font_tiny, "center")
                elif status.reserved_by:
                    place_text(self, placer, "RSV " + ",".join(status.reserved_by), (cx, cy + 15), color, self.font_tiny, "center")
            if self.view.range_nm <= 150:
                for fix in (moa.entry, moa.holding_fix):
                    fx, fy = self.view.to_screen(fix.location.latitude, fix.location.longitude)
                    pygame.draw.polygon(self.screen, theme.FIX, [(fx, fy - 3), (fx - 3, fy + 2), (fx + 3, fy + 2)], 1)
                    if self.layers.enabled["LABELS"]:
                        place_text(self, placer, fix.identifier, (fx + 4, fy - 2), theme.FIX, self.font_tiny)
        self.screen.blit(overlay, (0, 0))

        for base in airspace.bases.values():
            bx, by = self.view.to_screen(base.location.latitude, base.location.longitude)
            if not self.view.contains_screen(bx, by):
                continue
            mine = base.wao_position == self.position
            color = theme.TEXT if mine else theme.BASE
            if base.identifier == self.selected_base:
                pygame.draw.circle(self.screen, theme.SELECT, (int(bx), int(by)), 9, 1)
            pygame.draw.rect(self.screen, color, pygame.Rect(bx - 2, by - 2, 5, 5), 1)

    def _draw_dashed(self, points_nm, color) -> None:
        points = [self.view.nm_to_screen(x, y) for x, y in points_nm]
        for (x1, y1), (x2, y2) in zip(points, points[1:]):
            length = math.hypot(x2 - x1, y2 - y1)
            if length < 1:
                continue
            dashes = int(length / 10)
            for i in range(0, max(dashes, 1), 2):
                a = i / max(dashes, 1)
                b = min(1.0, (i + 1) / max(dashes, 1))
                pygame.draw.line(
                    self.screen, color,
                    (x1 + (x2 - x1) * a, y1 + (y2 - y1) * a),
                    (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b), 1,
                )

    @property
    def instructor(self) -> bool:
        """Instructor overlay (layer INSTR): the simulator's ground truth over the console picture."""
        return self.layers.enabled.get("INSTR", False)

    def truth_conflicts(self) -> list[tuple[str, str]]:
        """Instructor: pairs (callsigns) in loss of separation in the ground truth (T17)."""
        picture = self.sim.instructor
        return [(pair.first, pair.second) for pair in picture.los] if picture is not None else []

    def _draw_routes(self) -> None:
        """Instructor: the selected aircraft's own route or holding fix (the simulator's navigation)."""
        route = self.truth_route(self.selected)
        if route is None:
            return
        points = [self.view.to_screen(lat, lon) for lat, lon in zip(route.lat_deg, route.lon_deg)]
        for previous, end in itertools.pairwise(points):
            pygame.draw.line(self.screen, theme.OFFERED_OUT, previous, end, 1)
        if route.holding:
            fx, fy = self.view.to_screen(route.hold_lat_deg, route.hold_lon_deg)
            pygame.draw.circle(self.screen, theme.OFFERED_OUT, (int(fx), int(fy)), 5, 1)

    def _track_color(self, strip) -> tuple:
        """Data block colour from the flight's strip (hand-off owner / offer); no strip: civil."""
        if strip is None:
            return theme.CIVIL
        position = self.position
        if strip.offered_to == position and strip.owner != position:
            blink = int(wallclock.time() * 2) % 2 == 0
            return theme.PENDING if blink else theme.TEXT_BRIGHT
        if strip.owner == position:
            return theme.OFFERED_OUT if strip.offered_to else theme.OWN
        if strip.owner and strip.owner.startswith("WC-"):
            return theme.WEAPONS
        if strip.owner and strip.owner.startswith("DEP-"):
            return theme.DEPARTURE
        return theme.CIVIL

    def _draw_scale(self) -> None:
        if self._live_feed:
            self._text(ATTRIBUTION, (self.view.rect.x + 20, self.view.rect.bottom - 64), theme.TEXT_DIM, self.font_small)
        step = self.view.nice_scale_step()
        length = step * self.view.scale
        x0 = self.view.rect.x + 20
        y0 = self.view.rect.bottom - 24
        pygame.draw.line(self.screen, theme.TEXT, (x0, y0), (x0 + length, y0), 2)
        pygame.draw.line(self.screen, theme.TEXT, (x0, y0 - 5), (x0, y0 + 5), 1)
        pygame.draw.line(self.screen, theme.TEXT, (x0 + length, y0 - 5), (x0 + length, y0 + 5), 1)
        label = f"{step:g} NM"
        self._text(label, (x0 + length / 2, y0 - 14), theme.TEXT, self.font_small, "center")
        self._text(
            f"RANGE {self.view.range_nm:.0f} NM   VECTOR {self.display.vector_label()}   "
            f"HIST {self.display.history_label()}",
            (self.view.rect.right - 10, self.view.rect.bottom - 18),
            theme.TEXT_DIM, self.font_small, "topright",
        )
        mx, my = pygame.mouse.get_pos()
        if self.view.contains_screen(mx, my):
            lat, lon = self.view.screen_to_latlon(mx, my)
            self._text(
                f"{abs(lat):.3f}{'N' if lat >= 0 else 'S'} {abs(lon):.3f}{'E' if lon >= 0 else 'W'}",
                (self.view.rect.right - 10, self.view.rect.bottom - 34),
                theme.TEXT_DIM, self.font_small, "topright",
            )

    # ------------------------------------------------------------------
    # Top bar and panel
    # ------------------------------------------------------------------

    def _button(self, rect, label, action, enabled=True, active=False) -> Button:
        button = Button(pygame.Rect(rect), label, action, enabled, active)
        self.buttons.append(button)
        mouse = pygame.mouse.get_pos()
        if not enabled:
            color = theme.BUTTON_DISABLED
        elif active:
            color = theme.BUTTON_ACTIVE
        elif button.rect.collidepoint(mouse):
            color = theme.BUTTON_HOVER
        else:
            color = theme.BUTTON
        pygame.draw.rect(self.screen, color, button.rect, border_radius=3)
        pygame.draw.rect(self.screen, theme.PANEL_BORDER, button.rect, 1, border_radius=3)
        self._text(label, button.rect.center, theme.TEXT if enabled else theme.TEXT_DIM, self.font_small, "center")
        return button

    def _draw_top_bar(self) -> None:
        width = self.screen.get_width()
        bar = pygame.Rect(0, 0, width, TOP_BAR_H)
        self.screen.fill(theme.PANEL_BG, bar)
        pygame.draw.line(self.screen, theme.PANEL_BORDER, (0, TOP_BAR_H - 1), (width, TOP_BAR_H - 1))

        x = 8
        self._button((x, 6, 64, 22), "SETUP", self.setup.open, active=self.setup.visible)
        x += 68
        self._button((x, 6, 56, 22), "RESET", self.reset)
        x += 60
        if self.airspace is not None and self.position in self.airspace.wao_positions:
            self._button((x, 6, 62, 22), "STRIPS", self.bay.toggle, active=self.bay.enabled)
            x += 66
        else:
            x += 2
        label = self.scenario_name
        if self.replay:
            label = f"REPLAY {self.scenario_name}"
        elif self.scenario_name in WAO_IDS:
            label = f"{self.scenario_name} {DIFFICULTIES[self.session.difficulty].name_en}"
        self._text(label, (x, 9), theme.OWN, self.font_big)
        x += self.font_big.size(label)[0] + 14

        status = "PAUSED" if self.paused else "RUNNING"
        if self.sim.finished:
            status = "COMPLETE"
        now = self.picture.time_s
        if self.picture.has_clock:
            clock = self.picture.clock_s
            self._text(f"{fmt_clock(clock)}:{int(clock) % 60:02d}L", (x, 9), theme.TEXT_BRIGHT, self.font_big)
            x += 96
            self._text(f"T+{fmt_time(now)}", (x, 12), theme.TEXT_DIM, self.font)
            x += 82
        else:
            self._text(f"T+{fmt_time(now)}", (x, 9), theme.TEXT_BRIGHT, self.font_big)
            x += 110
        self._button((x, 6, 70, 22), status, self.toggle_pause, active=not self.paused)
        x += 76
        unlocked = not self.speed_locked
        self._button((x, 6, 22, 22), "-", lambda: self.change_speed(-1), enabled=unlocked)
        self._text(f"x{self.sim.speed}", (x + 44, 17), theme.TEXT, self.font, "center")
        self._button((x + 66, 6, 22, 22), "+", lambda: self.change_speed(1), enabled=unlocked)
        x += 100
        sim_status = self.sim.status
        if sim_status is not None and sim_status.ai_available:
            self._button((x, 6, 104, 22), f"AI WAO {'ON' if self.ai_enabled else 'OFF'}", self.toggle_ai, active=self.ai_enabled)
            x += 110
            label = {"SIM": "TRAFFIC SIM", "LIVE": "TRAFFIC LIVE", "REPLAY": "TRAFFIC REPLAY"}[self.traffic_mode]
            self._button((x, 6, 116, 22), label, self.toggle_live_traffic, active=self.traffic_mode != "SIM")
            x += 122
        instructor = self.sim.instructor
        if self.instructor and instructor is not None and instructor.score is not None:   # the score is the instructor's
            self._text(f"SCORE {instructor.score:.0f}", (x, 9), theme.TEXT, self.font_big)
            x += 128
        if sim_status is not None and sim_status.recording:
            self._text("REC", (x, 9), theme.LOS, self.font_big)
            x += 40
        if self._live_feed:
            color = {v1.LiveLevel.LIVE_OK: theme.OWN, v1.LiveLevel.LIVE_STALE: theme.ALERT}.get(sim_status.live_level, theme.LOS)
            self._text(sim_status.live_status[:40], (x, 11), color, self.font)
        elif not self.sim.ready:
            self._text("waiting for the simulator", (x, 11), theme.ALERT, self.font)
        if self.message and wallclock.time() < self.message_until:
            self._text(self.message, (width - PANEL_W - 10, 9), theme.ALERT, self.font, "topright")
        self._button((width - 76, 6, 68, 22), "F1 HELP", self.help.open, active=self.help.visible)

    def _draw_panel(self) -> None:
        width, height = self.screen.get_size()
        panel = pygame.Rect(width - PANEL_W, TOP_BAR_H, PANEL_W, height - TOP_BAR_H)
        self.screen.fill(theme.PANEL_BG, panel)
        pygame.draw.line(self.screen, theme.PANEL_BORDER, panel.topleft, panel.bottomleft)
        x = panel.x + 12
        y = panel.y + 10
        if self.selected_base is not None:
            y = self._draw_base(x, y)
        else:
            y = self._draw_selected(x, y, PANEL_W - 24)
        y = self._draw_pending(x, y + 8)
        y = self._draw_moa_board(x, y + 8)
        y = self._draw_alerts(x, y + 8)
        self._draw_log(x, y + 8, panel.bottom - 8)

    def _section(self, title, x, y) -> int:
        self._text(title, (x, y), theme.TEXT_DIM, self.font_small)
        pygame.draw.line(self.screen, theme.PANEL_BORDER, (x, y + 14), (x + PANEL_W - 24, y + 14))
        return y + 18

    def _draw_selected(self, x, y, w) -> int:
        """The selected flight: its system track and strip (console.flight)."""
        y = self._section("SELECTED TRACK", x, y)
        aircraft = self._selected()
        if aircraft is None:
            self._text("click a track on the scope", (x, y), theme.TEXT_DIM)
            return y + 18
        state = aircraft.state
        info = aircraft.info
        color = self._track_color(aircraft.strip)
        if state is None:
            self._text(f"{aircraft.name}  NO RADAR CONTACT", (x, y), theme.ALERT, self.font_big)
            return y + 22
        self._text(f"{aircraft.name}  {aircraft.aircraft_type or ''}  {aircraft.category}", (x, y), color, self.font_big)
        y += 20
        cleared = aircraft.cleared
        if state.velocity_known:
            speed = f"GS {state.ground_speed:.0f} M{kt_to_mach(state.ground_speed, state.location.altitude):.2f}"
            heading = f"HDG {state.heading:03.0f}"
        else:
            speed, heading = "GS ---", "HDG ---"
        lines = [
            f"FL {fmt_fl(state.location.altitude)}  CFL {fmt_fl(cleared.altitude)}  VS {state.vertical_speed:+.0f}",
            f"{heading}  SEL {('---' if cleared.heading is None else f'{cleared.heading:03.0f}')}  {speed}  {aircraft.nav_mode}".replace(" M0.", " M."),
        ]
        radar = self.radar_line(aircraft.track)
        if radar:
            lines.append(radar)
        if state.fuel_minutes is not None:
            lines.append(f"FUEL {state.fuel_minutes:.0f} min")
        track = aircraft.track
        if track.mode_s or track.mode3a:
            lines.append(f"MODE S {track.mode_s:06X}  SQ {track.mode3a:04o}")
        airspace = self.airspace
        lines.append(f"OWNER {info.owner}  OFFER {info.offered_to or '-'}")
        if info.sortie_kind == "TRANSIT" and info.destination_base and airspace is not None:
            dest = airspace.bases[info.destination_base]
            d = distance_nm(state.location, dest.location)
            lines.append(f"VFR RTB {dest.icao}  {d:.0f}NM ETA {self._eta(state, d)}  next {info.next_position or '-'}")
        if info.assigned_moa:
            kind = " TEST" if info.sortie_kind == "TEST" else ""
            moa_line = f"{info.assigned_moa}{kind} (plan {info.planned_moa})"
            moa = airspace.moas.get(info.assigned_moa) if airspace is not None else None
            if moa is not None:
                d = distance_nm(state.location, moa.entry.location)
                moa_line += f"  {d:.0f}NM ETA {self._eta(state, d)}"
            lines.append(moa_line)
        if info.sortie_status:
            mission = f"  MSN {info.mission_duration_s / 60:.0f}m" if info.mission_duration_s else ""
            pending_cdcm = info.identity == "F" and info.cdcm_responsible == self.position
            cdcm = "CDCM PENDING" if pending_cdcm else f"CDCM {info.identity}"
            lines.append(f"{cdcm}  by {info.cdcm_responsible or '-'}{mission}"
                         + (f"  COMMIT > {info.commit_target}" if info.commit_target else ""))
        note = self.ai_note(aircraft.callsign)
        if note:
            lines.append(f"AI: {note}")
        for line in lines:
            self._text(line, (x, y), theme.TEXT)
            y += 16

        own = info.owner == self.position
        pending = info.offered_to == self.position and info.owner != self.position
        has_moa = bool(info.assigned_moa)
        transit = info.sortie_kind == "TRANSIT"
        has_next = info.next_position is not None
        bw, bh, gap = 88, 24, 6
        specs = [
            ("ACCEPT K", self.cmd_accept, pending),
            ("DCT DEST D" if transit else "DCT MOA D", self.cmd_direct_moa, own and (has_moa or transit)),
            ("HOLD L", self.cmd_hold, own and has_moa),
            ("REASSIGN M", self.toggle_reassign, own and has_moa and info.sortie_kind == "MOA"),
            (f"HO {_short_position(info.next_position)} O" if has_next else "HO WC O", self.cmd_offer_handoff, own and has_next),
            ("RESUME R", self.cmd_resume, own and aircraft.can_resume),
        ]
        sortie_track = bool(info.sortie_status)
        cdcm_ok = sortie_track and self.position in (info.cdcm_responsible, info.owner)
        if sortie_track:
            committed = bool(info.commit_target)
            specs += [
                ("CDCM I", lambda: self.cmd_cdcm("I"), cdcm_ok, info.identity == "I"),
                ("CDCM A", lambda: self.cmd_cdcm("A"), cdcm_ok, info.identity == "A"),
                ("CNX CMT" if committed else "COMMIT", self.cmd_cancel_commit if committed else self.toggle_commit_pick,
                 cdcm_ok and info.identity == "I", self.commit_pick),
            ]
        y += 4
        for index, spec in enumerate(specs):
            label, action, enabled = spec[:3]
            active = spec[3] if len(spec) > 3 else (self.input_mode is not None and label.startswith(self.input_mode))
            col, row = index % 4, index // 4
            self._button((x + col * (bw + gap), y + row * (bh + gap), bw, bh), label, action, enabled,
                         active=active)
        y += ((len(specs) + 3) // 4) * (bh + gap)
        hint = "C: COMMAND WINDOW (HDG / ALT / SPD)" if own else "C: TRACK WINDOW"
        self._button((x, y + 2, 4 * (bw + gap) - gap, 24), hint, lambda: self.command_window.open(0),
                     active=self.command_window.visible)
        y += 30

        if self.show_reassign and self.airspace is not None:
            y = self._draw_reassign_menu(x, y, aircraft, info)
        return y

    @staticmethod
    def _eta(state, distance: float) -> str:
        """Time to go at the track's ground speed ("--:--" until the speed is estimated)."""
        if not state.velocity_known or state.ground_speed < 1.0:
            return "-:--:--"
        return fmt_time(distance / state.ground_speed * 3600.0)

    def _draw_clearance_preview(self) -> None:
        """
        Pending heading as a yellow line from the aircraft (PICK: to
        the mouse pointer).
        """

        aircraft = self._selected()
        composer = self.clearance
        if aircraft is None or composer.callsign != aircraft.callsign or aircraft.state is None:
            return
        loc = aircraft.state.location
        start = self.view.to_screen(loc.latitude, loc.longitude)
        if composer.picking or self.command_window.picking:
            mouse = pygame.mouse.get_pos()
            if self.view.contains_screen(*mouse):
                pygame.draw.line(self.screen, theme.ALERT, start, mouse, 1)
                lat, lon = self.view.screen_to_latlon(*mouse)
                from knowledge.location import Location

                bearing = initial_bearing_deg(loc, Location(lat, lon))
                self._text(f"{(round(bearing / 5) * 5) % 360 or 360:03.0f}", (mouse[0] + 10, mouse[1] - 14),
                           theme.ALERT, self.font_small)
            return
        if composer.heading is not None:
            length = 60.0
            angle = math.radians(composer.heading)
            end = (start[0] + math.sin(angle) * length, start[1] - math.cos(angle) * length)
            pygame.draw.line(self.screen, theme.PENDING, start, end, 1)

    def _draw_base(self, x, y) -> int:
        """Instructor panel of a base: its runway and wind from the bus (0-4d); the buttons act on the simulator (0-4d2)."""
        base = self.airspace.bases[self.selected_base]
        aerodrome_state = self.picture.aerodromes.get(base.identifier)
        state = self.statics.runway(aerodrome_state) if aerodrome_state is not None else None
        y = self._section("BASE (instructor)", x, y)
        self._text(f"{base.identifier} {base.icao}  {base.wao_position}", (x, y), theme.TEXT_BRIGHT, self.font_big)
        y += 20
        self._text(f"TCA {base.tca_id or '-'}", (x, y), theme.TEXT)
        y += 16
        if state is None:
            return y
        active = state.active.label if state.active else "-"
        mode = "MANUAL" if state.manual else "AUTO (wind)"
        self._text(f"WIND {state.wind.label()}   ACTIVE RWY {active}  {mode}", (x, y), theme.RUNWAY_ACTIVE)
        y += 20
        aerodrome = self.statics.aerodrome_for(base.identifier)
        if aerodrome is None:
            return y
        from operations.runway import crosswind, headwind, runway_directions

        bx = x
        for direction in runway_directions(aerodrome):
            hw = headwind(direction, state.wind)
            label = f"RWY {direction.label}"
            self._button((bx, y, 120, 22), label, lambda d=direction.label: self._set_runway(d),
                         active=state.active is not None and direction.label == state.active.label)
            self._text(f"HW {hw:+.0f} XW {abs(crosswind(direction, state.wind)):.0f}", (bx + 128, y + 4), theme.TEXT_DIM, self.font_small)
            y += 26
        self._button((x, y, 80, 22), "AUTO", lambda: self._set_runway(None), active=not state.manual)
        self._button((x + 90, y, 60, 22), "WIND-", lambda: self._nudge_wind(-10, 0))
        self._button((x + 156, y, 60, 22), "WIND+", lambda: self._nudge_wind(10, 0))
        self._button((x + 222, y, 50, 22), "KT-", lambda: self._nudge_wind(0, -2))
        self._button((x + 278, y, 50, 22), "KT+", lambda: self._nudge_wind(0, 2))
        return y + 30

    def _set_runway(self, label) -> None:
        # Instructor action (environment), recorded as an event; the bus shows it at once, also paused
        self.sim.set_runway(self.selected_base, label)

    def _nudge_wind(self, ddir: float, dspd: float) -> None:
        state = self.picture.aerodromes.get(self.selected_base)
        if state is None:
            return
        self.sim.set_wind(self.selected_base, (state.wind_direction_deg + ddir) % 360.0,
                          max(0.0, state.wind_speed_kt + dspd))

    def _plot_site_screen(self):
        """(HistoryDot screen pos, site screen pos, site) of the Shift+clicked dot."""
        if self.plot_info is None:
            return None
        number, dot = self.plot_info
        if number not in self.picture.tracks:
            self.plot_info = None
            return None
        dot_xy = self.view.nm_to_screen(dot.x, dot.y)
        site = self.radar_site(dot.site)
        site_xy = self.view.to_screen(site.latitude, site.longitude) if site is not None else None
        return dot_xy, site_xy, site

    def _draw_plot_line(self) -> None:
        """Line of sight from the radar site to the Shift+clicked dot."""
        found = self._plot_site_screen()
        if found is None:
            return
        dot_xy, site_xy, _site = found
        pygame.draw.circle(self.screen, theme.SELECT, (int(dot_xy[0]), int(dot_xy[1])), 5, 1)
        if site_xy is not None:
            self.layers.dashed_line(self.screen, theme.RADAR_SITE, site_xy, dot_xy, 1, dash_px=6)

    def _draw_plot_info(self) -> None:
        """
        Shift+click on a history dot: which radar site plotted it, when,
        range / bearing from the site and Mode C altitude.
        """

        found = self._plot_site_screen()
        if found is None:
            return
        number, dot = self.plot_info
        dot_xy, _site_xy, site = found
        track = self.picture.tracks[number]
        plot = dot.plot
        name = flight_name(track, self.picture.strip_of(track.callsign) if track.callsign else None)
        age = max(0.0, self.picture.time_s - dot.time)
        session = self.picture.session
        when = f"T+{fmt_time(dot.time)}"
        if self.picture.has_clock:
            clock = session.start_clock_s + dot.time
            when = f"{fmt_clock(clock)}:{int(clock) % 60:02d}L"
        lines = [(f"{name}  RADAR PLOT", theme.TEXT_BRIGHT, self.font_small)]
        if site is not None:
            lines.append((f"SITE {site.code} {site.name}", theme.RADAR_SITE, self.font_ko_small))
        elif dot.site:
            lines.append((f"SITE {dot.site}", theme.RADAR_SITE, self.font_small))
        else:
            model = session.observation_model if session is not None else "IDEAL"
            lines.append((f"SITE - ({model} picture)", theme.TEXT_DIM, self.font_small))
        lines.append((f"TIME {when}  ({age:.0f} s ago)", theme.TEXT, self.font_small))
        if plot is not None and getattr(plot, "range_nm", None) is not None:
            lines.append((f"FROM SITE {plot.range_nm:.1f} NM  BRG {plot.bearing_deg:03.0f}", theme.TEXT, self.font_small))
        if plot is not None:
            lines.append((f"MODE C FL{fmt_fl(plot.altitude_ft)}", theme.TEXT, self.font_small))
        if site is not None:
            lines.append((
                f"{site.rotation_s:.0f} s ROT  {site.range_nm:.0f} NM  ELEV {site.elevation_m:.0f} m",
                theme.TEXT_DIM, self.font_small,
            ))
        width = max(font.size(text)[0] for text, _c, font in lines) + 16
        height = 8 + sum(font.get_linesize() for _t, _c, font in lines) + 6
        rect = self.view.rect
        x = min(max(rect.x + 4, dot_xy[0] + 14), rect.right - width - 4)
        y = min(max(rect.y + 4, dot_xy[1] - height - 10), rect.bottom - height - 4)
        box = pygame.Rect(int(x), int(y), width, height)
        pygame.draw.rect(self.screen, theme.PANEL_BG, box)
        pygame.draw.rect(self.screen, theme.RADAR_SITE, box, 1)
        ty = box.y + 6
        for text, color, font in lines:
            self._text(text, (box.x + 8, ty), color, font)
            ty += font.get_linesize()

    def _draw_popup(self) -> None:
        """
        Track details (right-click on a symbol) with identity buttons:
        the system track and its flight's strip (console.picture).
        """

        if self.popup is None:
            return
        picture = self.picture
        track = picture.track_of(self.popup)
        layout = self.tracks.layout_of(self.popup)
        if track is None or layout is None:
            self.popup = None
            return
        strip = picture.strip_of(self.popup)
        code = strip.identity if strip is not None else "U"
        ident = identity(code)
        civil = strip is None or strip.category == v1.Category.CAT_CIVIL
        cfl = strip.cleared.altitude_ft if strip is not None else None
        speed = f"GS {track.ground_speed_kt:.0f}" if track.velocity_known else "GS ---"
        heading = f"HDG {track.heading_deg:03.0f}" if track.velocity_known else "HDG ---"
        nav = v1.NavMode(strip.nav_mode).name.removeprefix("NAV_") if strip is not None else ""
        lines = [
            (flight_name(track, strip), theme.TEXT_BRIGHT),
            (f"ID {ident.code} {ident.name_en}", ident.color),
            (f"{(strip.aircraft_type if strip else '') or '----'}  {'CIVIL' if civil else 'MILITARY'}", theme.TEXT),
            (f"FL {fmt_fl(track.altitude_ft)} CFL {fmt_fl(cfl)} VS {track.vertical_speed_fpm:+.0f}", theme.TEXT),
            (f"{heading} {speed} {nav}".rstrip(), theme.TEXT),
        ]
        if strip is not None:
            lines.append((f"OWNER {strip.owner or '-'}" + (f" > {strip.offered_to}" if strip.offered_to else ""), theme.TEXT))
            if strip.kind != v1.FlightKind.KIND_CIVIL and strip.assigned_moa:
                lines.append((f"{strip.assigned_moa} (plan {strip.planned_moa})", theme.TEXT))
            if strip.origin or strip.destination:
                lines.append((f"{strip.origin or '????'} > {strip.destination or '????'}", theme.TEXT))
        manual = strip is not None and strip.identity_manual
        if self.airspace is not None and civil:
            adiz = adiz_name_at(self.statics.adiz_zones, Location(track.latitude, track.longitude)) or "outside ADIZ"
            mode = "MANUAL ID" if manual else "AUTO ID"
            lines.append((f"{adiz}  {mode}", theme.TEXT_DIM))
        if strip is not None and strip.fuel_minutes is not None:
            lines.append((f"FUEL {strip.fuel_minutes:.0f} min", theme.TEXT))
        if track.mode_s or track.mode3a:
            lines.append((f"MODE S {track.mode_s:06X}  SQ {track.mode3a:04o}", theme.TEXT_DIM))

        line_h = self.font_small.get_linesize()
        width = max(250, max(self.font_small.size(t)[0] for t, _ in lines) + 16)
        height = 8 + line_h * len(lines) + 6 + 2 * 22 + 6
        # open on the side away from the track's own data block
        block = layout.block_rect
        if block is not None and block.centerx > layout.pos[0]:
            x = layout.pos[0] - width - 16
        else:
            x = layout.pos[0] + 16
        y = layout.pos[1] - height // 2
        rect = self.view.rect
        x = min(max(rect.x + 4, x), rect.right - width - 4)
        y = min(max(rect.y + 4, y), rect.bottom - height - 4)
        box = pygame.Rect(int(x), int(y), width, height)
        pygame.draw.rect(self.screen, theme.PANEL_BG, box)
        pygame.draw.rect(self.screen, theme.PANEL_BORDER, box, 1)
        ty = box.y + 6
        for text, color in lines:
            self.screen.blit(self.font_small.render(text, True, color), (box.x + 8, ty))
            ty += line_h
        self._button((box.right - 22, box.y + 4, 18, 16), "x", lambda: setattr(self, "popup", None))
        ty += 6
        codes = list(IDENTITIES)
        bw = (width - 16) // 7
        for index, c in enumerate(codes):
            col, row = index % 7, index // 7
            self._button(
                (box.x + 8 + col * bw, ty + row * 22, bw - 3, 19), c,
                lambda c=c, cs=self.popup: self.send([control.set_identity(cs, c)], issuer=self._issuer() or "MCRC"),
                active=c == code,
                enabled=bool(self.popup),
            )
        if self.airspace is not None and civil:
            index = len(codes)
            col, row = index % 7, index // 7
            self._button(
                (box.x + 8 + col * bw, ty + row * 22, bw - 3, 19), "AUTO",
                lambda cs=self.popup: self.send([control.set_identity(cs, "AUTO")], issuer=self._issuer() or "MCRC"),
                active=not manual,
            )

    def _draw_layer_buttons(self) -> None:
        rect = self.view.rect
        x = rect.right - 104
        y = rect.y + 8
        for key, label, _default, digit in LAYERS:
            on = self.layers.enabled[key]
            text = f"{digit + ' ' if digit else '  '}{label}"
            button = self._button((x, y, 96, 18), text, lambda k=key: self.layers.toggle(k), active=on)
            y += 21
        self._button((x, y, 96, 18), "F3 DISPLAY", self.toggle_display_panel, active=self.show_display)

    # ------------------------------------------------------------------
    # Display settings (speed vector, track history, symbol size)
    # ------------------------------------------------------------------

    def toggle_display_panel(self) -> None:
        self.show_display = not self.show_display

    def change_display(self, name: str, delta: int) -> None:
        self.display.step(name, delta)
        self.display_changed()

    def reset_display(self) -> None:
        self.display = DisplaySettings()
        self.display_changed()

    def display_changed(self) -> None:
        """Apply the settings to the renderer and keep them for next time."""
        px = self.display.symbol_px
        if px != self.tracks.symbol_px:
            self.font_symbol = pygame.font.SysFont(self._mono, px, bold=True)
            self.tracks.font_symbol = self.font_symbol
            self.tracks.symbol_px = px
        self.display.save()

    def _display_rect(self) -> pygame.Rect:
        rect = self.view.rect
        return pygame.Rect(rect.right - 112 - DISPLAY_PANEL_W, rect.y + 8, DISPLAY_PANEL_W, 152)

    def _draw_display_panel(self) -> None:
        box = self._display_rect()
        self.screen.fill(theme.PANEL_BG, box)
        pygame.draw.rect(self.screen, theme.PANEL_BORDER, box, 1)
        x, y = box.x + 10, box.y + 6
        self._text("DISPLAY  (F3)", (x, y), theme.TEXT_BRIGHT, self.font_small)
        self._button((box.right - 24, y - 2, 18, 16), "x", self.toggle_display_panel)
        y += 20
        display = self.display
        rows = (
            ("SPEED VECTOR", "vector_s", display.vector_label()),
            ("HISTORY", "history_s", display.history_label()),
            ("SYMBOL SIZE", "symbol_size", display.symbol_size),
        )
        for label, name, value in rows:
            self._text(label, (x, y + 4), theme.TEXT, self.font_small)
            self._button((x + 112, y, 22, 20), "-", lambda n=name: self.change_display(n, -1))
            self._text(value, (x + 166, y + 10), theme.OWN, self.font_small, "center")
            self._button((x + 198, y, 22, 20), "+", lambda n=name: self.change_display(n, +1))
            y += 25
        self._button((x, y + 2, 70, 20), "DEFAULT", self.reset_display)
        self._text("V: vector", (box.right - 10, y + 6), theme.TEXT_DIM, self.font_small, "topright")
        self._text("Shift+click a dot: radar site", (x, y + 30), theme.TEXT_DIM, self.font_small)

    def _draw_reassign_menu(self, x, y, aircraft, info) -> int:
        """
        MOAs to reassign to, nearest first, from the core's MOA board
        (MoaState) and the track: busy when the MOA is not free on
        arrival. Before the track's speed is estimated the arrival time
        is not known: distance only, no BUSY / AVAILABLE verdict.
        """

        now = self.picture.time_s
        state = aircraft.state
        rows = []
        if state is None:
            return y
        for moa in self.airspace.moas.values():
            if moa.identifier == info.assigned_moa:
                continue
            status = self.picture.moas.get(moa.identifier)
            d = distance_nm(state.location, moa.entry.location)
            known = state.velocity_known and state.ground_speed >= 1.0
            eta = now + d / state.ground_speed * 3600.0 if known else None
            if status is None:
                state_txt, ok = "NO BOARD", False
            elif not status.active:
                state_txt, ok = "INACTIVE", False
            elif moa_reserved_by_other(status, aircraft.callsign):
                state_txt, ok = "RSV " + ",".join(status.reserved_by), False
            else:
                free_at = moa_free_at(status, aircraft.callsign, now)
                if eta is None:
                    state_txt, ok = "FREE NOW, SPEED ?" if free_at <= now else "BUSY NOW, SPEED ?", False
                elif free_at > eta:
                    wait = "" if math.isinf(free_at) else f" wait {fmt_time(free_at - eta)}"
                    state_txt, ok = f"BUSY{wait}", False
                else:
                    state_txt, ok = "AVAILABLE", True
            rows.append((d, moa.identifier, state_txt, ok))
        rows.sort()
        y = self._section("REASSIGN TO (nearest first)", x, y)
        for d, moa_id, state_txt, ok in rows[:8]:
            self._button((x, y, 80, 20), moa_id, lambda m=moa_id: self.cmd_reassign(m), enabled=True, active=ok)
            self._text(f"{d:5.0f} NM  {state_txt}", (x + 88, y + 3), theme.MOA_FREE if ok else theme.TEXT_DIM, self.font_small)
            y += 23
        return y

    def _draw_pending(self, x, y) -> int:
        """Hand-offs offered to the trainee: strips offered to the position (console.picture)."""
        if self.position is None:
            return y
        y = self._section(f"HAND-OFFS TO {self.position}", x, y)
        now = self.picture.time_s
        pending = sorted(
            (s for s in self.picture.strips.values() if s.offered_to == self.position and s.owner != self.position),
            key=lambda s: (s.offered_at_s if s.offered_at_s is not None else now, s.callsign),
        )
        if not pending:
            self._text("none", (x, y), theme.TEXT_DIM)
            return y + 16
        for strip in pending:
            offered = strip.offered_at_s if strip.offered_at_s is not None else now
            waiting = now - offered
            color = theme.LOS if waiting > 60 else theme.PENDING
            self._button((x, y, 70, 20), "ACCEPT", lambda c=strip.callsign: self._accept(c))
            self._text(f"{strip.callsign}  from {strip.owner}  {waiting:.0f}s", (x + 78, y + 3), color)
            y += 24
        return y

    def _accept(self, callsign: str) -> None:
        self.selected = callsign
        self.send([control.accept_handoff(callsign)])

    def _draw_moa_board(self, x, y) -> int:
        """MOA board of the core (MoaState messages); MOA names and kinds are static airspace data."""
        airspace = self.airspace
        if airspace is None:
            return y
        y = self._section("MOA BOARD", x, y)
        moas = airspace.moas
        for moa_id, status in sorted(self.picture.moas.items(), key=lambda item: _moa_order(moas, item[0])):
            if status.occupant:
                release = status.expected_release_s
                text = f"{status.occupant} until {self.sim_clock(release or 0)}"
                color = theme.MOA_BUSY
            elif status.reserved_by:
                text = "reserved " + ",".join(status.reserved_by)
                color = theme.MOA_RESERVED
            else:
                text = "free"
                color = theme.MOA_FREE
            if not status.active:
                text, color = "inactive", theme.MOA_INACTIVE
            moa = moas.get(moa_id)
            label = moa_id + (" T" if moa is not None and moa.kind == "TEST" else "")
            self._text(f"{label:6s} {text}", (x, y), color, self.font_small)
            y += 14
        return y

    def _draw_alerts(self, x, y) -> int:
        """STCA alerts of the core; with the instructor overlay also the ground truth's losses (LOS)."""
        y = self._section("ALERTS", x, y)
        items = [(f"STCA {a.first} / {a.second} in {a.time_to_los_s:.0f}s", theme.ALERT)
                 for a in sorted(self.picture.alerts.values(), key=lambda a: (a.time_to_los_s, a.pair_id))]
        if self.instructor:
            items = [(f"LOS {first} / {second} (truth)", theme.LOS) for first, second in self.truth_conflicts()] + items
        if not items:
            self._text("none", (x, y), theme.TEXT_DIM)
            return y + 16
        for text, color in items[:5]:
            self._text(text, (x, y), color)
            y += 16
        return y

    def _draw_log(self, x, y, bottom) -> None:
        y = self._section("EVENTS", x, y)
        lines = list(self.event_log)
        max_lines = max(0, int((bottom - y) / 14))
        for time, text, color in lines[-max_lines:]:
            self._text(f"{self.sim_clock(time)} {text}"[:54], (x, y), color, self.font_small)
            y += 14


def _moa_order(moas, moa_id: str) -> tuple:
    """MOAs in the airspace's order (unknown ones last)."""
    order = list(moas)
    return (order.index(moa_id) if moa_id in order else len(order), moa_id)


def main(argv=None, first_run_help: bool = False) -> None:
    """The console. `first_run_help`: show the help screen if it was never seen (the desktop app, atcsimulator)."""
    parser = argparse.ArgumentParser(description="MCRC WAO training console")
    # the session's options are the simulator's (sim.cli): with --remote the simulator has its own
    add_session_arguments(parser)
    parser.add_argument("--remote", action="store_true",
                        help="join a simulator running in a process of its own (python -m sim, DDS): "
                             "the session options are that simulator's")
    parser.add_argument("--spawn-sim", action="store_true",
                        help="start the simulator as a process of its own (python -m sim) and join it")
    parser.add_argument("--no-setup", action="store_true", help="skip the setup screen at start-up")
    parser.add_argument("--plan-editor", action="store_true", help="show the flight-plan editor (also in --screenshot)")
    parser.add_argument("--setup", action="store_true", help="show the setup screen (also in --screenshot)")
    parser.add_argument("--help-screen", action="store_true", help="show the help screen (also in --screenshot)")
    parser.add_argument("--screenshot", default=None, help="headless: save a PNG and exit")
    parser.add_argument("--size", default=None, help="window size WxH (default 1600x900)")
    parser.add_argument("--sim-seconds", type=int, default=0)
    parser.add_argument("--range", type=float, default=None, help="initial range NM (10-1500)")
    parser.add_argument("--center", default=None, help="initial centre lat,lon")
    parser.add_argument("--select", default=None, help="callsign to select (headless)")
    parser.add_argument("--select-base", default=None, help="base to select (headless)")
    parser.add_argument("--popup", default=None, help="callsign whose detail popup is shown (headless)")
    parser.add_argument("--display-panel", action="store_true", help="show the DISPLAY settings panel (headless)")
    parser.add_argument("--plot-info", default=None,
                        help="callsign: show the radar site of its ~20 s old history dot (headless, = Shift+click)")
    parser.add_argument("--radar-site", default=None, help="radar site code whose coverage is shown (headless)")
    parser.add_argument("--layers", default=None, help="comma separated layers to enable (others off)")
    argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(argv)
    size = DEFAULT_SIZE
    if args.size:
        try:
            size = tuple(int(v) for v in args.size.lower().split("x"))
        except ValueError:
            size = ()
        if len(size) != 2 or size[0] < PANEL_W + 400 or size[1] < 500:
            parser.error(f"--size {args.size}: WxH, at least {PANEL_W + 400}x500 (the side panel is {PANEL_W} px)")

    show_setup = (not args.replay_session) and (args.setup or (not args.no_setup and not args.screenshot))
    child = None
    if args.spawn_sim:
        # a partition of its own: two consoles that each start a simulator do not meet
        os.environ.setdefault("ATC_BUS_PARTITION", f"atc-{os.getpid()}")
        use_dds(parser, "--spawn-sim")
        sim_argv = [a for a in argv if a != "--spawn-sim"]
        if args.screenshot:
            sim_argv.append("--paused")            # headless: the console steps it
        child = subprocess.Popen([sys.executable, "-m", "sim", "--from-console", *sim_argv])
        # a console that is told to stop (SIGTERM) still stops its simulator (the finally below)
        signal.signal(signal.SIGTERM, lambda _signum, _frame: sys.exit(143))
    elif args.remote:
        use_dds(parser, "--remote")
    try:
        if child is not None or args.remote:
            app = ConsoleApp(size=size, remote=True, show_setup=show_setup, first_run_help=first_run_help)
            app.child = child
        else:
            app = ConsoleApp(size=size, host=host_from_args(args, parser, default_bus()), show_setup=show_setup,
                             first_run_help=first_run_help)
        _run_console(app, args)
    finally:
        if child is not None:
            child.terminate()
            try:
                child.wait(10)
            except subprocess.TimeoutExpired:
                child.kill()


def _run_console(app: ConsoleApp, args) -> None:
    # headless or the plan editor at once: a simulator in another process has to answer first
    first = app.host is None and (args.screenshot or args.plan_editor)
    if first and not app._await(lambda: app.sim.ready, REMOTE_START_S):
        raise SystemExit(f"no simulator answered in {REMOTE_START_S:.0f} s "
                         f"(python -m sim running, with the same ATC_BUS_PARTITION?)")
    # a simulator in another process runs its own scenario (the console's --scenario is not it)
    scenario = args.scenario if app.host is not None or app.child is not None else app.scenario_name
    if args.plan_editor and scenario in WAO_IDS:
        app.setup.visible = False
        app.plan_editor.open(scenario, app.session, app.traffic_mode, app.ai_enabled)
    if args.help_screen:
        app.help.open()
    if args.range:
        app.view.set_range(args.range)
    if args.center:
        lat, lon = (float(v) for v in args.center.split(","))
        app.view.center_on(lat, lon)

    if args.screenshot:
        if app.host is not None:
            app.host.wait_for_live(10.0)
        elif app._live_feed:
            app._await(lambda: app.sim.status.live_level != v1.LiveLevel.LIVE_STALE, 10.0)
        for _ in range(args.sim_seconds):
            app.step()
        if args.select:
            app.selected = args.select
            if args.center is None:
                app.center_on_selected()
        if args.select_base:
            app.selected_base = args.select_base
        app.show_display = args.display_panel
        app.radar_site_selected = args.radar_site
        if args.popup:
            app.popup = args.popup
        if args.layers is not None:
            wanted = set(args.layers.split(","))
            for key in app.layers.enabled:
                app.layers.enabled[key] = key in wanted
        app.settle()                       # the instructor's picture, also with no sim second
        app._draw()
        if args.popup:
            app._draw()  # popup needs the track layout of the first frame
        if args.plot_info:
            track = app.picture.track_of(args.plot_info)
            dots = [(x, y, d) for x, y, n, d in app.tracks.drawn_dots if track is not None and n == track.track_number]
            if dots:
                x, y, _dot = min(dots, key=lambda e: abs(app.picture.time_s - e[2].time - 20.0))
                app.show_plot_info_at((x, y))
                app._draw()
        pygame.image.save(app.screen, args.screenshot)
        app.close()
        pygame.quit()
        return

    app.run()


if __name__ == "__main__":
    main(sys.argv[1:])
