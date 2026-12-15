"""
The strip bay's day plan (phase 0-4b3): built from the bus (day plan,
strips, MOA board, system tracks, events) and the static airspace, it
shows what the core-side view shows, except that a track whose speed is
not estimated yet shows no ETA (it keeps its place in the MOA queue).
"""

import pytest

from bus import topics
from console.day_plan import build_day_plan
from console.picture import ConsolePicture
from controller.rule_based_wao import RuleBasedWAO
from operations.flight_plan import build_flight_plan
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def session(position="WAO1", difficulty="SURGE", seed=4) -> tuple[SimulationEngine, ConsolePicture]:
    config = WAOSessionConfig(position=position, difficulty=difficulty, seed=seed)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config, live_traffic=None))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])     # the AI works the sorties
    picture = ConsolePicture(engine.bus)        # created after the session start: the plan is latched
    picture.update()
    return engine, picture


def _strip_key(strip, airborne):
    return (strip.callsign, strip.phase, strip.assigned_moa, strip.kind, strip.owner, strip.base_icao,
            strip.takeoff_time, strip.destination_icao, airborne)


def _bar_key(bar):
    return (bar.callsign, bar.kind, bar.own, bar.start is None, round(bar.end or -1),
            round(bar.overrun_from or -1))


@pytest.fixture(scope="module")
def run():
    """Two SURGE sessions; the console's view checked against the core-side view every 10 ticks."""

    seen = {"mismatch": [], "unknown_eta": 0, "phases": set(), "first": None}
    for position, seed in (("WAO1", 4), ("WAO2", 7)):
        engine, picture = session(position, seed=seed)
        seen["first"] = seen["first"] or build_day_plan(picture, engine.world.operations.airspace)
        _compare(engine, picture, seen)
    return seen


def _compare(engine, picture, seen) -> None:
    for tick in range(1800):
        engine.tick()
        picture.update()
        if tick % 10:
            continue
        ops = engine.world.operations
        observation = engine.last_observation
        core = build_flight_plan(ops, engine.world, engine.time,
                                 observed=observation.aircraft_states if observation else None)
        console = build_day_plan(picture, ops.airspace)
        seen["phases"] |= {s.phase for s in console.strips}
        seen["extended"] = seen.get("extended", 0) + sum(
            1 for bars in console.timeline.values() for b in bars if b.overrun_from is not None)
        expected = sorted(_strip_key(s, s.aircraft_id is not None) for s in core.strips)
        got = sorted(_strip_key(s, s.airborne) for s in console.strips)
        if expected != got:
            seen["mismatch"].append((tick, "strips", set(expected) ^ set(got)))
        unknown = {s.callsign for s in console.strips
                   if (track := picture.track_of(s.callsign)) is not None and not track.velocity_known}
        by_callsign = {s.callsign: s for s in core.strips}
        for strip in console.strips:
            old = by_callsign[strip.callsign]
            if strip.callsign in unknown:
                seen["unknown_eta"] += strip.eta is None and old.eta is not None
                continue
            for name in ("eta", "entry_time", "end_time", "expected_wait_s"):
                a, b = getattr(old, name), getattr(strip, name)
                if (a is None) != (b is None) or (a is not None and abs(a - b) > 1.0):
                    seen["mismatch"].append((tick, strip.callsign, name, a, b))
            if old.overrun_reported != strip.extended:
                seen["mismatch"].append((tick, strip.callsign, "extended"))
        if not unknown:
            timeline = {m: [_bar_key(b) for b in bars] for m, bars in console.timeline.items()}
            if timeline != {m: [_bar_key(b) for b in bars] for m, bars in core.timeline.items()}:
                seen["mismatch"].append((tick, "timeline"))


def test_the_strip_bay_shows_what_the_core_side_view_shows(run) -> None:
    assert not run["mismatch"][:5]
    assert {"SCHED", "WAO", "WC"} <= run["phases"]
    assert run["extended"] > 0          # a reported MOA extension (MOA_DELAY_REPORTED) is drawn


def test_sorties_not_yet_airborne_come_from_the_day_plan(run) -> None:
    first = run["first"]
    assert first.strips and all(s.phase == "SCHED" and not s.airborne for s in first.strips)
    assert all(s.eta is not None for s in first.strips if s.kind != "TRANSIT")


def test_a_track_without_a_speed_has_no_eta(run) -> None:
    assert run["unknown_eta"] > 0


def test_background_sorties_are_on_the_board_not_on_the_strips() -> None:
    engine, picture = session()
    ops = engine.world.operations
    background = {s.callsign for s in ops.sorties.values() if s.initial_moa_occupant}
    assert background and {c for c, p in picture.plans.items() if p.background} == background
    view = build_day_plan(picture, ops.airspace)
    assert not background & {s.callsign for s in view.strips}
    occupied = [b for bars in view.timeline.values() for b in bars if b.kind == "OCCUPIED"]
    assert all(not b.own for b in occupied if b.callsign in background)


def test_a_reset_publishes_the_new_sessions_plan_only() -> None:
    engine, picture = session()
    before = set(picture.plans)
    engine.scenario.config.seed = 11                 # another day plan
    engine.reset()
    picture.update()
    after = {s.callsign for s in engine.world.operations.sorties.values()}
    assert before and after and before - after
    assert set(picture.plans) == after
    late = ConsolePicture(engine.bus)
    late.update()
    assert set(late.plans) == after


def test_military_plans_are_not_filed_as_civil_flights() -> None:
    engine, _ = session()
    ops = engine.world.operations
    civil = list(ops.civil_flights)
    engine.tick()
    assert [f.callsign for f in ops.civil_flights[:len(civil)]] == [f.callsign for f in civil]
    assert not {f.callsign for f in ops.civil_flights} & set(ops.sorties)
    assert engine.bus.has_readers(topics.DAY_PLAN)
