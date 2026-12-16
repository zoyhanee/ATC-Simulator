"""
Phase 0-3c: the core validates commands, assesses the CDCM and runs the
STCA on its own data (truth bridges T8, T13 at activation, T16 input, T3).
"""

from types import SimpleNamespace

from commands.flight_view import FlightView
from commands.navigation_commands import ResumeNavigationCommand
from commands.speed_command import SpeedCommand
from operations.cdcm import assess_reported
from runtime.observation_model import PerfectObservationModel, TrackQuality
from runtime.simulation_engine import SimulationEngine
from runtime.test.test_observed_stca import fighter
from runtime.world import World
from scenario.wao_scenario import WAOScenario


def _airborne():
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    ops = engine.operations
    while True:
        engine.tick()
        sortie = next((s for s in ops.sorties.values() if s.airborne_time is not None and not s.initial_moa_occupant
                       and engine.world.has_entity(s.aircraft_id)), None)
        if sortie is not None and sortie.aircraft_id in engine.last_observation.aircraft_states:
            return engine, ops, sortie


def test_command_validation_reads_the_core_not_the_aircraft() -> None:
    engine, ops, sortie = _airborne()
    aircraft = engine.world.get_entity(sortie.aircraft_id)
    view = ops.flight_view(aircraft.id)
    assert view.performance == aircraft.performance and not view.has_route
    assert view.altitude_ft == engine.last_observation.aircraft_states[aircraft.id].location.altitude
    # the simulated aircraft is changed behind the core's back: the core does not know
    aircraft.navigation = object()
    command = ResumeNavigationCommand(aircraft_id=aircraft.id, issuer="WAO1")
    try:
        command.validate(engine.core_world)
        raise AssertionError("resumed a navigation the core does not know")
    except ValueError:
        pass
    # an aircraft the core does not manage does not exist for a command (phase 0-6b1, was T8)
    stranger = fighter(36.0, 127.0, 90.0)
    engine.world.add_entity(stranger)
    assert ops.flight_view(stranger.id) is None
    try:
        SpeedCommand(aircraft_id=stranger.id, mach=0.8, issuer="WAO1").validate(engine.core_world)
        raise AssertionError("validated an aircraft the core does not know")
    except ValueError as exc:
        assert str(exc) == "Aircraft does not exist."


def test_flight_view_without_a_track_checks_only_the_mach_range() -> None:
    engine, ops, sortie = _airborne()
    ops.set_picture(SimpleNamespace(aircraft_states={}))
    assert ops.flight_view(sortie.aircraft_id).altitude_ft is None
    SpeedCommand(aircraft_id=sortie.aircraft_id, mach=0.85, issuer="WAO1").validate(engine.core_world)


def test_cdcm_assessed_from_the_reports() -> None:
    engine, ops, sortie = _airborne()
    stats = ops.coordination.stats
    assert stats["CO_PILOT_REPORT"] >= 1
    # what the core was told: departure position (CO_FLIGHT_ACTIVATED value / value2) and fuel report
    result = assess_reported(ops, sortie, sortie_fuel_at_start(engine, sortie), departure_point(engine, sortie),
                             sortie.airborne_time)
    assert (result.code, result.margin_min) == (sortie.cdcm_expected, sortie.cdcm_margin_min)


def sortie_fuel_at_start(engine, sortie):
    perf = engine.world.get_entity(sortie.aircraft_id).performance
    return max(0.0, perf.endurance_min - 10.0)


def departure_point(engine, sortie):
    ops = engine.operations
    base = ops.airspace.bases[sortie.base_id]
    moa = ops.airspace.moas[sortie.assigned_moa]
    location, _heading, _climb, _runway = ops.departure_geometry_to(base.identifier, moa.entry.location)
    return location


def test_stca_input_and_coverage_from_the_core() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7))
    engine.observation_model = PerfectObservationModel()     # aircraft without flight plans: a truth picture (test only)
    a = fighter(36.0, 127.0, 90.0)
    b = fighter(36.0, 127.25, 270.0)
    engine.world.add_entity(a)
    engine.world.add_entity(b)
    engine.tick()
    pair = frozenset((a.id, b.id))
    assert pair in engine.stca.alerts
    # b (no flight plan, not managed) loses its track: its alert ends with it
    engine.observation_model = SimpleNamespace(
        name="TEST", reset=lambda: None, publish_plots=lambda truth, time: None,
        track=lambda truth, time: ({k: v for k, v in truth.items() if k != b.id},
                                     {k: TrackQuality("TEST", 0.0, 0.0, True) for k in truth if k != b.id}),
    )
    engine.tick()
    assert pair not in engine.stca.alerts


def test_track_coverage_from_the_plot_age() -> None:
    from core.test.test_tracker import batch, tracker

    t = tracker()
    t.update(batch(0.0, [{"mode_s": 1}]))
    track = t.tracks[1]
    assert t.in_coverage(track, 12.0) and not t.in_coverage(track, 12.5)
    assert isinstance(FlightView.of_aircraft(fighter(36.0, 127.0, 0.0)).performance.service_ceiling_ft, float)
