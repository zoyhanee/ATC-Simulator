"""
STCA, strip ETAs and the clearance panel work on what the controller
observes (ontology 05), not on the ground truth.
"""

from dataclasses import replace
from types import SimpleNamespace
from uuid import uuid4

from conflict.prediction import ConflictPredictor, system_tracks
from knowledge.aircraft import Aircraft
from knowledge.aircraft_category import AircraftCategory
from knowledge.aircraft_state import AircraftState
from knowledge.geodesy import distance_nm
from knowledge.location import Location
from operations.flight_plan import build_flight_plan
from runtime.observation_model import PerfectObservationModel, TrackQuality
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario
from ui.clearance import ClearanceComposer


def fighter(lat, lon, heading, altitude=20000.0, speed=480.0):
    return Aircraft(
        id=uuid4(), callsign="X", aircraft_type="KF16", category=AircraftCategory.MILITARY,
        state=AircraftState(location=Location(lat, lon, altitude), heading=heading, ground_speed=speed,
                            target_speed=speed, target_altitude=altitude),
    )


def observation(states, ages, time=100.0):
    return SimpleNamespace(aircraft_states=states, time=time,
                           quality={i: TrackQuality("RADAR", age, 0.08, True) for i, age in ages.items()})


def test_system_tracks_are_dead_reckoned_and_unseen_aircraft_dropped() -> None:
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.5, 270.0)
    obs = observation({a.id: a.state}, {a.id: 4.0})
    tracks = system_tracks(obs, [a, b], now=101.0)
    assert [t.id for t in tracks] == [a.id]                 # b has no radar track
    moved = distance_nm(a.state.location, tracks[0].state.location)
    assert abs(moved - 480.0 * 5.0 / 3600.0) < 0.01          # age 4 s + 1 s


def test_stca_alerts_only_on_observed_tracks() -> None:
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.2, 270.0)                         # head-on, ~10 NM
    predictor = ConflictPredictor()
    assert predictor.predict([a, b])                        # truth: conflict
    obs = observation({a.id: a.state}, {a.id: 0.0})          # b out of coverage
    assert predictor.predict(system_tracks(obs, [a, b], 100.0)) == []


def test_engine_stca_uses_the_observation_and_holds_alerts() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.25, 270.0)
    engine.world.add_entity(a)
    engine.world.add_entity(b)
    for aircraft in (a, b):                 # flights the core manages
        engine.operations.handoff.assign(aircraft.id, "ACC")
    engine.tick()
    pair = frozenset((a.id, b.id))
    assert pair in engine.stca.alerts

    # the radar loses b: the alert is held for stca_hold_s, then dropped
    engine.observation_model = SimpleNamespace(
        name="TEST", reset=lambda: None, publish_plots=lambda truth, time: None,
        track=lambda truth, time: ({k: v for k, v in truth.items() if k != b.id},
                                     {k: TrackQuality("TEST", 0.0, 0.0, True) for k in truth if k != b.id}),
    )
    engine.tick()
    assert pair in engine.stca.alerts                   # held
    for _ in range(int(engine.stca_hold_s) + 1):
        engine.tick()
    assert pair not in engine.stca.alerts
    assert not any(frozenset((p.first_aircraft_id, p.second_aircraft_id)) == pair
                   for p in engine.last_predictions)


def test_engine_emits_alert_source() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.25, 270.0)
    engine.world.add_entity(a)
    engine.world.add_entity(b)
    step = engine.tick()
    alerts = [e for e in step.events if getattr(e, "kind", None) == EventKind.CONFLICT_PREDICTED]
    assert alerts and alerts[0].data["source"] == "OBSERVED"


def test_strip_eta_uses_the_observed_track() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    while not any(s.aircraft_id for s in ops.sorties.values() if ops.is_trainee_sortie(s)):
        engine.tick()
    for _ in range(30):
        engine.tick()
    sortie = next(s for s in ops.sorties.values() if ops.is_trainee_sortie(s) and s.aircraft_id)
    aircraft = engine.world.get_entity(sortie.aircraft_id)
    truth = build_flight_plan(ops, engine.world, engine.time)
    # observed track 20 NM further back along the heading -> later ETA
    loc = aircraft.state.location
    from knowledge.geodesy import destination

    back = destination(Location(loc.latitude, loc.longitude), (aircraft.state.heading + 180) % 360, 20.0)
    seen = replace(aircraft.state, location=Location(back.latitude, back.longitude, loc.altitude))
    observed = build_flight_plan(ops, engine.world, engine.time, observed={aircraft.id: seen})
    eta = lambda view: next(s.eta for s in view.strips if s.callsign == sortie.callsign)
    assert eta(observed) > eta(truth)
    unseen = build_flight_plan(ops, engine.world, engine.time, observed={})
    assert eta(unseen) is None                               # no radar track, no ETA


def test_clearance_panel_shows_the_observed_track() -> None:
    a = fighter(36.0, 127.0, 90.0, altitude=14000.0)
    a.state.target_altitude = None
    seen = replace(a.state, heading=95.0, location=Location(36.0, 127.0, 14300.0))
    composer = ClearanceComposer(observe=lambda aircraft: seen)
    composer.bind(a)
    assert composer.current_heading(a) == 95.0               # radar heading
    assert composer.current_altitude(a) == 14300.0           # Mode C
    a.state.target_heading = 120.0                           # cleared heading: flight data
    assert composer.current_heading(a) == 120.0


def test_engine_publishes_and_disposes_stca_alerts() -> None:
    from bus import Disposed, topics

    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    alerts = engine.bus.reader(topics.STCA)
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.25, 270.0)
    a.callsign, b.callsign = "ALPHA1", "BRAVO2"
    engine.world.add_entity(a)
    engine.world.add_entity(b)
    step = engine.tick()
    raised = [e for e in step.events if getattr(e, "kind", None) == EventKind.CONFLICT_PREDICTED]
    # a session's core has no flight for them and does not read the simulated aircraft's callsigns
    # (phase 0-6c5b): it names them by their track ids
    labels = sorted(str(aircraft.id)[:8] for aircraft in (a, b))
    assert [e.data["callsigns"] for e in raised] == [labels]
    pair_id = "|".join(labels)
    (message,) = [m for m in alerts.take() if m.pair_id == pair_id]
    assert not message.held and message.cpa_distance_nm < 5.0

    engine.world.remove_entity(b.id)
    engine.tick()
    ended = [m for m in alerts.take() if isinstance(m, Disposed)]
    assert [m.message.pair_id for m in ended] == [pair_id]
