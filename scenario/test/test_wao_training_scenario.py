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
from scenario.sortie_generator import generate_day_plan
from scenario.sortie_plan import (
    DIFFICULTIES,
    HOURLY_PROFILE,
    national_allocation,
    national_equivalent,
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
    # NORMAL 475 / day (450-500), SURGE 720 / day, shared by 10 wings
    # (Sacheon not counted); Daegu / Seosan / Jungwon (main fleets) fly more
    normal = default_daily(["DAEGU", "SEOSAN", "JUNGWON", "SUWON", "SACHEON"], "NORMAL")
    assert normal == {"DAEGU": 59.0, "SEOSAN": 59.0, "JUNGWON": 59.0, "SUWON": 42.0}
    assert default_daily(["DAEGU", "WONJU"], "SURGE") == {"DAEGU": 90.0, "WONJU": 64.0}
    assert "SACHEON" not in national_allocation("NORMAL")
    assert default_daily(["SUWON"], "EASY")["SUWON"] < default_daily(["SUWON"], "HARD")["SUWON"]
    for key, d in DIFFICULTIES.items():
        assert sum(national_allocation(key).values()) == pytest.approx(d.national_daily, abs=4)
    assert national_equivalent(national_allocation("NORMAL")) == pytest.approx(471.0)
    assert national_equivalent({"SEOSAN": 59.0, "SUWON": 42.0}) == pytest.approx(472, abs=2)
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
def test_day_plan_volume_follows_the_profile(start_h, hours) -> None:
    start, end = start_h * 3600.0, (start_h + hours) * 3600.0
    expected = sum(sorties_between(80.0, start, end) for _ in range(2))
    counts = []
    for seed in range(30):
        plan = generate_day_plan("NORMAL", seed, {"YECHEON": 80.0, "DAEGU": 80.0})
        counts.append(sum(
            e.formation_size for b in ("YECHEON", "DAEGU") for e in plan.for_base(b)
            if start <= e.takeoff_s < end
        ))
    assert mean(counts) == pytest.approx(expected, rel=0.2, abs=1.5)


def test_lunch_gap_has_almost_no_takeoffs() -> None:
    plan = generate_day_plan("NORMAL", 3)
    lunch = [e for e in plan.entries if 12 * 3600 <= e.takeoff_s < 13 * 3600]
    morning = [e for e in plan.entries if 10 * 3600 <= e.takeoff_s < 11 * 3600]
    assert len(lunch) * 5 < len(morning)


def test_day_plan_respects_window_and_airborne_interval() -> None:
    plan = generate_day_plan("SURGE", 1)
    assert plan.validate() == []
    assert all(in_flying_window(e.takeoff_s) for e in plan.entries)
    for airfield in {e.dep_base for e in plan.entries}:
        times = [e.takeoff_s for e in plan.departures_from(airfield)]
        assert all(b - a >= 120 for a, b in zip(times, times[1:]))
    # volume per wing: national allocation, main fleets fly more
    assert plan.aircraft_count("DAEGU") > plan.aircraft_count("WONJU")
    assert plan.aircraft_count() == pytest.approx(721, rel=0.12)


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
