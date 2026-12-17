"""The session's plan rebuilt from the simulator's SessionInfo (phase 0-6c5o, scenario.session_rebuild)."""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from bus import InProcessBus, topics
from operations.runway import SurfaceWind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario
from scenario.session_rebuild import session_plan
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_scenario import WAOScenario
from scenario.wao_training_scenario import WAOTrainingScenario


class _LiveStub:
    """Stands for the simulator's live civil traffic (only its presence matters to the plan)."""

    def reset(self) -> None:
        pass


def _plan_record(plan) -> dict:
    """What the plan defines, without the objects' random ids (route waypoints get a fresh id per build)."""
    def sortie(s):
        return (s.callsign, s.base_id, s.aircraft_type, s.formation_size, s.planned_moa, float(s.takeoff_time),
                s.mission_duration_s, s.initial_moa_occupant, s.occupant_release_time)

    def civil(c):
        return (c.callsign, c.aircraft_type, c.spawn_time, [w.identifier for w in c.route], c.origin,
                c.destination, c.altitude_ft, c.speed_kt)

    return {
        "position": plan.trainee_position,
        "sorties": [sortie(s) for s in plan.sorties],
        "civil": [civil(c) for c in plan.civil_flights],
        "delays": [repr(d) for d in plan.delays],
        "seed": plan.seed,
        "config": plan.config,
        "winds": {base: (w.direction_deg, w.speed_kt) for base, w in plan.winds.items()},
        "clock": plan.clock_offset_s,
        "session": json.dumps(plan.session_config, sort_keys=True, default=str),
        "day_plan": plan.day_plan.to_dict() if plan.day_plan is not None else None,
        "moas": sorted(plan.airspace.moas),
        "bases": sorted(plan.airspace.bases),
    }


SCENARIOS = [
    pytest.param(lambda: WAOTrainingScenario(config=WAOSessionConfig(
        position="WAO5", difficulty="HARD", seed=1, encounters=True, duration_s=600.0)), id="WAO5-HARD-encounters"),
    pytest.param(lambda: WAOTrainingScenario(config=WAOSessionConfig(
        position="WAO6", difficulty="NORMAL", seed=3, start_clock_s=15 * 3600.0, duration_s=900.0)), id="WAO6-pm"),
    pytest.param(lambda: WAOTrainingScenario(config=WAOSessionConfig(position="WAO1", seed=2),
                                             live_traffic=_LiveStub()), id="WAO1-live"),
    pytest.param(lambda: WAOScenario(seed=3), id="script"),
    pytest.param(lambda: WAOScenario(seed=0), id="script-seed-0"),
    pytest.param(lambda: WAOScenario(seed=7, live_traffic=_LiveStub()), id="script-live"),
    pytest.param(lambda: DrillScenario(drill="CONFLICT", seed=5), id="drill"),
]


@pytest.mark.parametrize("make", SCENARIOS)
def test_the_core_rebuilds_the_plan_the_simulator_built(make) -> None:
    """The SessionInfo the simulator publishes is enough to build the same plan (bus round trip included)."""
    bus = InProcessBus()
    reader = bus.reader(topics.SESSION)
    scenario = make()
    engine = SimulationEngine(world=World(), scenario=scenario, bus=bus)
    received = reader.take()

    assert len(received) == 1
    info = received[0]
    assert info.setup == scenario.setup and info.live_civil == scenario.civil_is_live
    rebuilt = session_plan(info)
    assert _plan_record(rebuilt) == _plan_record(scenario.plan)
    # the core's operations were built from the session it was told, not from the simulator's plan objects
    assert engine.operations.session_config == json.loads(info.config_json)
    assert not {id(s) for s in engine.operations.sorties.values()} & {id(s) for s in scenario.plan.sorties}


def test_live_civil_traffic_leaves_the_rebuilt_plan_without_simulated_civil_flights() -> None:
    """The flag alone (the core holds no feed) keeps the random draws in the simulator's order."""
    config = WAOSessionConfig(position="WAO1", seed=2)
    live = WAOTrainingScenario(config=config, live_traffic=_LiveStub())
    live.initialize(World())
    simulated = WAOTrainingScenario(config=WAOSessionConfig(position="WAO1", seed=2))
    simulated.initialize(World())
    assert not live.plan.civil_flights and simulated.plan.civil_flights

    flagged = WAOTrainingScenario(config=WAOSessionConfig(position="WAO1", seed=2), live_civil=True)
    flagged.initialize(World())
    assert _plan_record(flagged.plan) == _plan_record(live.plan)


def test_a_day_plan_keeps_the_source_the_simulator_sent() -> None:
    """A day plan read back from its record says FILE; the core's copy keeps the simulator's (AUTO)."""
    bus = InProcessBus()
    reader = bus.reader(topics.SESSION)
    scenario = WAOTrainingScenario(config=WAOSessionConfig(position="WAO2", seed=4))
    engine = SimulationEngine(world=World(), scenario=scenario, bus=bus)
    received = reader.take()
    assert scenario.plan.day_plan.source == "AUTO"
    assert session_plan(received[0]).day_plan.source == "AUTO"
    assert engine.operations.day_plan.source == "AUTO"


def test_a_scenario_the_rebuild_does_not_know_is_refused() -> None:
    """A subclass that plans otherwise would give the core another session than the simulator's."""

    class Shifted(WAOScenario):
        def build_plan(self):
            plan = WAOScenario.build_plan(self)
            return replace(plan, winds={base: SurfaceWind(90.0, 5.0) for base in plan.winds})

    with pytest.raises(ValueError, match="not the simulator's"):
        SimulationEngine(world=World(), scenario=Shifted(seed=7))


def test_a_seed_that_session_info_cannot_carry_is_refused() -> None:
    """SessionInfo.seed is a uint32: the core would rebuild another seed's plan."""
    with pytest.raises(ValueError, match="does not fit SessionInfo.seed"):
        SimulationEngine(world=World(), scenario=WAOScenario(seed=-3))
