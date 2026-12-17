"""
Day flight plan: rules, editing, persistence, conversion to a session.
"""

import random

import pytest

from operations.data.korea_mcrc import WAO_MOA_POOLS, build_airspace
from operations.day_plan import DayPlan, PlannedSortie
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_generator import generate_day_plan, session_sorties
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario

H = 3600.0


def sortie(callsign, base="SEOSAN", t=9 * H, moa="MOA 1", size=1, mission=2400.0):
    return PlannedSortie(0, callsign, base, "KF16", size, t, moa, mission)


def codes(plan):
    return sorted(i.code for i in plan.validate() if i.code != "CALLSIGN_STYLE")


def test_two_minute_airborne_interval_per_wing() -> None:
    plan = DayPlan()
    plan.add(sortie("FALCON11", t=9 * H))
    plan.add(sortie("FALCON12", t=9 * H + 90, moa="MOA 17"))   # 1.5 min later, same wing
    plan.add(sortie("TIGER11", base="SUWON", t=9 * H + 30, moa="MOA 88"))   # other wing: fine
    assert codes(plan) == ["SPACING"]
    assert plan.confirm() and not plan.confirmed
    plan.update(plan.entries[1].entry_id, takeoff_s=9 * H + 120)
    assert "SPACING" not in codes(plan)


def test_other_rules() -> None:
    plan = DayPlan()
    plan.add(sortie("FALCON11", t=6.5 * H))               # before 07:00
    plan.add(sortie("FALCON11", t=10 * H))                # duplicate callsign
    plan.add(sortie("FALCON13", t=11 * H, moa="MOA 14"))   # WAO6 MOA for a WAO1 wing
    plan.add(sortie("FALCON14", t=12 * H, size=6))
    plan.add(sortie("FALCON15", t=13 * H, mission=300))
    assert codes(plan) == ["CALLSIGN", "FORMATION", "MISSION", "MOA", "WINDOW"]


def test_moa_overlap_is_a_warning_only() -> None:
    plan = DayPlan()
    plan.add(sortie("FALCON11", t=9 * H))
    plan.add(sortie("TIGER11", base="SUWON", t=9 * H + 300))   # same MOA 1, overlapping
    issues = plan.validate()
    assert [i.level for i in issues] == ["WARN"] and issues[0].code == "MOA_OVERLAP"
    assert plan.confirm() == [] and plan.confirmed


def test_free_slot_and_spacing_fix() -> None:
    plan = DayPlan()
    for i, t in enumerate((9 * H, 9 * H + 60, 9 * H + 100, 9 * H + 400)):
        plan.add(sortie(f"FALCON{11 + i}", t=t))
    assert plan.free_takeoff_slot("SEOSAN", 9 * H + 30) == 9 * H + 220
    moved = plan.enforce_spacing()
    times = [e.takeoff_s for e in plan.for_base("SEOSAN")]
    assert moved == 2 and times == [9 * H, 9 * H + 120, 9 * H + 240, 9 * H + 400]
    assert plan.free_takeoff_slot("SEOSAN", 21.49 * H) is None or plan.free_takeoff_slot("SEOSAN", 21.49 * H) < 21.5 * H


def test_editing_marks_an_auto_plan_edited_and_unconfirmed() -> None:
    plan = generate_day_plan("NORMAL", 1)
    assert plan.source == "AUTO" and plan.confirm() == [] and plan.confirmed
    plan.remove(plan.entries[0].entry_id)
    assert plan.source == "EDITED" and not plan.confirmed


def test_save_and_load_roundtrip(tmp_path) -> None:
    plan = generate_day_plan("HARD", 5)
    path = plan.save(str(tmp_path / "plan.json"))
    loaded = DayPlan.load(path)
    assert loaded.source == "FILE"
    assert len(loaded.entries) == len(plan.entries)
    a = sorted((e.callsign, e.base_id, e.takeoff_s, e.planned_moa, e.formation_size) for e in plan.entries)
    b = sorted((e.callsign, e.base_id, e.takeoff_s, e.planned_moa, e.formation_size) for e in loaded.entries)
    assert a == b
    new = loaded.add(sortie("ZZZ11", t=20 * H))
    assert new.entry_id > max(e.entry_id for e in plan.entries)


def test_session_flies_own_wings_and_other_wings_occupy_shared_moas() -> None:
    plan = DayPlan()
    plan.add(sortie("FALCON11", t=9 * H + 600))                       # WAO1, in the session
    plan.add(sortie("FALCON12", t=11 * H))                            # WAO1, after the session
    plan.add(sortie("TIGER11", base="SUWON", t=8 * H + 1800, moa="MOA 88"))  # WAO1 before start: in MOA at 09:00
    plan.add(sortie("COBRA11", base="GUNSAN", t=9 * H + 900, moa="MOA 17"))  # WAO3 wing in shared MOA 17
    plan.add(sortie("SLAM11", base="DAEGU", t=9 * H + 900, moa="MOA 14"))    # WAO6 MOA: not on the WAO1 board
    airspace = build_airspace(WAO_MOA_POOLS["WAO1"])
    sorties = {s.callsign: s for s in session_sorties(plan, "WAO1", airspace, 9 * H, H, 0.0, random.Random(1))}
    assert set(sorties) == {"FALCON11", "TIGER11", "COBRA11"}
    assert not sorties["FALCON11"].initial_moa_occupant and sorties["FALCON11"].takeoff_time == 600
    tiger = sorties["TIGER11"]
    assert tiger.initial_moa_occupant and tiger.takeoff_time <= 0 and tiger.occupant_release_time > 0
    cobra = sorties["COBRA11"]
    entry = plan.for_base("GUNSAN")[0]
    assert cobra.initial_moa_occupant and cobra.takeoff_time == pytest.approx(entry.entry_s - 9 * H)


def test_training_session_uses_the_confirmed_plan() -> None:
    plan = DayPlan()
    plan.add(sortie("FALCON11", t=9 * H + 300))
    plan.add(sortie("TIGER11", base="SUWON", t=9 * H + 900, moa="MOA 88"))
    assert plan.confirm() == []
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=9 * H, duration_s=1800, day_plan=plan)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.operations
    assert sorted(ops.sorties) == ["FALCON11", "TIGER11"]
    assert ops.session_config["day_plan"]["entries"][0]["callsign"] in {"FALCON11", "TIGER11"}
    # the simulator plans with this object; the core with its copy rebuilt from SessionInfo (phase 0-6c5o)
    assert engine.scenario.plan.day_plan is plan and ops.day_plan is not plan
    assert [e.callsign for e in ops.day_plan.entries] == [e.callsign for e in plan.entries]
    assert ops.day_plan.confirmed and ops.day_plan.source == plan.source
