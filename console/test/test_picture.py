"""
The console picture (phase 0-4): built from the bus only, it matches the
core's own state tick by tick.
"""

import ast
from dataclasses import fields, replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from bus import topics, v1
from console.picture import ConsolePicture
from controller.rule_based_wao import RuleBasedWAO
from operations.flight_data import moa_state, strip_for
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario

ROOT = Path(__file__).resolve().parents[2]


def drill_engine(drill="CONFLICT") -> SimulationEngine:
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill=drill))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
    return engine


def core_strips(ops) -> dict:
    strips = [strip_for(ops, flight) for flight in ops.handoff.owners() if not ops.flight_ended(flight)]
    return {strip.callsign: strip for strip in strips}


@pytest.fixture(scope="module")
def run():
    """A CONFLICT drill with the AI, the picture checked against the core every tick."""

    engine = drill_engine()
    picture = ConsolePicture(engine.bus)
    seen = {"strips": set(), "alerts": set(), "unknown_velocity": set(), "mismatch": []}
    while not engine.is_finished():
        engine.tick()
        picture.update()
        ops = engine.world.operations
        tracker = engine.observation_model.tracker
        if picture.time_s != engine.time:
            seen["mismatch"].append(("time", engine.time))
        if picture.strips != core_strips(ops):
            seen["mismatch"].append(("strips", engine.time))
        if picture.moas != {moa: moa_state(ops, moa) for moa in ops.board.moa_ids()}:
            seen["mismatch"].append(("moas", engine.time))
        core_tracks = {t.track_number: t for t in tracker.tracks.values()}
        if set(picture.tracks) != set(core_tracks) or any(
            (p.latitude, p.longitude, p.altitude_ft, p.callsign, p.velocity_known)
            != (core_tracks[n].latitude, core_tracks[n].longitude, core_tracks[n].altitude_ft,
                core_tracks[n].callsign, core_tracks[n].velocity_known)
            for n, p in picture.tracks.items()
        ):
            seen["mismatch"].append(("tracks", engine.time))
        seen["strips"] |= set(picture.strips)
        seen["alerts"] |= {frozenset(pair) for pair in picture.alert_pairs()}
        seen["unknown_velocity"] |= {t.callsign for t in picture.tracks.values() if not t.velocity_known}
    return engine, picture, seen


def test_the_picture_matches_the_core_every_tick(run) -> None:
    _, _, seen = run
    assert seen["mismatch"] == []
    assert {"FALCON01", "ENC01"} <= seen["strips"]


def test_the_picture_shows_the_stca_alert_of_the_encounter(run) -> None:
    _, _, seen = run
    assert frozenset({"FALCON01", "ENC01"}) in seen["alerts"]


def test_a_new_track_says_its_speed_is_not_known_yet(run) -> None:
    _, picture, seen = run
    assert "FALCON01" in seen["unknown_velocity"]
    track = picture.track_of("FALCON01")
    assert track is not None and track.velocity_known and track.ground_speed_kt > 100


def test_a_console_started_late_gets_the_session_and_the_radar_sites() -> None:
    engine = drill_engine()
    for _ in range(5):
        engine.tick()

    picture = ConsolePicture(engine.bus)
    picture.update()

    assert picture.trainee_position == "WAO1"
    assert picture.config["drill"] == "CONFLICT" and picture.config["observation"] == "RADAR_NET"
    assert len(picture.sensors) == len(engine.observation_model.sites)
    assert picture.site_code(*next(iter(picture.sensors))) is not None
    engine.tick()                          # the time is not kept for late readers: it comes with the next tick
    picture.update()
    assert picture.time_s == engine.time


def test_a_reset_starts_the_picture_again() -> None:
    engine = drill_engine("CONFLICT")
    picture = ConsolePicture(engine.bus)
    while picture.track_of("FALCON01") is None:
        engine.tick()
        picture.update()
    assert picture.strips
    for _ in range(200):                   # messages the console has not read yet when the reset comes
        engine.tick()

    engine.reset()
    picture.update()

    assert picture.session is not None
    assert picture.tracks == {} and picture.strips == {} and picture.alerts == {} and picture.time_s == 0.0
    for _ in range(5):
        engine.tick()
        picture.update()
    assert picture.strips == core_strips(engine.world.operations) == {}


# static reference data and geometry the console uses like the core (a position, distances,
# the type performance table), and the loaders of the data files both sides read (airspace,
# chart, ADIZ, runways, radar sites: console.statics), 0-4d
STATIC = {
    "knowledge.location", "knowledge.geodesy", "knowledge.aircraft_performance",
    "operations.data.korea_mcrc", "operations.adiz", "operations.runway", "operations.radar_sites",
}


def test_the_console_imports_nothing_but_the_bus() -> None:
    for path in (ROOT / "console").glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                allowed = node.module.split(".")[0] in {"bus", "console", "__future__", "json", "collections", "dataclasses", "functools", "typing"}
                assert allowed or node.module in STATIC, (path.name, node.module)
            elif isinstance(node, ast.Import):
                assert all(a.name.split(".")[0] in {"json", "math", "secrets", "time"} for a in node.names), path.name


def test_the_strip_of_an_ended_flight_leaves_the_picture() -> None:
    engine = drill_engine("TRANSIT")
    picture = ConsolePicture(engine.bus)
    while "FALCON01" not in picture.strips:
        engine.tick()
        picture.update()
    ops = engine.world.operations

    ops.ended_flights.add(ops.aircraft_id_for("FALCON01"))     # as when the core ends the flight
    engine.tick()
    picture.update()

    assert "FALCON01" not in picture.strips
    assert ops.flight_data.disposed == 1
    # its end stays for a console that joins later (FlightEnded, 0-4d3): no strip, yet not to come
    assert "FALCON01" in picture.ended
    late = ConsolePicture(engine.bus)
    late.update()
    assert "FALCON01" in late.ended and "FALCON01" not in late.strips
    # the session's end withdraws it
    engine.close()
    picture.update()
    assert "FALCON01" not in picture.ended


def test_an_ideal_picture_publishes_system_tracks_too() -> None:
    # phase 0-4b: sessions without the core's tracker (WAO1-SCRIPT, older IDEAL logs) still reach the console
    from bus import v1
    from scenario.wao_scenario import WAOScenario

    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    picture = ConsolePicture(engine.bus)
    for _ in range(120):
        engine.tick()
    picture.update()
    observed = engine.last_observation.aircraft_states
    assert engine.observation_model.name == "IDEAL" and observed
    assert len(picture.tracks) == len(observed)
    ops = engine.world.operations
    assert {t.callsign for t in picture.tracks.values()} == {ops.callsign_for(f) for f in observed}
    assert all(t.source == v1.TrackSource.TRACK_IDEAL.value and t.velocity_known for t in picture.tracks.values())
    numbers = {t.callsign: t.track_number for t in picture.tracks.values()}
    engine.tick()
    picture.update()
    assert all(numbers[t.callsign] == t.track_number for t in picture.tracks.values() if t.callsign in numbers)


class _Queue:
    """A reader holding given samples (as a DDS reader's queue would)."""

    def __init__(self, samples: list) -> None:
        self.samples = samples

    def take(self) -> list:
        samples, self.samples = self.samples, []
        return samples

    def close(self) -> None:
        self.samples = []


def _written(message, ns: int):
    message.sample_info = SimpleNamespace(source_timestamp=ns)    # as DDS gives it
    return message


def test_the_old_sessions_leftovers_are_dropped() -> None:
    # 0-4d3, DDS: a load while the console's queues still hold the old session's tracks, time and
    # events (or a late console reading their history): what was written before the new
    # SessionInfo is not the new session's
    engine = drill_engine()
    readers = {topic: engine.bus.reader(topic) for topic in (topics.SYSTEM_TRACKS, topics.TIME, topics.EVENTS)}
    session = engine.bus.reader(topics.SESSION).take()[-1]
    for _ in range(70):
        engine.tick()
    batch, sync, events = (readers[topics.SYSTEM_TRACKS].take()[-1], readers[topics.TIME].take()[-1],
                           readers[topics.EVENTS].take())
    assert batch.stamp.tick == 70 and batch.track_number and events
    engine.close()
    picture = ConsolePicture(engine.bus)
    new_batch = replace(batch, stamp=v1.Stamp(tick=1, time_s=1.0),
                        **{f.name: [] for f in fields(batch) if f.name != "stamp"})   # no tracks yet
    picture._session = _Queue([_written(session, 200)])
    picture._tracks = _Queue([_written(batch, 100), _written(new_batch, 300)])
    picture._time = _Queue([_written(sync, 150)])
    picture._events = _Queue([_written(event, 120) for event in events])
    picture.update()
    assert picture.tick == 1 and not picture.tracks and not picture.events
    assert [time_s for time_s, _tracks in picture.take_batches()] == [1.0]
