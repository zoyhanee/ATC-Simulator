"""
Observation model (ontology 05): a session sees the radar network's
picture; the ground truth only an engine without a session. The IDEAL
and single RADAR observations of a session were retired (phase 0-6b4b).
"""

from uuid import uuid4

import pytest

from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import distance_nm
from knowledge.location import Location
from runtime.observation_model import PerfectObservationModel, make_observation_model
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def state(lat=36.5, lon=127.0, alt=21_437.0, hdg=90.0, gs=500.0, **kw):
    return AircraftState(location=Location(lat, lon, alt), heading=hdg, ground_speed=gs, **kw)


def test_perfect_model_is_the_truth() -> None:
    truth = {uuid4(): state()}
    seen, quality = PerfectObservationModel().observe(truth, 10.0)
    assert seen == truth and all(q.source == "TRUTH" for q in quality.values())


def test_only_the_radar_network_is_made() -> None:
    assert make_observation_model("RADAR_NET", seed=1).name == "RADAR_NET"
    for kind in ("IDEAL", "RADAR", ""):
        with pytest.raises(ValueError, match="retired"):
            make_observation_model(kind)


def test_wao_session_observes_through_the_radar() -> None:
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, duration_s=900, seed=3)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    for _ in range(300):
        engine.tick()
    observation = engine.last_observation
    assert observation.model == "RADAR_NET" and observation.observer == "WAO1"
    assert observation.observation_id == f"{engine.clock.tick}:WAO1"
    errors = []
    for aircraft in engine.world.aircraft():
        seen = observation.aircraft_states.get(aircraft.id)
        if seen is not None:
            assert aircraft.id in observation.tracks
            errors.append(distance_nm(seen.location, aircraft.state.location))
    assert errors and max(errors) < 1.0 and max(errors) > 0.0
    with pytest.raises(ValueError, match="retired"):
        SimulationEngine(world=World(), scenario=WAOTrainingScenario(
            config=WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, duration_s=900, seed=3, observation="IDEAL")))


def test_a_session_without_a_radar_observation_does_not_start() -> None:
    """Phase 0-6b4b (T19): the engine's ground-truth default never becomes a session's picture."""
    from scenario.wao_scenario import WAOScenario

    class _Truth(WAOScenario):
        def initialize(self, world: World) -> None:
            WAOScenario.initialize(self, world)
            self.observation_model = None           # as a scenario that gives none

    with pytest.raises(ValueError, match="no radar observation"):
        SimulationEngine(world=World(), scenario=_Truth())
