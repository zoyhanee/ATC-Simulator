"""
Sacheon: 52nd test group sorties and KT-1 VFR returns (deployment
WAO -> WAO6 -> Sacheon approach); callsign convention.
"""

import pytest

from controller.rule_based_wao import RuleBasedWAO
from operations.day_plan import DayPlan, PlannedSortie
from operations.sortie import SortieStatus
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_generator import generate_day_plan, kt1_chain
from scenario.sortie_plan import WAOSessionConfig, national_allocation
from scenario.wao_training_scenario import WAOTrainingScenario

H = 3600.0


def kt1(callsign, deploy, t):
    return PlannedSortie(0, callsign, "SACHEON", "KT1", 1, t, "", 0.0, "KT1_RTB", deploy)


def run(position, plan, ai=True, start=13 * H, duration=2 * H):
    assert plan.confirm() == []
    cfg = WAOSessionConfig(position=position, start_clock_s=start, duration_s=duration, day_plan=plan)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    if ai:
        engine.set_controllers([RuleBasedWAO(ops.airspace, position)])
    events = []
    while not engine.is_finished():
        events += engine.tick().events
    return engine, ops, events


def accepted(events, callsign):
    return [e.data["to_position"] for e in events
            if e.kind == EventKind.HANDOFF_ACCEPTED and e.data.get("callsign") == callsign]


def test_sacheon_is_not_in_the_national_daily_sorties() -> None:
    assert "SACHEON" not in national_allocation("NORMAL")
    plan = generate_day_plan("NORMAL", 4)
    kinds = {e.kind for e in plan.for_base("SACHEON")}
    assert kinds <= {"TEST", "KT1_RTB"}
    returns = [e for e in plan.entries if e.kind == "KT1_RTB"]
    assert 8 <= len(returns) <= 12
    assert all(e.formation_size == 1 and e.deploy_base in ("JUNGWON", "YECHEON", "GWANGJU") for e in returns)
    assert all(13 * H <= e.takeoff_s <= 17.5 * H for e in returns)
    tests = [e for e in plan.entries if e.kind == "TEST"]
    assert len(tests) <= 3 and all(e.planned_moa == "MOA 26H" for e in tests)
    # MOA 26H belongs to Sacheon: no fighter plans there
    assert not [e for e in plan.entries if e.kind == "MOA" and e.planned_moa == "MOA 26H"]


def test_handoff_chains() -> None:
    assert kt1_chain("JUNGWON") == ["WAO5", "WAO6", "APP-SACHEON"]
    assert kt1_chain("GWANGJU") == ["WAO3", "WAO6", "APP-SACHEON"]
    assert kt1_chain("YECHEON") == ["WAO6", "APP-SACHEON"]


def test_plan_rules_for_sacheon() -> None:
    plan = DayPlan()
    plan.add(kt1("CHIEF11", "SUWON", 14 * H))                      # not a KT-1 deployment base
    plan.add(PlannedSortie(0, "CHIEF A", "SACHEON", "KT1", 2, 14.5 * H, "", 0.0, "KT1_RTB", "GWANGJU"))
    plan.add(PlannedSortie(0, "TROJAN11", "SACHEON", "FA50", 1, 10 * H, "MOA 14", 2400.0, "TEST"))
    plan.add(PlannedSortie(0, "SLAM11", "SACHEON", "FA50", 1, 11 * H, "MOA 14", 2400.0, "MOA"))
    codes = sorted(i.code for i in plan.validate() if i.level == "ERROR")
    assert codes == ["DEPLOY", "FORMATION", "KIND", "MOA"]


def test_touch_and_go_counts_for_the_airborne_interval_at_the_deployment_base() -> None:
    plan = DayPlan()
    plan.add(PlannedSortie(0, "COBRA A", "JUNGWON", "KF16", 2, 14 * H, "MOA 5", 2400.0))
    plan.add(kt1("CHIEF11", "JUNGWON", 14 * H + 60))
    assert [i.code for i in plan.errors()] == ["SPACING"]
    assert plan.free_takeoff_slot("JUNGWON", 14 * H) == 14 * H + 180   # after both


def test_callsign_convention() -> None:
    plan = DayPlan()
    assert plan.unique_callsign("FALCON", formation=True) == "FALCON A"
    assert plan.unique_callsign("FALCON") == "FALCON11"
    plan.add(PlannedSortie(0, "FALCON11", "SEOSAN", "KF16", 2, 9 * H, "MOA 1", 2400.0))
    plan.add(PlannedSortie(0, "VIPER A", "SEOSAN", "KF16", 1, 10 * H, "MOA 17", 2400.0))
    styles = [i for i in plan.validate() if i.code == "CALLSIGN_STYLE"]
    assert len(styles) == 2 and all(i.level == "WARN" for i in styles)
    generated = generate_day_plan("NORMAL", 2)
    assert not [i for i in generated.validate() if i.code == "CALLSIGN_STYLE"]
    assert all(" " in e.callsign for e in generated.entries if e.formation_size > 1)


def test_wao6_receives_returns_and_hands_them_to_sacheon_approach() -> None:
    plan = DayPlan()
    plan.add(kt1("CHIEF11", "JUNGWON", 13 * H + 600))
    plan.add(kt1("CHIEF12", "YECHEON", 13 * H + 1200))
    plan.add(PlannedSortie(0, "TROJAN11", "SACHEON", "FA50", 1, 13 * H + 300, "MOA 26H", 2400.0, "TEST"))
    engine, ops, events = run("WAO6", plan)
    assert accepted(events, "CHIEF11") == ["WAO5", "WAO6", "APP-SACHEON"]
    assert accepted(events, "CHIEF12") == ["WAO6", "APP-SACHEON"]
    assert accepted(events, "TROJAN11") == ["WAO6", "AREA-MOA 26H"]
    assert all(s.status in (SortieStatus.COMPLETE, SortieStatus.HANDED_OFF, SortieStatus.WEAPONS_CONTROL)
               for s in ops.sorties.values())
    assert engine.result().success


@pytest.mark.parametrize("position,deploy", [("WAO5", "JUNGWON"), ("WAO3", "GWANGJU")])
def test_deployment_wao_hands_the_return_to_wao6(position, deploy) -> None:
    plan = DayPlan()
    plan.add(kt1("CHIEF11", deploy, 13 * H + 300))
    engine, ops, events = run(position, plan)
    assert accepted(events, "CHIEF11") == [position, "WAO6", "APP-SACHEON"]
    assert ops.sorties["CHIEF11"].status is SortieStatus.COMPLETE
    landed = [e for e in events if e.kind == EventKind.AIRCRAFT_REMOVED and e.data.get("callsign") == "CHIEF11"]
    assert landed and "RKPS" in landed[0].data["reason"]


def test_returns_outside_the_chain_are_not_flown() -> None:
    plan = DayPlan()
    plan.add(kt1("CHIEF11", "JUNGWON", 13 * H + 300))
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=13 * H, duration_s=H, day_plan=plan)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    assert "CHIEF11" not in engine.world.operations.sorties
