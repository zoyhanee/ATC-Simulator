"""
Event-driven session log: ids / causes, state-change and command
lifecycle events, checkpoints, deterministic replay.
"""

import json

import pytest

from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.identity_command import SetIdentityCommand
from commands.mcrc_commands import AcceptHandoffCommand
from commands.navigation_commands import DirectToCommand
from commands.speed_command import SpeedCommand
from controller.rule_based_wao import RuleBasedWAO
from operations.runway import SurfaceWind
from recording.session_recorder import SessionRecorder
from replay.replay_session import ReplaySession
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario

H = 3600.0


def record(path, scenario, *, ai=True, until=None, name="WAO1", script=None):
    engine = SimulationEngine(world=World(), scenario=scenario)
    ops = engine.operations
    if ai:
        engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
    engine.recorder = SessionRecorder(
        str(path), scenario=name, seed=getattr(scenario, "seed", None) or getattr(getattr(scenario, "config", None), "seed", None),
        position=ops.trainee_position, controller="TEST", metadata={"session": ops.session_config},
        checkpoint_interval_s=120.0,
    )
    end = until if until is not None else float("inf")
    while not engine.is_finished() and engine.time < end:
        if script is not None:
            script(engine)
        engine.tick()
    engine.recorder.close(engine.result())
    return engine


def events(path):
    return [json.loads(line) for line in open(path) if '"type": "event"' in line]


def test_ai_session_replays_exactly(tmp_path) -> None:
    path = tmp_path / "ai.jsonl"
    cfg = WAOSessionConfig(position="WAO6", difficulty="HARD", start_clock_s=13 * H, duration_s=2400, seed=3)
    record(path, WAOTrainingScenario(config=cfg), name="WAO6")
    report = ReplaySession(str(path)).verify()
    assert report.ok, report
    assert report.radar_sweeps > 500 and report.checkpoints >= 15
    assert report.events_replayed == report.events_recorded
    ids = [e["id"] for e in events(path)]
    assert len(ids) == len(set(ids)) and all("." in i for i in ids)


def test_human_commands_and_instructor_inputs_replay(tmp_path) -> None:
    path = tmp_path / "human.jsonl"
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=1500, seed=3)
    state = {"done": set()}

    def script(engine):
        ops = engine.operations
        t = engine.time
        if t == 200 and "wind" not in state["done"]:
            state["done"].add("wind")
            ops.set_wind(engine.core_world, "SEOSAN", SurfaceWind(200.0, 15.0))
            ops.set_active_runway(engine.core_world, "SUWON", "33L", source="INSTRUCTOR")
        for aircraft in list(engine.world.aircraft()):
            cs = aircraft.callsign
            if ops.handoff.offered_to(aircraft.id) == "WAO1" and ("acc", cs) not in state["done"]:
                state["done"].add(("acc", cs))
                engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft.id, issuer="WAO1"))
            elif ops.handoff.owner(aircraft.id) == "WAO1" and ("clr", cs) not in state["done"]:
                state["done"].add(("clr", cs))
                for command in (
                    HeadingCommand(aircraft_id=aircraft.id, heading=(aircraft.state.heading + 60) % 360, turn_direction="L", issuer="WAO1"),
                    AltitudeCommand(aircraft_id=aircraft.id, altitude=22000.0, issuer="WAO1"),
                    SpeedCommand(aircraft_id=aircraft.id, mach=0.8, issuer="WAO1"),
                    SetIdentityCommand(aircraft_id=aircraft.id, code="I", issuer="WAO1"),
                ):
                    command.origin = "HUMAN"
                    engine.submit_command(command)
            elif ("dct", cs) not in state["done"] and ("clr", cs) in state["done"] and t % 300 == 0:
                state["done"].add(("dct", cs))
                moa = ops.airspace.moas[ops.sortie_for(aircraft.id).assigned_moa]
                engine.submit_command(DirectToCommand(aircraft_id=aircraft.id, fix=moa.entry, issuer="WAO1"))

    record(path, WAOTrainingScenario(config=cfg), ai=False, script=script)
    log = events(path)
    assert any(e["kind"] == "WIND_CHANGED" and e["source"] == "INSTRUCTOR" for e in log)
    report = ReplaySession(str(path)).verify()
    assert report.ok, report
    assert report.commands_replayed == sum(1 for e in log if e["kind"].startswith("COMMAND_") and e["kind"] in ("COMMAND_EXECUTED", "COMMAND_REJECTED"))


def test_the_core_inputs_are_fed_from_the_core_alone(tmp_path) -> None:
    """
    Phase 0-6c5n (user decision "코어 쪽에서 직접"): the recorded staffing,
    decisions and commands go into the core by the replay's core feed,
    which reads only the core engine (a core process of its own has no
    simulator); the session still replays exactly.
    """

    path = tmp_path / "ai.jsonl"
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=900, seed=3)
    record(path, WAOTrainingScenario(config=cfg))
    session = ReplaySession(str(path))
    feed_before_tick = session.feed.before_tick
    seen = set()

    class CoreOnly:
        """The core engine's parts the feed may use; anything else fails the test."""

        def __init__(self, core) -> None:
            self._core = core

        def __getattr__(self, name):
            assert name in ("world", "scheduled_staffing", "submit_decision", "submit_command"), name
            seen.add(name)
            return getattr(self._core, name)

    def core_only(core, tick):
        assert not list(core.world.aircraft())          # the session's core has no simulated aircraft
        feed_before_tick(CoreOnly(core), tick)

    session.feed.before_tick = core_only
    report = session.verify()
    assert report.ok, report
    assert report.commands_replayed > 0 and {"submit_decision", "submit_command"} <= seen


def test_a_command_on_live_traffic_replays_on_the_same_flight(tmp_path) -> None:
    """
    Phase 0-6c5n: the core feed finds a live ADS-B flight by its callsign
    among the core's ADS-B flights (its id is the address's, not a planned one).
    """

    from sim.live_traffic import LiveTrafficManager
    from traffic.feed import ScheduledFeed
    from traffic.test.test_live_traffic import SAMPLE, FakeProvider

    class LiveFeed(ScheduledFeed):
        live = True

    path = tmp_path / "live.jsonl"
    manager = LiveTrafficManager(LiveFeed(FakeProvider([SAMPLE]), interval_s=10.0), clock=lambda: 1000.0)
    engine = SimulationEngine(world=World(), scenario=WAOScenario(live_traffic=manager))
    engine.recorder = SessionRecorder(str(path), scenario="WAO1", seed=7, position="WAO1", controller="HUMAN",
                                      metadata={"civil_traffic": "LIVE", "session": engine.operations.session_config})
    for _ in range(30):
        if engine.time == 15:
            flight = next(f for f in engine.operations.adsb if f.callsign == "QTR807")
            command = SetIdentityCommand(aircraft_id=flight.flight_id, code="F", issuer="WAO1")
            command.origin = "HUMAN"
            engine.submit_command(command)
        engine.tick()
    engine.recorder.close(engine.result())
    recorded = [(e["kind"], e["data"].get("callsign"), e["data"].get("aircraft_id"))
                for e in events(path) if e["kind"].startswith("COMMAND_")]
    assert recorded[0][:2] == ("COMMAND_EXECUTED", "QTR807")

    session = ReplaySession(str(path))
    replayed = []
    session.run(on_step=lambda _, result: replayed.extend(
        (e.kind, e.data.get("callsign"), e.data.get("aircraft_id"))
        for e in result.events if getattr(e, "kind", "").startswith("COMMAND_")))
    assert replayed == recorded and session.commands_replayed >= 1


def test_scripted_scenario_replays(tmp_path) -> None:
    path = tmp_path / "script.jsonl"
    record(path, WAOScenario(seed=7), name="WAO1-SCRIPT")
    assert ReplaySession(str(path)).verify().ok


def test_a_session_observed_as_ideal_is_not_replayed(tmp_path) -> None:
    """Phase 0-6b4b (T19): a log without the radar observation (before the retirement: IDEAL) is refused."""
    path = tmp_path / "script.jsonl"
    record(path, WAOScenario(seed=7), name="WAO1-SCRIPT", until=5.0)
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    lines[0]["metadata"]["session"] = None                  # as a WAO1-SCRIPT log recorded before phase 0-6b4b
    old = tmp_path / "old.jsonl"
    old.write_text("".join(json.dumps(line) + "\n" for line in lines))
    with pytest.raises(ValueError, match="observed as IDEAL cannot be replayed"):
        ReplaySession(str(old)).build_engine()


def test_command_causes_turn_and_completion(tmp_path) -> None:
    path = tmp_path / "cause.jsonl"
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=900, seed=3)
    done = set()

    def script(engine):
        ops = engine.operations
        for aircraft in list(engine.world.aircraft()):
            if ops.handoff.offered_to(aircraft.id) == "WAO1" and aircraft.id not in done:
                done.add(aircraft.id)
                engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft.id, issuer="WAO1"))
                heading = (aircraft.state.heading + 90) % 360
                engine.submit_command(HeadingCommand(aircraft_id=aircraft.id, heading=heading, issuer="WAO1"))

    record(path, WAOTrainingScenario(config=cfg), ai=False, script=script)
    log = events(path)
    heading_cmd = next(e for e in log if e["kind"] == "COMMAND_EXECUTED" and e["data"]["command"] == "HeadingCommand")
    chain = [e["kind"] for e in log if e.get("cause") == heading_cmd["id"]]
    assert chain[:3] == ["TURN_STARTED", "HEADING_CHANGED", "COMMAND_COMPLETED"]
    turn = next(e for e in log if e.get("cause") == heading_cmd["id"] and e["kind"] == "TURN_STARTED")
    assert turn["target"] == heading_cmd["target"]
    kinds = {e["kind"] for e in log}
    assert {"CLIMB_STARTED", "ALTITUDE_CHANGED", "SPEED_CHANGED"} <= kinds
    checkpoints = [json.loads(line) for line in open(path) if '"type": "checkpoint"' in line]
    assert checkpoints and checkpoints[0]["operations"]["trainee_position"] == "WAO1"
    assert {"lat", "target_hdg", "nav_mode", "cruise_speed"} <= set(checkpoints[-1]["aircraft"][0])


def test_superseded_command(tmp_path) -> None:
    path = tmp_path / "sup.jsonl"
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=900, seed=3)
    done = set()

    def script(engine):
        ops = engine.operations
        for aircraft in list(engine.world.aircraft()):
            if ops.handoff.offered_to(aircraft.id) == "WAO1" and aircraft.id not in done:
                done.add(aircraft.id)
                engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft.id, issuer="WAO1"))
                engine.submit_command(AltitudeCommand(aircraft_id=aircraft.id, altitude=30000.0, issuer="WAO1"))
                engine.submit_command(AltitudeCommand(aircraft_id=aircraft.id, altitude=20000.0, issuer="WAO1"))

    record(path, WAOTrainingScenario(config=cfg), ai=False, script=script)
    log = events(path)
    first, second = [e for e in log if e["kind"] == "COMMAND_EXECUTED" and e["data"]["command"] == "AltitudeCommand"][:2]
    superseded = next(e for e in log if e["kind"] == "COMMAND_SUPERSEDED")
    assert superseded["cause"] == first["id"] and superseded["data"]["superseded_by"] == second["id"]
