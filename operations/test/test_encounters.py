import argparse

import pytest

from ml.dataset import SessionLog
from replay.replay_session import ReplaySession
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario
from tools.run_headless import run as run_headless


def session(tmp_path, name, **options):
    args = argparse.Namespace(script=False, start="09:00", position="WAO1", difficulty="HARD", duration=12.0,
                              plan=None, observation="RADAR", **options)
    path = str(tmp_path / f"{name}.jsonl")
    run_headless(args, 1, path, verbose=False)
    return SessionLog(path)


def injected(log):
    return {e["data"]["callsign"]: e["data"]["encounter_for"] for e in log.events
            if e["kind"] == "AIRCRAFT_SPAWNED" and e["data"].get("encounter_for")}


def losses_with_injected(log):
    return [e for e in log.events if e["kind"] == "LOSS_OF_SEPARATION"
            and any(c.startswith("ENC") for c in e["data"]["callsigns"])]


@pytest.fixture(scope="module")
def ai_session(tmp_path_factory):
    return session(tmp_path_factory.mktemp("enc"), "ai", encounters=True)


def test_each_sortie_in_transit_meets_a_converging_flight(ai_session) -> None:
    flights = injected(ai_session)
    assert flights                                     # ENC01 ... for the trainee's sorties
    assert len(set(flights.values())) == len(flights)  # one per sortie
    assert ai_session.header["metadata"]["session"]["encounters"] is True


def test_the_ai_separates_every_injected_encounter(ai_session) -> None:
    flights = injected(ai_session)
    separations = {e["data"]["callsign"]: e["data"]["rationale"] for e in ai_session.events
                   if e["kind"] == "DECISION_MADE" and e["data"]["objective"] == "SEPARATION"}
    for intruder, sortie in flights.items():
        assert sortie in separations and intruder in separations[sortie]
    assert losses_with_injected(ai_session) == []


def test_without_separation_the_encounters_lose_separation(tmp_path) -> None:
    log = session(tmp_path, "open", encounters=True, no_separation=True)
    assert injected(log)
    assert losses_with_injected(log)


def test_encounters_replay_identically(ai_session) -> None:
    report = ReplaySession(ai_session.path).verify()
    assert report.ok
    assert report.missing_tracks == 0


def test_scoring_is_off_by_default_in_headless_runs(ai_session) -> None:
    assert ai_session.header["metadata"]["scoring"] is False
    assert ai_session.footer["final_score"] is None
    assert all(sweep["score"] is None for sweep in ai_session.radar)
    assert ReplaySession(ai_session.path).build_engine().scoring_enabled is False


def test_engine_keeps_no_score_when_scoring_is_off() -> None:
    scenario = WAOTrainingScenario(config=WAOSessionConfig(position="WAO1", duration_s=120.0, seed=1))
    engine = SimulationEngine(world=World(), scenario=scenario)
    engine.scoring_enabled = False
    step = engine.tick()
    assert step.score_result is None
    assert engine.result().final_score is None


def test_the_injector_parameters_are_recorded_for_the_replay(ai_session) -> None:
    params = ai_session.header["metadata"]["session"]["encounter_params"]
    assert params["lead_s"] > 0 and params["aircraft_type"]
    engine = ReplaySession(ai_session.path).build_engine()
    assert engine.world.operations.encounters.params() == params
