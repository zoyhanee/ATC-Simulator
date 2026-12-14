"""
Phase 0-3: system track numbers and flight-plan correlation by the SSR
(Mode 3/A) code (docs/architecture/21 5.3).
"""

from bus import InProcessBus, topics, v1
from core.test.test_tracker import VALID, batch, tracker
from operations.ssr import CIVIL_BLOCK, MILITARY_BLOCK, SPECIAL, SsrCodes, fmt_code
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario

A3 = VALID | v1.PLOT_MODE3A_VALID


def test_ssr_codes_are_discrete_and_in_their_block() -> None:
    codes = SsrCodes()
    military = [codes.assign(f"M{i}", military=True) for i in range(20)]
    civil = [codes.assign(f"C{i}", military=False) for i in range(20)]
    assert len(set(military + civil)) == 40
    assert all(MILITARY_BLOCK[0] <= c <= MILITARY_BLOCK[1] for c in military)
    assert all(CIVIL_BLOCK[0] <= c <= CIVIL_BLOCK[1] for c in civil)
    assert not SPECIAL & set(military + civil)
    assert codes.assign("M3", military=True) == military[3]          # stable
    assert fmt_code(military[0]) == "4001" and fmt_code(civil[0]) == "2001"
    assert all(set(fmt_code(c)) <= set("01234567") for c in military + civil)


def test_track_numbers_and_correlation() -> None:
    t = tracker()
    t.set_flight_plans({0o4001: "FALCON A"})
    t.update(batch(0.0, [{"mode_s": 1, "mode3a": 0o4001, "valid": A3},
                         {"mode_s": 2, "mode3a": 0o2001, "valid": A3},
                         {"mode_s": 3}]))
    tracks = t.tracks
    assert [tracks[a].track_number for a in (1, 2, 3)] == [1, 2, 3]
    assert tracks[1].callsign == "FALCON A"
    assert tracks[2].callsign == "" and tracks[2].mode3a == 0o2001     # code of no plan
    assert tracks[3].callsign == "" and tracks[3].mode3a == 0          # no Mode 3/A
    # the number stays with the track; a plot without Mode 3/A keeps the code
    t.update(batch(1.0, [{"mode_s": 1, "valid": VALID}]))
    assert tracks[1].track_number == 1 and tracks[1].callsign == "FALCON A"
    # a new track after one coasted out gets the next number
    t.update(batch(60.0, [{"mode_s": 4, "mode3a": 0o4001, "valid": A3}]))
    assert list(t.tracks) == [4] and t.tracks[4].track_number == 4


def test_system_track_batch_crosses_the_bus() -> None:
    t = tracker()
    t.set_flight_plans({0o4001: "FALCON A"})
    t.update(batch(0.0, [{"mode_s": 1, "mode3a": 0o4001, "valid": A3}, {"mode_s": 2}]))
    bus = InProcessBus()
    reader = bus.reader(topics.SYSTEM_TRACKS)
    bus.publish(topics.SYSTEM_TRACKS, t.batch(0, 2.0))
    message = reader.take()[0]
    assert list(message.track_number) == [1, 2]
    assert list(message.callsign) == ["FALCON A", ""]
    assert list(message.plot_age_s) == [2.0, 2.0]


def test_session_tracks_are_correlated_with_their_flight_plans() -> None:
    cfg = WAOSessionConfig(position="WAO6", difficulty="HARD", start_clock_s=13 * 3600, duration_s=900, seed=3)
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=cfg))
    ops = engine.world.operations
    reader = engine.bus.reader(topics.SYSTEM_TRACKS)
    while not engine.is_finished():
        engine.tick()
    model = engine.observation_model
    assert model.correlated > 0 and model.uncorrelated == 0
    quality = engine.last_observation.quality
    assert quality
    numbers = [q.track_number for q in quality.values()]
    assert len(set(numbers)) == len(numbers) and min(numbers) >= 1
    for aircraft_id, q in quality.items():
        callsign = ops.callsign_for(aircraft_id)
        assert q.callsign == callsign
        assert q.mode3a == ops.ssr.code_of(callsign)
    last = reader.take()[-1]
    assert set(last.callsign) >= {q.callsign for q in quality.values()}


def test_scenario_without_flight_plans_stays_uncorrelated() -> None:
    from runtime.observation_model import make_observation_model
    from scenario.conflict_scenario import ConflictScenario

    scenario = ConflictScenario()
    scenario.observation_model = make_observation_model("RADAR_NET", seed=1)
    engine = SimulationEngine(world=World(), scenario=scenario)
    for _ in range(30):
        engine.tick()
    model = engine.observation_model
    assert model.uncorrelated > 0 and model.correlated == 0
    assert engine.last_observation.aircraft_states
