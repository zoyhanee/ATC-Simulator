"""
Observation model (ontology 05): radar sweep, plot accuracy,
coverage, deterministic noise; the engine and the console use it.
"""

from uuid import uuid4

import pytest

from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import distance_nm
from knowledge.location import Location
from runtime.observation_model import PerfectObservationModel, RadarObservationModel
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


def test_radar_plots_once_per_sweep_with_mode_c_and_noise() -> None:
    model = RadarObservationModel(seed=1)
    aid = uuid4()
    plots = []
    for t in range(1, 21):
        truth = {aid: state(lon=127.0 + t * 0.002, target_altitude=25000.0, target_heading=120.0)}
        seen, quality = model.observe(truth, float(t))
        plots.append((seen[aid].location, quality[aid].age_s))
        assert seen[aid].location.altitude % 100 == 0                 # Mode C
        assert seen[aid].target_altitude == 25000.0                    # flight data exact
        assert seen[aid].target_heading == 120.0
    positions = [p for p, _ in plots]
    changes = sum(1 for a, b in zip(positions, positions[1:]) if a != b)
    assert 4 <= changes <= 6                                           # 20 s / 4 s sweeps
    assert max(age for _, age in plots) <= 4.0


def test_noise_is_small_and_deterministic() -> None:
    errors = []
    for seed in range(50):
        model = RadarObservationModel(seed=seed)
        aid = uuid4()
        truth_state = state()
        seen, _ = model.observe({aid: truth_state}, 1.0)
        errors.append(distance_nm(seen[aid].location, truth_state.location))
    assert 0.03 < sum(errors) / len(errors) < 0.15
    a = RadarObservationModel(seed=7)
    b = RadarObservationModel(seed=7)
    aid = uuid4()
    assert a.observe({aid: state()}, 5.0)[0][aid] == b.observe({aid: state()}, 5.0)[0][aid]


def test_outside_coverage_is_not_seen_and_tracks_are_dropped() -> None:
    model = RadarObservationModel(seed=1)
    aid = uuid4()
    seen, _ = model.observe({aid: state(lat=45.0, lon=140.0)}, 1.0)       # far outside
    assert aid not in seen
    seen, _ = model.observe({aid: state()}, 2.0)
    assert aid in seen
    for t in range(3, 20):                                            # leaves coverage
        seen, quality = model.observe({aid: state(lat=45.0, lon=140.0)}, float(t))
        if aid in seen:
            assert quality[aid].age_s <= 12.0 and not quality[aid].in_coverage
    assert aid not in seen                                            # lost after 12 s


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
    ideal = SimulationEngine(world=World(), scenario=WAOTrainingScenario(
        config=WAOSessionConfig(position="WAO1", start_clock_s=10 * 3600, duration_s=900, seed=3, observation="IDEAL")))
    ideal.tick()
    assert ideal.last_observation.model == "IDEAL"
