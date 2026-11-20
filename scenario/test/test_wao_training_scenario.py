"""
Configurable WAO sessions: positions, sortie rates, difficulty.
"""

import random
from statistics import mean

import pytest

from controller.rule_based_wao import RuleBasedWAO
from operations.data.korea_mcrc import WAO_MOA_POOLS, build_airspace, wao_view
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_generator import generate_schedule
from scenario.sortie_plan import (
    HOURLY_PROFILE,
    WAOSessionConfig,
    base_rate,
    default_daily,
    in_flying_window,
    national_rate,
    profile_total,
    sorties_between,
)
from scenario.wao_training_scenario import WAOTrainingScenario
from ui.setup_screen import expected_in_session

POSITIONS = ["WAO1", "WAO2", "WAO3", "WAO5", "WAO6"]


def test_daily_profile() -> None:
    # 720 sorties a day, waves peaking near 100/h, lunch / dinner gaps
    assert profile_total() == pytest.approx(720.0)
    assert max(HOURLY_PROFILE.values()) == 100
    assert national_rate(12.5 * 3600) <= 5 and national_rate(18.5 * 3600) <= 5
    assert national_rate(6.5 * 3600) == 0 and national_rate(22 * 3600) == 0
    # NORMAL 475 / day (450-500), SURGE 720 / day, shared by 11 bases
    assert default_daily(["A", "B"], "NORMAL") == {"A": 43.0, "B": 43.0}
    assert default_daily(["A"], "SURGE") == {"A": 65.0}
    assert default_daily(["A"], "EASY")["A"] < default_daily(["A"], "HARD")["A"] < 65.0
    assert sorties_between(43.0, 10 * 3600, 11 * 3600) * 11 == pytest.approx(65.7, abs=0.1)
    # 11 bases x 65 / day: a base peaks at ~9 sorties / h
    assert base_rate(65.0, 10 * 3600) == pytest.approx(9.03, abs=0.01)
    assert sorties_between(65.0, 7 * 3600, 21.5 * 3600) == pytest.approx(65.0)


@pytest.mark.parametrize("position", POSITIONS)
def test_every_position_has_its_moa_board_and_view(position) -> None:
    airspace = build_airspace(WAO_MOA_POOLS[position])
    assert set(airspace.moas) == set(WAO_MOA_POOLS[position])
    lat, lon, width, height = wao_view(airspace, position)
    for base_id in airspace.wao_positions[position].base_ids:
        base = airspace.bases[base_id].location
        assert abs(base.latitude - lat) * 60 < height / 2
    assert 33.0 < lat < 39.0 and 124.0 < lon < 131.0


@pytest.mark.parametrize("start_h,hours", [(9, 2), (12, 1), (14, 3)])
def test_generated_volume_follows_the_profile(start_h, hours) -> None:
    airspace = build_airspace(WAO_MOA_POOLS["WAO6"])
    daily = {"YECHEON": 80.0, "DAEGU": 80.0, "SACHEON": 80.0}
    start, duration = start_h * 3600.0, hours * 3600.0
    expected = 3 * sorties_between(80.0, start, start + duration - 600.0)
    counts = [
        generate_schedule(airspace, "WAO6", daily, "NORMAL", start, duration, random.Random(seed)).aircraft_count()
        for seed in range(40)
    ]
    assert mean(counts) == pytest.approx(expected, rel=0.15, abs=1.0)


def test_lunch_gap_has_almost_no_takeoffs() -> None:
    airspace = build_airspace(WAO_MOA_POOLS["WAO1"])
    schedule = generate_schedule(airspace, "WAO1", {"SEOSAN": 65, "SUWON": 65}, "NORMAL", 11 * 3600, 3 * 3600, random.Random(3))
    by_hour = [0, 0, 0]
    for sortie in schedule.own:
        by_hour[int(sortie.takeoff_time // 3600)] += 1
    assert by_hour[1] <= 1 < by_hour[0] and by_hour[1] < by_hour[2]


def test_no_takeoffs_outside_the_flying_window() -> None:
    airspace = build_airspace(WAO_MOA_POOLS["WAO1"])
    start = 20 * 3600.0
    schedule = generate_schedule(airspace, "WAO1", {"SEOSAN": 150, "SUWON": 150}, "HARD", start, 4 * 3600, random.Random(1))
    assert schedule.own
    assert all(in_flying_window(start + s.takeoff_time) for s in schedule.own)
    assert max(s.takeoff_time for s in schedule.own) < 1.5 * 3600


def test_session_expectation_counts_only_flying_hours() -> None:
    # 09:00-09:50 at 95/h nationally, a 72 / day base = 1/10 of 720
    assert expected_in_session(72.0, 9 * 3600, 3600) == pytest.approx(9.5 * 50 / 60)
    # 21:00-21:30 only (window closes at 21:30)
    assert expected_in_session(72.0, 21 * 3600, 3600) == pytest.approx(0.5)


@pytest.mark.parametrize("position", POSITIONS)
def test_ai_wao_runs_every_position(position) -> None:
    scenario = WAOTrainingScenario(config=WAOSessionConfig(position=position, difficulty="HARD", duration_s=3600, seed=2))
    engine = SimulationEngine(world=World(), scenario=scenario)
    operations = engine.world.operations
    assert operations.trainee_position == position
    assert operations.clock_offset_s == 9 * 3600
    engine.set_controllers([RuleBasedWAO(operations.airspace, position)])
    events = []
    while not engine.is_finished():
        events += engine.tick().events
    accepted = [e for e in events if e.kind == EventKind.HANDOFF_ACCEPTED and e.source == position]
    assert accepted
    assert not [e for e in events if e.kind == EventKind.COMMAND_REJECTED]
    result = engine.result()
    assert result.completed


def test_overruns_and_reservation_lead() -> None:
    config = WAOSessionConfig(position="WAO1", difficulty="SURGE", duration_s=7200, seed=4)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config))
    operations = engine.world.operations
    late = [s for s in operations.sorties.values() if not s.initial_moa_occupant and s.takeoff_time > 2400]
    assert late
    reserved = {c for st in operations.board.snapshot().values() for c in st.reserved_by}
    assert not reserved & {s.callsign for s in late}
    engine.set_controllers([RuleBasedWAO(operations.airspace, "WAO1")])
    events = []
    while not engine.is_finished():
        events += engine.tick().events
    assert [e for e in events if e.kind == EventKind.MOA_DELAY_REPORTED]
