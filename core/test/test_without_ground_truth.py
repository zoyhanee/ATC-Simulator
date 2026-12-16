"""
Phase 0-3d: the last truth bridges of the core's picture go, and the
results change (docs/architecture/21 12.6): tracks of flights the core
has not ended coast out (T4), the STCA alerts pairs already in loss of
separation (T16), civil flights are re-identified at their system track
(T13). Plots without heading / speed and the first plot at a beam pass
(T7, T5) are tested in core/test/test_tracker.py and sim/test.
"""

import argparse
from uuid import uuid4

from conflict.prediction import observed_tracks
from controller.rule_based_wao import RuleBasedWAO
from core.stca import ConflictPredictor
from knowledge.flight_rules import FlightRules
from runtime.observation import Observation
from runtime.observation_model import (
    PerfectObservationModel,
    RadarNetworkObservationModel,
    TrackQuality,
)
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.test.test_observed_stca import fighter
from runtime.test.test_radar_network import SITE_A, state
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from tools.run_headless import make_scenario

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
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.03, 270.0)                         # about 1.5 NM apart, same level
    for aircraft in (a, b):
        engine.world.add_entity(aircraft)
        engine.world.operations.handoff.assign(aircraft.id, "ACC")
    step = engine.tick()
    pair = frozenset((a.id, b.id))
    assert any(frozenset((c.first_aircraft_id, c.second_aircraft_id)) == pair for c in step.conflicts)
    assert pair in engine.stca.alerts


def test_track_quality_says_when_heading_and_speed_are_estimated() -> None:
    model, flight = _model(set())
    aircraft = uuid4()
    _seen, quality = model.observe({aircraft: state()}, 0.0)
    known = []
    for t in range(1, 26):
        _seen, quality = model.observe({aircraft: state()}, float(t))
        if flight in quality:
            known.append(quality[flight].velocity_known)
    assert known and not known[0]                        # first plot: no estimate yet
    assert known[-1]                                     # plots spanning the minimum: estimated


def test_the_stca_checks_a_track_without_heading_and_speed_against_the_current_separation_only() -> None:
    a, b = uuid4(), uuid4()
    head_on = {a: state(lat=36.0, lon=127.0, hdg=90.0, gs=450.0), b: state(lat=36.0, lon=127.3, hdg=270.0, gs=450.0)}   # ~16 NM apart
    close = {a: state(lat=36.0, lon=127.6), b: state(lat=36.0, lon=127.62)}                                # ~1 NM apart

    def alerts(states, b_known):
        observation = Observation(tick=0, aircraft_states=states, quality={
            a: TrackQuality("RADAR", 0.0, 0.1, True),
            b: TrackQuality("RADAR", 0.0, 0.1, True, velocity_known=b_known),
        })
        return ConflictPredictor().predict(observed_tracks(observation, 0.0, lambda flight: FlightRules.IFR))

    assert alerts(head_on, True) and not alerts(head_on, False)     # no look-ahead without a speed estimate
    assert alerts(close, False)                                       # already in loss of separation: alerted


def test_the_ai_does_not_move_a_sortie_back_and_forth_between_moas() -> None:
    # 0-3d: a new track reported 0 kt, so every MOA looked free on arrival and
    # TALON L was re-assigned every 2 s between MOA 9W and MOA 12W (WAO6 afternoon);
    # a regression check of this run, not a rule that a sortie never goes back
    args = argparse.Namespace(
        position="WAO6", difficulty="HARD", start="15:00", duration=8.0, script=False, plan=None,
        civil=None, civil_start=0.0, no_separation=False, encounters=False, scoring=False,
    )
    scenario, _name = make_scenario(args, 1)
    engine = SimulationEngine(world=World(), scenario=scenario)
    operations = engine.world.operations
    engine.set_controllers([RuleBasedWAO(operations.airspace, operations.trainee_position)])
    left: dict[str, set] = {}
    while not engine.is_finished():
        for event in engine.tick().events:
            if getattr(event, "kind", None) == EventKind.MOA_REASSIGNED:
                moas = left.setdefault(event.data["callsign"], set())
                assert event.data["to_moa"] not in moas, event.data
                moas.add(event.data["from_moa"])
