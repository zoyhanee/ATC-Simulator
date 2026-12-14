"""
Phase 0-3d: the last truth bridges of the core's picture go, and the
results change (docs/architecture/21 12.6): tracks of flights the core
has not ended coast out (T4), the STCA alerts pairs already in loss of
separation (T16), civil flights are re-identified at their system track
(T13). Plots without heading / speed and the first plot at a beam pass
(T7, T5) are tested in core/test/test_tracker.py and sim/test.
"""

from uuid import uuid4

from runtime.observation_model import RadarNetworkObservationModel
from runtime.simulation_engine import SimulationEngine
from runtime.test.test_observed_stca import fighter
from runtime.test.test_radar_network import SITE_A, state
from runtime.world import World
from scenario.wao_scenario import WAOScenario

CODE, CALLSIGN = 0o4001, "VIPER1"


def _model(ended: set):
    flight = uuid4()
    model = RadarNetworkObservationModel(sites=(SITE_A,), seed=1)
    model.set_flight_data({CODE: CALLSIGN}, lambda callsign: flight, None, ended.__contains__)
    model.set_transponders(lambda aircraft_id: CODE)
    return model, flight


def _tracked(model, aircraft):
    for t in range(13):
        seen, _quality = model.observe({aircraft: state()}, float(t))
    return seen, 13.0


def test_a_flight_the_core_has_not_ended_coasts_after_its_aircraft_is_gone() -> None:
    model, flight = _model(set())
    aircraft = uuid4()
    seen, t = _tracked(model, aircraft)
    assert flight in seen                                    # correlated: observed as the flight
    seen, quality = model.observe({}, t)                     # the aircraft left the simulation
    assert flight in seen and quality[flight].age_s > 0.0    # the track coasts
    for second in range(int(t) + 1, int(t) + 40):
        seen, _quality = model.observe({}, float(second))
    assert flight not in seen                                # dropped after max_coast_s


def test_the_track_of_a_flight_the_core_ended_goes_at_once() -> None:
    ended = set()
    model, flight = _model(ended)
    aircraft = uuid4()
    seen, t = _tracked(model, aircraft)
    assert flight in seen
    ended.add(flight)
    seen, _quality = model.observe({}, t)
    assert flight not in seen and model.tracker.tracks == {}


def test_stca_alerts_a_pair_already_in_loss_of_separation() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.03, 270.0)                         # about 1.5 NM apart, same level
    for aircraft in (a, b):
        engine.world.add_entity(aircraft)
        engine.world.operations.handoff.assign(aircraft.id, "ACC")
    step = engine.tick()
    pair = frozenset((a.id, b.id))
    assert any(frozenset((c.first_aircraft_id, c.second_aircraft_id)) == pair for c in step.conflicts)
    assert pair in engine.stca.alerts
