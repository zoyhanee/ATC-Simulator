"""
The simulator side of a training session (phase 0-4d2/0-4d3,
docs/architecture/21_phase0_engine_split.md §14.7, §14.8).

SimulatorHost owns what a console must not touch: the engine (the simulator's and the core's
halves of a tick), the scenario with its live or recorded civil traffic, whether the session's
core runs an AI WAO (the core builds it itself, phase 0-6c6a) and its on/off, the session
recorder, the replay of a session log and the pacing (pause, speed). A console steers
it only with SimControl messages and reads SimStatus and, for the instructor, the
InstructorPicture, all on one bus that outlives the scenarios the host loads (each load ends
the old engine on it). The session's setup goes on SimSetup, apart from the status.

The host runs in a console's process (pumped each frame) or in a process of its own,
python -m sim (0-4d3, §14.8), which consoles join over DDS. Either way it answers each request
once: a console resends a request with no answer, and the host re-acks a duplicate without
running it again.
"""

from __future__ import annotations

import json
import os
import time as wallclock
from collections import OrderedDict
from dataclasses import replace
from uuid import UUID

import userdata
from bus import topics, v1
from knowledge.nav_mode import NavMode
from knowledge.route_navigation import RouteNavigation
from operations.data.korea_mcrc import WAO_POSITIONS
from recording.session_recorder import (
    SessionRecorder,
    TruthPartRecorder,
    session_header,
)
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario
from scenario.session_setup import SessionSetup
from scenario.sortie_plan import DIFFICULTIES
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario
from sim.core_view import CoreView
from sim.live_traffic import LiveTrafficManager
from traffic.feed import ScheduledFeed, ThreadedFeed
from traffic.providers import ATTRIBUTION, AdsbLolProvider, open_replay_provider
from traffic.routes import RouteLookup

SPEEDS = (1, 2, 4, 8, 16, 32)
MAX_STEPS = 64                                  # ticks per pump at most (a slow frame does not run away)
HANDLED_KEPT = 256                              # request ids remembered for a request sent again
WAO_IDS = [p.identifier for p in WAO_POSITIONS]
DRILL_IDS = ["DRILL-TRANSIT", "DRILL-CONFLICT"]
SCENARIOS = WAO_IDS + ["WAO1-SCRIPT", *DRILL_IDS]
NOTE_KINDS = {"CLEARANCE"}                      # session-log notes a console may add (SC_NOTE)

K = v1.SimControlKind


class Rejected(Exception):
    """A SimControl the host does not carry out (its reason goes to SimStatus.last_request_note)."""


class SimulatorHost:
    def __init__(
        self,
        bus,
        setup: SessionSetup | None = None,
        *,
        record: bool = True,
        scoring: bool = False,
        replay_session: str | None = None,
        replay_path: str | None = None,
        live_interval_s: float = 10.0,
        live_url: str | None = None,
        log_dir: str | None = None,
        host_id: str = "sim",
        paused: bool = False,
        separate_core: bool = False,
        core_wait_s: float = 120.0,
    ) -> None:
        if separate_core and replay_session:
            # (a replay hands its core the log's inputs in this process: replay.replay_session)
            raise ValueError("a simulator whose core runs in a process of its own does not replay a session yet")
        self.bus = bus
        # the core runs in a process of its own (python -m corehost, phase 0-6c6e): the engine waits for it on the bus
        # (up to core_wait_s before each session), and the core looks the live flights' routes up itself. A recorded
        # session's core writes the core part of its log, this simulator the truth part (0-6c6f)
        self.separate_core = separate_core
        self.core_wait_s = core_wait_s
        self.setup = setup or SessionSetup()
        self.record = record
        self.scoring = scoring
        self.replay_path = replay_path           # civil traffic recorded in a session log (traffic REPLAY)
        self.live_interval_s = live_interval_s
        self.live_url = live_url
        # session logs: logs/ in the source tree, the app's own folder in the desktop app (userdata)
        self.log_dir = log_dir if log_dir is not None else userdata.location("sessions", "logs")
        self.host_id = host_id
        self.engine: SimulationEngine | None = None
        # the session's core runs an AI WAO (the engine's ai_wao: it builds it itself, phase 0-6c6a)
        self.ai_available = False
        self.recorder: SessionRecorder | TruthPartRecorder | None = None
        # the log of the session about to start (its header, made from the plan, is announced with the session, 0-6c6f)
        self._log_path: str | None = None
        self.live_manager: LiveTrafficManager | None = None
        # the core's own route lookup for the live ADS-B flights (phase 0-6c4d); the live feed has its own
        self.core_routes: RouteLookup | None = None
        # replay of a recorded session log (replay.replay_session): its commands come from the log
        self.replay = None
        if replay_session:
            from replay.replay_session import ReplaySession

            self.replay = ReplaySession(replay_session)
            self.record = False
            self.setup.ai = False
        self.paused = paused                     # a simulator of its own may start paused (--paused)
        self.halted = False
        self.speed_index = 2
        self._accumulator = 0.0
        self._controls = bus.reader(topics.SIM_CONTROL)
        self._request = ("", True, "")
        # the outcome of the requests carried out lately: a console sends a request again when no
        # answer came (on DDS the first may go before its writer and this reader have met), and
        # the host answers it again without carrying it out twice
        self._handled: OrderedDict[str, tuple[bool, str]] = OrderedDict()
        self._status_sent = None
        self._setup_json = ""
        self._setup_sent = None
        self._instructor_sent = None
        self.load()

    # -- the session ------------------------------------------------------

    @property
    def scenario_name(self) -> str:
        return self.replay.scenario_name if self.replay is not None else self.setup.scenario

    @property
    def operations(self):
        """
        The core's session object in this process (tests and the in-process
        view read it); the host itself reads the session plan and the
        simulator's side (phase 0-6c4c).
        """
        return self.engine.operations if self.engine is not None else None

    @property
    def plan(self):
        """The session's plan (scenario.session_plan.SessionPlan), None before a session or without one."""
        return getattr(self.engine.scenario, "plan", None) if self.engine is not None else None

    @property
    def speed_locked(self) -> bool:
        """Live traffic runs in real time only."""
        return self.setup.traffic == "LIVE"

    @property
    def speed(self) -> int:
        return SPEEDS[self.speed_index]

    def load(self, setup: SessionSetup | None = None, resume: bool | None = None) -> None:
        """
        Start a session (a new scenario, or the same one again): the old engine ends on the bus
        (its session's messages are withdrawn, its readers closed), a new one starts on it.
        `resume`: also run (True) or pause (False); None keeps the pause.
        """

        previous = self.setup
        if setup is not None:
            self.setup = setup
            if self.replay is not None:
                self.setup.ai = False
        self._close_recorder()
        if self.engine is not None:
            self.engine.close()
        try:
            self._start_engine()
        except Exception:
            if previous is not self.setup:
                # a setup that does not start: the previous one starts again (from its start)
                self.setup = previous
                try:
                    self._start_engine()
                except Exception:
                    self._halt()
                    raise
                self._started(resume)
                raise
            self._halt()
            raise
        self._started(resume)

    def _halt(self) -> None:
        """No session runs (its engine is closed): nothing ticks until a load succeeds."""
        self.halted = True
        self.ai_available = False
        self._stop_live()
        if self.engine is not None:
            self.publish_status(force=True)

    def _start_engine(self) -> None:
        if self.replay is not None:
            self.engine = self.replay.build_engine(bus=self.bus, recorded=self.record)
        else:
            scenario = self._make_scenario()
            self._log_path = self._new_log_path() if self.record else None
            name = os.path.basename(self._log_path).removesuffix(".jsonl") if self._log_path is not None else None
            # a session's core builds its AI WAO itself and records as the session announcement says (0-6c6a,
            # 0-6c6b; the recorder is opened when the session starts)
            self.engine = SimulationEngine(world=World(), scenario=scenario, bus=self.bus,
                                           route_lookup=self.core_routes,
                                           ai_wao=bool(getattr(scenario, "builds_session_plan", False)),
                                           recorded=self.record, separate_core=self.separate_core,
                                           core_wait_s=self.core_wait_s, record_name=name,
                                           make_record_header=self._log_header if self.record else None)
            self.engine.scoring_enabled = self.scoring

    def _started(self, resume: bool | None) -> None:
        self.halted = False
        self.ai_available = bool(getattr(self.engine, "ai_wao", False)) and self.replay is None
        if self.ai_available:
            self.engine.set_ai(self.setup.ai)       # the agent runs inside the core: its setting goes there (0-6c5y)
        self._accumulator = 0.0
        if self.speed_locked:
            self.speed_index = 0
        if resume is not None:
            self.paused = not resume
        if self.live_manager is not None:
            self.live_manager.start()
        if self.core_routes is not None:
            self.core_routes.start()
        self._open_recorder()
        self._setup_json = self.setup.to_json()
        self._instructor_sent = None
        self.publish_status(force=True)       # the old engine's close dropped what was not delivered
        self.publish_setup(force=True)
        self.publish_instructor()

    def _make_live_manager(self) -> LiveTrafficManager | None:
        if self.setup.traffic == "LIVE":
            provider = AdsbLolProvider(base_url=self.live_url) if self.live_url else AdsbLolProvider()
            feed = ThreadedFeed(provider, interval_s=self.live_interval_s)
            return LiveTrafficManager(feed, routes=self._route_lookup())
        if self.setup.traffic == "REPLAY" and self.replay_path:
            # record the replayed snapshots: the new log replays on its own
            return LiveTrafficManager(ScheduledFeed(open_replay_provider(self.replay_path)), record=True)
        return None

    def _route_lookup(self) -> RouteLookup:
        return RouteLookup(base_url=self.live_url) if self.live_url else RouteLookup()

    def _stop_live(self) -> None:
        if self.live_manager is not None:
            self.live_manager.stop()
            self.live_manager = None
        if self.core_routes is not None:
            self.core_routes.stop()
            self.core_routes = None

    def _make_scenario(self):
        self._stop_live()
        self.live_manager = self._make_live_manager()
        # the core looks the live flights' routes up itself (phase 0-6c4d, the user's choice)
        live = self.setup.traffic == "LIVE" and not self.separate_core
        self.core_routes = self._route_lookup() if live else None
        name = self.setup.scenario
        if name in WAO_IDS:
            self.setup.config.position = name
            return WAOTrainingScenario(config=self.setup.config, live_traffic=self.live_manager)
        if name == "WAO1-SCRIPT":
            return WAOScenario(position="WAO1", seed=self.setup.seed, live_traffic=self.live_manager)
        drill = name.removeprefix("DRILL-")
        return DrillScenario(drill=drill, position="WAO1", seed=self.setup.seed, live_traffic=self.live_manager)

    def _new_log_path(self) -> str:
        """Where a new session's log goes."""
        stamp = wallclock.strftime("%Y%m%d_%H%M%S")
        return os.path.join(self.log_dir, f"session_{self.scenario_name}_{stamp}.jsonl")

    def _log_header(self, plan) -> dict:
        """
        A session's log header, from its plan (scenario.session_plan.SessionPlan, None without one): the engine
        makes it once the scenario built the plan, before it announces the session (0-6c6f).
        """
        name = self.scenario_name
        return session_header(
            scenario=name,
            seed=self.setup.config.seed if name in WAO_IDS else self.setup.seed,
            position=(plan.trainee_position or None) if plan is not None else None,
            controller="AI" if self.setup.ai else "HUMAN",
            metadata={
                "civil_traffic": self.setup.traffic,
                "session": plan.session_config if plan is not None else None,
                "traffic_source": ATTRIBUTION if self.setup.traffic != "SIM" else None,
                "replay_of": self.replay_path if self.setup.traffic == "REPLAY" else None,
                "scoring": self.scoring,
            },
        )

    def _open_recorder(self) -> None:
        """
        The session's log: the whole log, or with the core in a process of its own the truth part beside it (the
        core writes the core part under the same name, recording.merge joins them; 0-6c6f).
        """
        if not self.record or self._log_path is None:
            return
        header = self.engine.record_header
        if header is None:
            header = self._log_header(self.plan)        # (a scenario with no plan: the engine made none)
        if self.separate_core:
            self.recorder = TruthPartRecorder(self._log_path, header=header)
        else:
            self.recorder = SessionRecorder(self._log_path, header=header)
        self.engine.recorder = self.recorder

    def _close_recorder(self) -> None:
        if self.recorder is not None:
            self.recorder.close(self.engine.result())
            self.recorder = None

    def close(self) -> None:
        """End the session (the log is closed, the live feed stopped)."""
        self._close_recorder()
        self._stop_live()

    def shutdown(self) -> None:
        """
        The simulator's process stops (python -m sim): the session ends on the bus too (its
        engine closed, SessionInfo withdrawn) and the status and setup are withdrawn, so a
        console sees no simulator rather than a frozen one.
        """

        self.close()
        if self.engine is not None:
            self.engine.close()
        if self._status_sent is not None:
            self.bus.dispose(topics.SIM_STATUS, v1.SimStatus(**self._status_sent))
            self._status_sent = None
        if self._setup_sent is not None:
            self.bus.dispose(topics.SIM_SETUP, v1.SimSetup(host=self.host_id[:24], setup_json=self._setup_sent))
            self._setup_sent = None

    def wait_for_live(self, timeout_s: float = 10.0) -> None:
        """Headless: wait for the live feed's first poll."""
        if self.live_manager is not None and self.live_manager.is_live:
            deadline = wallclock.time() + timeout_s
            while self.live_manager.status.polls == 0 and wallclock.time() < deadline:
                wallclock.sleep(0.1)

    # -- running ----------------------------------------------------------

    def is_finished(self) -> bool:
        return self.halted or self.engine.is_finished()

    def step(self, on_tick=None) -> bool:
        """One tick (none once the session is complete); `on_tick()` after it, e.g. the in-process console."""
        if self.halted or self.engine.is_finished():
            return False
        if self.replay is not None:
            self.replay.before_tick(self.engine)
        self.engine.tick()
        self.publish()
        if on_tick is not None:
            on_tick()
        return True

    def pump(self, dt: float, on_tick=None, advance: bool = True) -> int:
        """
        Carry out the SimControls that arrived, then run the ticks due after `dt` wall seconds
        at the speed (none while paused, or with `advance` False: the console's setup screen is
        open). The number of ticks run.
        """

        steps = self.poll(on_tick)
        if advance and not self.paused:
            self._accumulator += dt * self.speed
            while self._accumulator >= 1.0 and steps < MAX_STEPS and self.step(on_tick):
                self._accumulator -= 1.0
                steps += 1
        self.publish()
        return steps

    # -- control ------------------------------------------------------------

    def poll(self, on_tick=None) -> int:
        """Carry out the SimControls that arrived, in order; the ticks they ran (SC_STEP)."""
        steps = 0
        for message in self._controls.take():     # all of them first: a load clears the bus's queues
            request_id = message.request_id
            if request_id and request_id in self._handled:
                # sent again (no answer reached the console): its outcome again, not the request twice
                self._request = (request_id, *self._handled[request_id])
                self.publish_status(force=True)
                continue
            try:
                steps += self._apply(message, on_tick)
                self._request = (request_id, True, "")
            except Rejected as reason:
                self._request = (request_id, False, str(reason)[:64])
            except Exception as exc:  # noqa: BLE001 - a value outside the contract: refuse it, keep running
                self._request = (request_id, False, f"{type(exc).__name__}: {exc}"[:64])
            if request_id:
                self._handled[request_id] = self._request[1:]
                while len(self._handled) > HANDLED_KEPT:
                    self._handled.popitem(last=False)
            self.publish_status()                 # each request's outcome (its id), also in one batch
            self.publish_setup()
        return steps

    def _apply(self, message: v1.SimControl, on_tick) -> int:
        kind = message.kind
        if kind == K.SC_PAUSE:
            self.paused = True
        elif kind == K.SC_RESUME:
            self.paused = False
        elif kind == K.SC_STEP:
            if not self.paused:
                raise Rejected("step: not paused")
            return int(self.step(on_tick))
        elif kind == K.SC_SET_SPEED:
            if self.speed_locked:
                raise Rejected("live traffic runs in real time")
            if message.speed not in SPEEDS:
                raise Rejected(f"speed x{message.speed}")
            self.speed_index = SPEEDS.index(message.speed)
        elif kind == K.SC_RESET:
            self.load()
        elif kind == K.SC_LOAD:
            setup = SessionSetup.from_json(message.data_json)
            if self.replay is None and setup.scenario not in SCENARIOS:
                raise Rejected(f"scenario {setup.scenario}")
            if setup.config.difficulty not in DIFFICULTIES:
                raise Rejected(f"difficulty {setup.config.difficulty}")
            if setup.traffic == "REPLAY" and not self.replay_path:
                raise Rejected("traffic REPLAY: no recording")
            self.load(setup, resume=True)
        elif kind == K.SC_SET_TRAFFIC:
            if self.replay is not None:
                raise Rejected("replay: traffic from the log")
            if message.traffic not in ("SIM", "LIVE"):
                raise Rejected(f"traffic {message.traffic}")
            self.load(replace(self.setup, traffic=message.traffic))
        elif kind == K.SC_SET_AI:
            if not self.ai_available:
                raise Rejected("no AI WAO in this session")
            # to the agent inside the core, between ticks (0-6c5y); the setup says so once the core took it
            self.engine.set_ai(bool(message.enabled))
            self.setup.ai = bool(message.enabled)
            self._setup_json = self.setup.to_json()
            self._instructor_sent = None          # its notes change: the picture again, also paused
            if self.recorder is not None:
                self.recorder.note("AI_TOGGLED", self.engine.time, enabled=self.setup.ai)
        elif kind in (K.SC_SET_RUNWAY, K.SC_SET_WIND):
            self._instructor_aerodrome(message)
        elif kind == K.SC_NOTE:
            if message.note_kind not in NOTE_KINDS:
                raise Rejected(f"note {message.note_kind}")
            if self.recorder is not None:
                self.recorder.note(message.note_kind, self.engine.time, **json.loads(message.data_json or "{}"))
        else:
            raise Rejected(f"kind {kind}")
        return 0

    def _instructor_aerodrome(self, message: v1.SimControl) -> None:
        """The instructor sets a base's runway or wind (the environment, recorded as an event)."""
        simulated = self.engine.simulator.operations if self.engine is not None else None
        if self.halted or simulated is None:
            raise Rejected("no session")
        if message.base_id not in simulated.airspace.bases:
            raise Rejected(f"base {message.base_id}")
        world = self.engine.world
        if message.kind == K.SC_SET_RUNWAY:
            simulated.instructor_runway(world, message.base_id, message.runway or None)
        else:
            simulated.instructor_wind(world, message.base_id, message.wind_direction_deg % 360.0,
                                      max(0.0, message.wind_speed_kt))
        self.engine.take_between_ticks()

    # -- what the host publishes ----------------------------------------------

    def publish(self) -> None:
        self.publish_status()
        self.publish_setup()
        self.publish_instructor()

    def _status_values(self) -> dict:
        if self.is_finished():
            state = v1.SimRunState.SR_COMPLETE
        else:
            state = v1.SimRunState.SR_PAUSED if self.paused else v1.SimRunState.SR_RUNNING
        level, text = self._live_status()
        request_id, ok, note = self._request
        return {
            "host": self.host_id[:24], "state": state, "speed": self.speed, "speed_locked": self.speed_locked,
            "scenario": self.scenario_name[:32], "replay": self.replay is not None,
            "traffic": ("REPLAY" if self.replay is not None else self.setup.traffic)[:8],
            "ai_available": self.ai_available, "ai_enabled": self.ai_available and self.setup.ai,
            "recording": self.recorder is not None, "scoring": bool(self.engine.scoring_enabled),
            "live_level": level, "live_status": text[:48],
            "last_request_id": request_id[:32], "last_request_ok": ok, "last_request_note": note[:64],
        }

    def status(self) -> v1.SimStatus:
        return v1.SimStatus(**self._status_values())

    def _live_status(self) -> tuple[v1.LiveLevel, str]:
        """The ADS-B feed's state as the console shows it (its age in wall seconds)."""
        live = self.live_manager
        if live is None:
            return v1.LiveLevel.LIVE_NONE, ""
        status = live.status
        if status.ok and status.last_fetch is not None:
            age = wallclock.time() - status.last_fetch if live.is_live else 0.0
            text = f"ADS-B {len(live.tracked)} ac" + (f" {age:.0f}s" if live.is_live else "")
            return (v1.LiveLevel.LIVE_OK if age < 3 * self.live_interval_s else v1.LiveLevel.LIVE_STALE), text
        level = v1.LiveLevel.LIVE_STALE if status.message == "starting" else v1.LiveLevel.LIVE_FAILED
        return level, f"ADS-B {status.message}"

    def publish_status(self, force: bool = False) -> None:
        """SimStatus when it changed (a console reads it like a latched topic)."""
        values = self._status_values()
        if force or values != self._status_sent:
            self.bus.publish(topics.SIM_STATUS, v1.SimStatus(**values))
            self._status_sent = values

    def publish_setup(self, force: bool = False) -> None:
        """
        SimSetup when the running session's setup changed (a load, the AI switched): apart from
        SimStatus, which changes far more often, as it carries the whole day plan (0-4d3).
        """
        if force or self._setup_json is not self._setup_sent:
            self.bus.publish(topics.SIM_SETUP, v1.SimSetup(host=self.host_id[:24], setup_json=self._setup_json))
            self._setup_sent = self._setup_json

    def publish_instructor(self) -> None:
        """The instructor's picture of the tick, once, and only when someone reads it."""
        stamp = (id(self.engine), self.engine.clock.tick)
        if self.halted or stamp == self._instructor_sent or not self.bus.has_readers(topics.INSTRUCTOR):
            return
        self.bus.publish(topics.INSTRUCTOR, self.instructor_picture())
        self._instructor_sent = stamp

    def instructor_picture(self) -> v1.InstructorPicture:
        """
        The simulator's ground truth for the instructor (not the trainee's picture): the pairs in
        loss of separation (T17), the own route or holding fix of the flights the core names, the
        score, and the AI WAO's last reason per flight as the core sent it (0-6c5z).
        """

        engine = self.engine
        core = engine.simulator.core_view if engine is not None else None
        pairs, routes = [], []
        if core is not None:

            def label(aircraft_id: UUID) -> str:
                return (core.callsign(aircraft_id) or str(aircraft_id)[:8])[:16]

            pairs = [v1.TruthPair(label(c.first_aircraft_id), label(c.second_aircraft_id))
                     for c in engine.last_conflicts]
            for aircraft in engine.world.aircraft():
                route = self._truth_route(core, aircraft)
                if route is not None:
                    routes.append(route)
        notes = []
        if self.ai_available and self.setup.ai:     # the setting it sent the core (0-6c5y)
            notes = list(engine.simulator.ai_notes)     # what the core sent of its agents (0-6c5z)
        return v1.InstructorPicture(
            stamp=v1.Stamp(engine.clock.tick, engine.time), los=pairs, routes=routes,
            score=float(engine.scoring_engine.score) if engine.scoring_enabled else None, ai_notes=notes,
        )

    @staticmethod
    def _truth_route(core: CoreView, aircraft) -> v1.TruthRoute | None:
        callsign = core.callsign(aircraft.id) or core.sortie_callsign(aircraft.id)
        if callsign is None:
            return None
        location = aircraft.state.location
        lats, lons = [location.latitude], [location.longitude]
        navigation = aircraft.navigation
        if aircraft.nav_mode is NavMode.LNAV and isinstance(navigation, RouteNavigation):
            for leg in navigation.route.legs[navigation.current_leg_index:]:
                lats.append(leg.end.location.latitude)
                lons.append(leg.end.location.longitude)
        holding = aircraft.nav_mode is NavMode.HOLD and aircraft.holding is not None
        if len(lats) == 1 and not holding:
            return None
        fix = aircraft.holding.fix if holding else None
        return v1.TruthRoute(
            callsign=callsign[:16], lat_deg=lats, lon_deg=lons, holding=holding,
            hold_lat_deg=fix.latitude if fix is not None else 0.0, hold_lon_deg=fix.longitude if fix is not None else 0.0,
        )
