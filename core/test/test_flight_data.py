"""
Phase 0-3b: the core's flight data (cleared values, fuel estimate) is
the source of the observation's and the strips' flight-data fields -
not the simulated aircraft (truth bridges T2, T15).
"""

from bus import v1
from controller.rule_based_wao import RuleBasedWAO
from core.flight_data import FlightDataStore
from operations.flight_data import strip_for
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario
from sim.traffic import reported_clearance

K = v1.CommandKind
FIX = v1.FixRef(identifier="MOA10-E", lat_deg=36.0, lon_deg=128.0, alt_ft=0.0)


def command(kind, value) -> v1.Command:
    return v1.Command(callsign="FALCON A", body=v1.CommandBody(**{kind_name(kind): value}))


def kind_name(kind) -> str:
    return {K.CMD_HEADING: "heading", K.CMD_ALTITUDE: "altitude", K.CMD_SPEED: "speed",
            K.CMD_RESUME_CRUISE: "resume_cruise", K.CMD_VERTICAL_SPEED: "vertical_speed",
            K.CMD_DIRECT_TO: "direct_to", K.CMD_HOLD: "hold", K.CMD_RESUME_NAV: "resume_nav"}[kind]


def test_clearances_follow_the_pseudo_pilot_semantics() -> None:
    store = FlightDataStore()
    store.open("F")
    store.apply_clearance("F", command(K.CMD_HEADING, v1.HeadingParams(heading_deg=270.0,
                                                                        turn_direction=v1.TurnDirection.TURN_LEFT)))
    store.apply_clearance("F", command(K.CMD_ALTITUDE, v1.AltitudeParams(altitude_ft=20000.0)))
    store.apply_clearance("F", command(K.CMD_SPEED, v1.SpeedParams(ground_speed_kt=None, mach=0.8)))
    r = store.get("F")
    assert (r.nav, r.heading, r.turn_direction, r.altitude, r.mach, r.cruise_speed) == \
        ("HEADING", 270.0, "L", 20000.0, 0.8, False)
    store.apply_clearance("F", command(K.CMD_DIRECT_TO, v1.DirectToParams(fix=FIX)))
    assert (r.nav, r.direct_to, r.heading) == ("LNAV", "MOA10-E", None)
    store.apply_clearance("F", command(K.CMD_HOLD, v1.HoldParams(fix=FIX, inbound_course_deg=None, leg_s=60.0,
                                                                  right_turns=True, speed_kt=300.0)))
    assert (r.nav, r.holding_fix, r.speed_kt, r.mach) == ("HOLD", "MOA10-E", 300.0, None)
    store.apply_clearance("F", command(K.CMD_VERTICAL_SPEED, v1.VerticalSpeedParams(vertical_speed_fpm=-1500.0)))
    assert (r.altitude, r.vertical_speed) == (None, -1500.0)
    # a counterpart position's clearance changes only what it gives
    store.apply_reported("F", reported_clearance(altitude=12000.0, cruise_speed=True))
    assert (r.nav, r.holding_fix, r.altitude, r.cruise_speed) == ("HOLD", "MOA10-E", 12000.0, True)
    store.report_fuel("F", 60.0)
    store.burn(30.0)
    assert r.fuel_min == 59.5
    assert r.cleared_values().holding_fix == "MOA10-E"


def _session(**extra):
    cfg = WAOSessionConfig(position="WAO1", difficulty="HARD", start_clock_s=9 * 3600, duration_s=1800, seed=1,
                           encounters=True, **extra)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    engine.set_controllers([RuleBasedWAO(ops.airspace, "WAO1")])
    return engine, ops


def test_flight_data_matches_what_the_aircraft_were_cleared_to() -> None:
    engine, ops = _session()
    checked = 0
    while not engine.is_finished():
        engine.tick()
        for aircraft in engine.world.aircraft():
            record = ops.flight_store.get(aircraft.id)
            if record is None:
                continue
            state = aircraft.state
            checked += 1
            assert record.altitude == state.target_altitude, aircraft.callsign
            assert record.mach == state.target_mach and record.cruise_speed == bool(state.cruise_speed)
            assert record.nav == aircraft.nav_mode.value
            assert record.fuel_min is None and state.fuel_minutes is None or \
                abs(record.fuel_min - state.fuel_minutes) < 1e-9
    assert checked > 1000
    stats = ops.coordination.stats
    assert stats["CO_CLEARANCE"] > 0 and stats["CO_PILOT_REPORT"] > 0


def test_observation_and_strips_do_not_read_the_aircraft_targets() -> None:
    engine, ops = _session()
    while not engine.last_observation or not any(
            ops.flight_store.get(a) for a in engine.last_observation.aircraft_states):
        engine.tick()
    aircraft = next(engine.world.get_entity(a) for a in engine.last_observation.aircraft_states
                    if ops.flight_store.get(a) is not None)
    cleared = ops.flight_store.get(aircraft.id).altitude
    # change the simulated aircraft behind the core's back (no clearance)
    aircraft.state.target_altitude = 41000.0
    aircraft.state.target_mach = 0.95
    engine.tick()
    seen = engine.last_observation.aircraft_states[aircraft.id]
    assert seen.target_altitude == cleared and seen.target_mach is None
    strip = strip_for(ops, aircraft.id)
    assert strip.cleared.altitude_ft == cleared and strip.cleared.mach is None
    assert strip.fuel_minutes == float(round(ops.flight_store.get(aircraft.id).fuel_min))
