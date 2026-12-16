"""
Replay engine: rebuild a recorded session from its JSONL log.

Event sourcing by deterministic re-simulation: the log header holds
everything that defines the session (scenario, seed, WAO session
settings incl. the confirmed day flight plan); the events hold every
external input:

* DECISION_MADE                        - human and AI decisions,
* COMMAND_EXECUTED / COMMAND_REJECTED  - human and AI commands,
* ACTIVE_RUNWAY_CHANGED / WIND_CHANGED from the instructor,
* LIVE_TRAFFIC_SNAPSHOT                - real civil traffic.

The replay rebuilds the scenario, re-issues those inputs at their
ticks (no controllers run) and steps the deterministic simulation;
every other event, radar sweep and checkpoint is reproduced. verify()
compares the replay with the recorded radar sweeps and checkpoints.

The inputs go to the side that takes them live (phase 0-6c5n, user
decision 2026-12-17 "코어 쪽에서 직접"): the instructor's runway and wind
through the simulator (as a simulator host sends them), the recorded
staffing, decisions and commands straight into the core by
`CoreInputFeed`, which reads them from the log itself. Once the core
runs as a process of its own, that process runs the feed with the log
and the simulator process replays the instructor and the live traffic.

    session = ReplaySession("logs/session_WAO1_....jsonl")
    engine = session.run(until_time=1800)      # state at T+30 min
    report = session.verify()
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import (
    AcceptHandoffCommand, CancelCommitCommand, CommitCommand, OfferHandoffCommand, ReassignMOACommand,
)
from commands.navigation_commands import DirectToCommand, HoldCommand, ResumeNavigationCommand
from commands.speed_command import ResumeCruiseCommand, SpeedCommand
from commands.vertical_speed_command import VerticalSpeedCommand
from knowledge.aircraft import Aircraft
from knowledge.geodesy import distance_nm
from knowledge.location import Location
from knowledge.waypoint import Waypoint
from runtime.simulation_engine import SimulationEngine
from runtime.world import World

COMMANDS = {
    cls.__name__: cls
    for cls in (
        AltitudeCommand, HeadingCommand, SetIdentityCommand, AcceptHandoffCommand, OfferHandoffCommand,
        ReassignMOACommand, DirectToCommand, HoldCommand, ResumeNavigationCommand, ResumeCruiseCommand,
        SpeedCommand, VerticalSpeedCommand, CommitCommand, CancelCommitCommand,
    )
}
COMMAND_EVENTS = ("COMMAND_EXECUTED", "COMMAND_REJECTED")
WAO_IDS = ("WAO1", "WAO2", "WAO3", "WAO5", "WAO6")


@dataclass
class ReplayReport:
    radar_sweeps: int = 0
    tracks_compared: int = 0
    missing_tracks: int = 0
    max_position_error_nm: float = 0.0
    max_altitude_error_ft: float = 0.0
    seen_compared: int = 0
    max_seen_error_nm: float = 0.0
    checkpoints: int = 0
    checkpoint_mismatches: list = field(default_factory=list)
    commands_replayed: int = 0
    events_recorded: int = 0
    events_replayed: int = 0

    @property
    def ok(self) -> bool:
        return (
            self.missing_tracks == 0
            and self.max_position_error_nm < 0.05
            and self.max_altitude_error_ft < 5.0
            and self.max_seen_error_nm < 0.05
            and not self.checkpoint_mismatches
        )


class CoreInputFeed:
    """
    The core's side of a replay (phase 0-6c5n): the recorded staffing,
    decisions and commands, read from the log's events and put into the
    core engine at their ticks, as the consoles' and agents' inputs were
    taken live. It reads only the core's own state (its operations and
    world) to rebuild the commands, so it can run in a core process of its own.
    """

    def __init__(self, events: list[dict]) -> None:
        # by the tick they are applied before
        self.commands: dict[int, list[dict]] = {}
        self.decisions: dict[int, list[dict]] = {}
        self.staffing: dict[int, list[dict]] = {}
        for event in events:
            if event["kind"] == "DECISION_MADE":
                self.decisions.setdefault(event["tick"] - 1, []).append(event)
            elif event["kind"] == "CONTROLLER_STAFFED":
                self.staffing.setdefault(event["tick"] - 1, []).append(event)
            elif event["kind"] in COMMAND_EVENTS and event["data"].get("command") in COMMANDS:
                self.commands.setdefault(event["tick"] - 1, []).append(event)
        self.commands_replayed = 0

    def before_tick(self, core, tick: int) -> None:
        """The core's inputs due before `tick` (runtime.core_engine.CoreEngine)."""
        for record in self.staffing.get(tick, []):
            core.scheduled_staffing.append((record["data"]["position"], record["data"]["agent"]))
        for record in self.decisions.get(tick, []):
            from runtime.decision import Decision

            core.submit_decision(Decision.from_data(record["data"], record["tick"], record["time"]))
        for record in self.commands.get(tick, []):
            core.submit_command(self._command(core, record))
            self.commands_replayed += 1

    @staticmethod
    def _aircraft_id(core, callsign: str):
        # a run without flight plans shares the simulated world with its core (engine-level use: the
        # replay builds only sessions, whose core has a world of its own without aircraft)
        for aircraft in core.world.aircraft():
            if aircraft.callsign == callsign:
                return aircraft.id
        operations = core.world.operations
        if operations is None:
            return None
        planned = operations.aircraft_id_for(callsign)
        if operations.flight_known(planned):
            return planned
        # live traffic: the core's ADS-B flight with that callsign (its id is the address's, not a planned one)
        for flight in operations.adsb:
            if flight.callsign == callsign:
                return flight.flight_id
        return planned

    def _command(self, core, record: dict):
        data = record["data"]
        cls = COMMANDS[data["command"]]
        params = dict(data.get("params") or {})
        for key in ("fix",):
            value = params.get(key)
            if isinstance(value, dict):
                params[key] = Waypoint(identifier=value["identifier"], location=Location(value["lat"], value["lon"]))
            elif isinstance(value, str):
                params[key] = self._fix_by_name(core, value)
        command = cls(aircraft_id=self._aircraft_id(core, data.get("callsign") or record.get("target")),
                      issuer=record.get("source"), **params)
        command.origin = data.get("origin")
        if data.get("decision"):
            command.decision_id = data["decision"]
        return command

    @staticmethod
    def _fix_by_name(core, identifier: str) -> Waypoint:
        # the core's airspace: built from the session's plan (CoreEngine.open_session)
        operations = core.world.operations
        if operations is not None:
            airspace = operations.airspace
            for moa in airspace.moas.values():
                for fix in (moa.entry, moa.holding_fix):
                    if fix.identifier == identifier:
                        return fix
            for base in airspace.bases.values():
                if identifier in (base.icao, base.identifier):
                    return Waypoint(identifier=identifier, location=base.location)
        raise ValueError(f"cannot rebuild fix {identifier} (log schema 1.0)")


class ReplaySession:
    def __init__(self, path: str) -> None:
        self.path = path
        self.header: dict = {}
        self.footer: dict | None = None
        self.events: list[dict] = []
        self.radar: list[dict] = []
        self.checkpoints: list[dict] = []
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                kind = record.get("type")
                if kind == "header":
                    self.header = record
                elif kind == "event":
                    self.events.append(record)
                elif kind == "radar":
                    self.radar.append(record)
                elif kind == "checkpoint":
                    self.checkpoints.append(record)
                elif kind == "footer":
                    self.footer = record
        # the simulator's inputs by the tick they are applied before; the core's are the feed's
        self.instructor: dict[int, list[dict]] = {}
        for event in self.events:
            if event.get("source") == "INSTRUCTOR" and event["kind"] in ("ACTIVE_RUNWAY_CHANGED", "WIND_CHANGED"):
                self.instructor.setdefault(event["tick"], []).append(event)
        self.feed = CoreInputFeed(self.events)
        self.engine: SimulationEngine | None = None

    @property
    def commands_replayed(self) -> int:
        return self.feed.commands_replayed

    # -- building ---------------------------------------------------------

    @property
    def scenario_name(self) -> str:
        return self.header.get("scenario") or "WAO1"

    def _live_traffic(self):
        metadata = self.header.get("metadata") or {}
        if metadata.get("civil_traffic") in ("LIVE", "REPLAY") or any(
            e["kind"] == "LIVE_TRAFFIC_SNAPSHOT" for e in self.events
        ):
            from sim.live_traffic import LiveTrafficManager
            from traffic.feed import ScheduledFeed
            from traffic.providers import JsonlReplayProvider

            return LiveTrafficManager(ScheduledFeed(JsonlReplayProvider(self.path)))
        return None

    def build_scenario(self):
        name = self.scenario_name
        seed = self.header.get("seed")
        session = (self.header.get("metadata") or {}).get("session") or {}
        known = name in WAO_IDS or name in ("WAO1-SCRIPT", "WAO1", "DRILL-TRANSIT", "DRILL-CONFLICT")
        observation = session.get("observation", "IDEAL")       # a log without it was observed as IDEAL
        if known and observation != "RADAR_NET":
            raise ValueError(f"a session observed as {observation} cannot be replayed "
                             "(the IDEAL and single RADAR observations were retired, phase 0-6b4b)")
        live = self._live_traffic()
        if name in WAO_IDS and session.get("day_plan"):
            from operations.day_plan import DayPlan
            from scenario.sortie_plan import WAOSessionConfig
            from scenario.wao_training_scenario import WAOTrainingScenario

            plan = DayPlan.from_dict(session["day_plan"])
            config = WAOSessionConfig(
                position=session.get("position", name),
                difficulty=session.get("difficulty", "NORMAL"),
                start_clock_s=float(session.get("start_clock_s", _clock(session.get("start_clock", "09:00")))),
                duration_s=float(session.get("duration_s", 3600.0)),
                seed=int(session.get("seed", seed or 0)),
                observation=observation,
                day_plan=plan,
                encounters=bool(session.get("encounters", False)),
                encounter_params=session.get("encounter_params"),
                radar_sites=session.get("radar_sites"),
            )
            return WAOTrainingScenario(config=config, live_traffic=live)
        if name in ("WAO1-SCRIPT", "WAO1") or name in WAO_IDS:
            from scenario.wao_scenario import WAOScenario

            return WAOScenario(position=self.header.get("position") or "WAO1", seed=seed or 7, live_traffic=live,
                               radar_sites=session.get("radar_sites"))
        if name in ("DRILL-TRANSIT", "DRILL-CONFLICT"):
            from scenario.drill_scenario import DrillScenario

            return DrillScenario(drill=name.removeprefix("DRILL-"), position=self.header.get("position") or "WAO1",
                                 seed=7 if seed is None else seed, live_traffic=live,
                                 encounter_params=session.get("encounter_params") or {},
                                 observation=observation, radar_sites=session.get("radar_sites"))
        raise ValueError(f"scenario {name!r} cannot be replayed (the ARRIVAL / CONFLICT demos were retired, phase 0-3e)")

    def build_engine(self, bus=None) -> SimulationEngine:
        """A fresh engine for the log (on `bus`: a simulator host's bus that outlives it, 0-4d2)."""
        live = None
        scenario = self.build_scenario()
        live = getattr(scenario, "live_traffic", None)
        if live is not None:
            live.reset()
        self.engine = SimulationEngine(world=World(), scenario=scenario, bus=bus)
        self.engine.auto_staffing = False     # recorded CONTROLLER_STAFFED
        # sessions recorded before scoring could be switched off were scored
        self.engine.scoring_enabled = bool((self.header.get("metadata") or {}).get("scoring", True))
        self.feed.commands_replayed = 0
        return self.engine

    # -- stepping ---------------------------------------------------------

    def before_tick(self, engine) -> None:
        """
        Apply the recorded inputs due before the next tick: the instructor's
        through the simulator, then the core's by the feed (phase 0-6c5n).
        """

        tick = engine.clock.tick
        simulated = engine.simulator.operations
        for record in self.instructor.get(tick, []):
            # through the simulator, as the instructor set them live (phase 0-6c4c)
            data = record["data"]
            if record["kind"] == "WIND_CHANGED":
                simulated.instructor_wind(engine.world, data["base"], data["direction_deg"], data["speed_kt"])
            else:
                simulated.instructor_runway(engine.world, data["base"], data["active"] if data.get("manual") else None)
            engine.take_between_ticks()
        self.feed.before_tick(engine.core, tick)

    def step(self):
        engine = self.engine or self.build_engine()
        self.before_tick(engine)
        return engine.tick()

    def run(self, until_time: float | None = None, on_step=None) -> SimulationEngine:
        engine = self.build_engine()
        end = until_time if until_time is not None else float("inf")
        while not engine.is_finished() and engine.time < end:
            result = self.step()
            if on_step is not None:
                on_step(engine, result)
        return engine

    # -- verification -----------------------------------------------------

    def verify(self) -> ReplayReport:
        report = ReplayReport(events_recorded=len(self.events))
        radar = {round(r["time"], 3): r for r in self.radar}
        checkpoints = {round(c["time"], 3): c for c in self.checkpoints}
        last_time = max([r["time"] for r in self.radar] + [c["time"] for c in self.checkpoints] + [0.0])
        replayed_events = [0]

        def compare(engine, result):
            replayed_events[0] += sum(1 for e in result.events if getattr(e, "kind", None))
            t = round(engine.time, 3)
            sweep = radar.get(t)
            if sweep is not None:
                report.radar_sweeps += 1
                live = [a for a in engine.world.aircraft() if isinstance(a, Aircraft)]
                by_id = {str(a.id): a for a in live}
                by_callsign = {a.callsign: a for a in live}
                for track in sweep["tracks"]:
                    # schema >= 1.4 tracks carry the stable id; older logs only the callsign
                    aircraft = by_id.get(track.get("id")) or by_callsign.get(track["callsign"])
                    if aircraft is None:
                        report.missing_tracks += 1
                        continue
                    report.tracks_compared += 1
                    loc = aircraft.state.location
                    error = distance_nm(loc, Location(track["lat"], track["lon"]))
                    report.max_position_error_nm = max(report.max_position_error_nm, error)
                    report.max_altitude_error_ft = max(report.max_altitude_error_ft,
                                                       abs(round(loc.altitude) - track["alt_ft"]))
                    seen = track.get("seen")
                    observation = engine.last_observation
                    if seen and observation is not None and aircraft.id in observation.aircraft_states:
                        mine = observation.aircraft_states[aircraft.id].location
                        report.seen_compared += 1
                        report.max_seen_error_nm = max(
                            report.max_seen_error_nm, distance_nm(mine, Location(seen["lat"], seen["lon"])))
            checkpoint = checkpoints.get(t)
            if checkpoint is not None:
                report.checkpoints += 1
                from recording.session_recorder import checkpoint_record

                mine = checkpoint_record(engine)
                if mine["operations"] != checkpoint["operations"]:
                    report.checkpoint_mismatches.append((t, "operations"))
                if "relationships" in checkpoint and mine["relationships"] != checkpoint["relationships"]:
                    report.checkpoint_mismatches.append((t, "relationships"))
                if "flights" in checkpoint and mine["flights"] != checkpoint["flights"]:
                    report.checkpoint_mismatches.append((t, "flights"))
                ours_by_id = {a["id"]: a for a in mine["aircraft"]}
                ours = {a["callsign"]: a for a in mine["aircraft"]}
                for a in checkpoint["aircraft"]:
                    # by id: real traffic can carry the same callsign twice
                    b = ours_by_id.get(a.get("id")) or ours.get(a["callsign"])
                    if b is None or abs(a["lat"] - b["lat"]) > 1e-5 or abs(a["lon"] - b["lon"]) > 1e-5 \
                            or a["nav_mode"] != b["nav_mode"] or a["target_alt"] != b["target_alt"]:
                        report.checkpoint_mismatches.append((t, a["callsign"]))

        self.run(until_time=last_time + 1e-6, on_step=compare)
        report.commands_replayed = self.commands_replayed
        report.events_replayed = replayed_events[0]
        return report


def _clock(text: str) -> float:
    hh, mm = (int(v) for v in text.split(":"))
    return hh * 3600.0 + mm * 60.0
