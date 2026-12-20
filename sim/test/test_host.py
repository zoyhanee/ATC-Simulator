"""
The simulator control channel (phase 0-4d2): a console steers the simulator only with
SimControl and reads SimStatus and the InstructorPicture (sim.host, console.sim_link).
"""

import json

import pytest

from bus import default_bus, topics, v1
from console.picture import ConsolePicture
from console.sim_link import RESEND_LIMIT, SimLink
from controller.rule_based_wao import RuleBasedWAO
from operations.runway import runway_directions
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.drill_scenario import DrillScenario
from scenario.session_setup import SessionSetup
from scenario.sortie_plan import WAOSessionConfig
from sim.host import SimulatorHost

S = v1.SimRunState


def core_agent(host: SimulatorHost) -> RuleBasedWAO:
    """The AI WAO the session's core built itself (phase 0-6c6a): the host holds none."""
    agents = host.engine.core_tick.controllers
    assert len(agents) == 1 and isinstance(agents[0], RuleBasedWAO)
    return agents[0]


def drill_host(ai=True, **kwargs) -> SimulatorHost:
    setup = SessionSetup(scenario="DRILL-CONFLICT", ai=ai)
    return SimulatorHost(default_bus(), setup, record=kwargs.pop("record", False), **kwargs)


@pytest.fixture
def drill():
    """A CONFLICT drill with the AI WAO, a console's link and picture on its bus."""
    host = drill_host()
    link, picture = SimLink(host.bus), ConsolePicture(host.bus)
    yield host, link, picture
    host.close()


def settle(host, link, picture=None) -> None:
    host.poll()
    link.update()
    if picture is not None:
        picture.update()


def test_pause_step_and_speed_go_through_the_channel(drill) -> None:
    host, link, picture = drill
    settle(host, link, picture)
    assert link.status.state == S.SR_RUNNING and link.speed == 4 and link.status.scenario == "DRILL-CONFLICT"
    link.step()                                    # only while paused
    settle(host, link)
    assert link.take_refusals() == ["step: not paused"]
    link.pause()
    settle(host, link)
    assert link.paused
    assert host.pump(10.0) == 0                    # paused: no tick however long the frame
    tick = host.engine.clock.tick
    link.step()
    link.step()
    settle(host, link, picture)
    assert host.engine.clock.tick == tick + 2 and picture.time_s == host.engine.time
    link.set_speed(16)
    link.set_speed(3)                              # not a speed: refused, the outcome of each request comes
    settle(host, link)
    assert link.speed == 16 and link.take_refusals() == ["speed x3"]
    link.resume()
    settle(host, link)
    assert host.pump(0.5) == 8                     # x16 for half a wall second


def test_a_reset_starts_the_session_over_on_the_same_bus(drill) -> None:
    host, link, picture = drill
    for _ in range(30):
        host.step()
    settle(host, link, picture)
    sessions, readers = picture.sessions, {t: len(host.bus._readers.get(t, ())) for t in topics.TYPES}
    old = host.engine
    link.reset()
    settle(host, link, picture)
    assert host.engine is not old and host.engine.clock.tick == 0
    assert picture.sessions == sessions + 1 and picture.time_s == 0.0
    # the old engine's readers are closed: the bus has the same readers as before
    assert {t: len(host.bus._readers.get(t, ())) for t in topics.TYPES} == readers


def test_an_engine_closes_its_readers_on_a_shared_bus() -> None:
    from bus.inproc import InProcessBus

    bus = InProcessBus()
    engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="CONFLICT"), bus=bus)
    assert any(bus._readers.values())
    engine.close()
    assert not any(bus._readers.values())


def test_a_load_starts_the_setup_and_reports_it() -> None:
    host = drill_host(ai=False)
    link, picture = SimLink(host.bus), ConsolePicture(host.bus)
    try:
        config = WAOSessionConfig(position="WAO3", difficulty="HARD", seed=5, duration_s=1800.0)
        link.load(SessionSetup(scenario="WAO3", config=config, ai=True).to_json())
        settle(host, link, picture)
        assert host.operations.trainee_position == "WAO3" and picture.trainee_position == "WAO3"
        status = link.status
        assert status.scenario == "WAO3" and status.ai_available and status.ai_enabled
        reported = SessionSetup.from_json(link.setup_json)
        assert reported.config.difficulty == "HARD" and reported.config.seed == 5
        # a setup the simulator cannot start is refused, the running session goes on
        link.load(SessionSetup(scenario="NOWHERE").to_json())
        bad = SessionSetup(scenario="WAO3", config=WAOSessionConfig(position="WAO3", difficulty="BOGUS"))
        link.load(bad.to_json())
        settle(host, link)
        assert link.take_refusals() == ["scenario NOWHERE", "difficulty BOGUS"]
        assert link.status.scenario == "WAO3" and host.operations.trainee_position == "WAO3"
    finally:
        host.close()


def test_the_instructor_sets_runway_and_wind_while_paused() -> None:
    host = SimulatorHost(default_bus(), SessionSetup(scenario="WAO1", config=WAOSessionConfig(seed=3)), record=False)
    link, picture = SimLink(host.bus), ConsolePicture(host.bus)
    try:
        link.pause()
        settle(host, link, picture)
        base = next(b for b, s in host.operations.runways.items() if s.active is not None)
        state = host.operations.runways[base]
        other = next(d.label for d in runway_directions(host.operations.aerodrome_for(base)) if d.label != state.active.label)
        tick = host.engine.clock.tick
        link.set_runway(base, other)
        link.set_wind(base, 370.0, -5.0)           # kept a direction and a speed
        link.set_runway("NOWHERE", "33")
        settle(host, link, picture)
        assert host.engine.clock.tick == tick      # no tick: the picture shows it at once
        aerodrome = picture.aerodromes[base]
        assert aerodrome.active_runway == other and aerodrome.manual
        assert aerodrome.wind_direction_deg == pytest.approx(10.0) and aerodrome.wind_speed_kt == 0.0
        assert link.take_refusals() == ["base NOWHERE"]
        link.set_runway(base, None)                # back to the wind
        settle(host, link, picture)
        assert not picture.aerodromes[base].manual
    finally:
        host.close()


def test_ai_traffic_and_notes(tmp_path) -> None:
    host = drill_host(record=True, log_dir=str(tmp_path))
    link = SimLink(host.bus)
    try:
        # the log's header is made from the session's plan and announced with the session (0-6c6f)
        announced = json.loads(host.engine._session_info.record_json)
        assert announced["header"] == host.recorder.header and announced["name"] in host.recorder.path
        assert announced["header"]["position"] == "WAO1" and announced["header"]["metadata"]["session"] is not None
        link.set_ai(False)
        link.note("CLEARANCE", json.dumps({"callsign": "VIPER11", "text": "VIPER11 CLIMB FL250"}))
        link.note("SCORE", "{}")                   # not a note a console may write
        link.set_traffic("REPLAY")                 # a recording is not chosen this way
        settle(host, link)
        assert not link.status.ai_enabled and not core_agent(host).enabled
        assert link.take_refusals() == ["note SCORE", "traffic REPLAY"]
        host.close()
        records = [json.loads(line) for path in tmp_path.iterdir() for line in path.read_text().splitlines()]
        notes = [(r["kind"], r["data"]) for r in records if r.get("type") == "note"]
        assert ("AI_TOGGLED", {"enabled": False}) in notes
        assert ("CLEARANCE", {"callsign": "VIPER11", "text": "VIPER11 CLIMB FL250"}) in notes
    finally:
        host.close()


def test_the_instructor_picture_is_built_only_for_a_reader(drill) -> None:
    host, link, _picture = drill
    published = getattr(host.bus, "published", None)
    for _ in range(5):
        host.step()
    if published is not None:
        assert published[topics.INSTRUCTOR] == 0
    link.want_instructor(True)
    seen = set()
    while not host.engine.is_finished() and host.engine.clock.tick < 900:
        host.step()
        link.update()
        truth = link.instructor
        assert truth.stamp.tick == host.engine.clock.tick and truth.score is None   # scoring off
        seen |= {frozenset((p.first, p.second)) for p in truth.los}
        if truth.ai_notes and truth.routes:
            break
    assert truth.ai_notes and truth.routes
    callsigns = {r.callsign for r in truth.routes}
    assert all(len(r.lat_deg) == len(r.lon_deg) >= 1 for r in truth.routes) and callsigns
    link.want_instructor(False)
    assert not host.bus.has_readers(topics.INSTRUCTOR)


def test_the_host_runs_the_session_as_the_engine_alone_does() -> None:
    """The host adds no behaviour: a drill with the AI ends as the bare engine's."""

    host = drill_host(scoring=True)
    try:
        while host.step():
            pass
        engine = SimulationEngine(world=World(), scenario=DrillScenario(drill="CONFLICT"))
        ops = engine.operations
        engine.set_controllers([RuleBasedWAO(ops.airspace, ops.trainee_position)])
        while not engine.is_finished():
            engine.tick()
        assert host.engine.time == engine.time
        assert host.engine.result() == engine.result()
    finally:
        host.close()


def test_a_session_setup_round_trips_with_its_day_plan() -> None:
    from scenario.wao_training_scenario import WAOTrainingScenario

    config = WAOSessionConfig(position="WAO2", difficulty="SURGE", seed=11, daily_sorties={"SEOSAN": 40.0})
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config))
    plan = engine.operations.day_plan
    config.day_plan = plan
    assert plan is not None
    plan.confirmed = True
    setup = SessionSetup(scenario="WAO2", config=config, traffic="LIVE", ai=True)
    again = SessionSetup.from_json(setup.to_json())
    assert json.loads(again.to_json()) == json.loads(setup.to_json())   # 27340 == 27340.0
    assert again.config.day_plan.confirmed and again.config.day_plan.source == plan.source
    with pytest.raises(ValueError):
        SessionSetup.from_dict({"traffic": "RADIO"})


def test_a_setup_that_does_not_start_leaves_the_bus_clean(monkeypatch) -> None:
    host = drill_host(ai=False)
    link = SimLink(host.bus)
    try:
        readers = {t: len(host.bus._readers.get(t, ())) for t in topics.TYPES}
        config = WAOSessionConfig(position="WAO2", daily_sorties={"SEOSAN": "x"})   # fails in the generator
        link.load(SessionSetup(scenario="WAO2", config=config).to_json())
        settle(host, link)
        assert len(link.take_refusals()) == 1
        # the previous setup started again, and the failed engine left no reader behind
        assert link.status.scenario == "DRILL-CONFLICT" and link.status.state == S.SR_RUNNING
        assert {t: len(host.bus._readers.get(t, ())) for t in topics.TYPES} == readers
        assert host.step()
        # the same setup again (a reset) that does not start: nothing ticks, the console is told
        import sim.host as host_module

        def broken(*args, **kwargs):
            raise RuntimeError("no scenario")

        monkeypatch.setattr(host_module, "DrillScenario", broken)
        link.reset()
        settle(host, link)
        assert link.take_refusals() == ["RuntimeError: no scenario"]
        assert host.halted and link.finished and not host.step() and host.pump(5.0) == 0
        monkeypatch.undo()
        link.reset()
        settle(host, link)
        assert not host.halted and host.step()
    finally:
        host.close()


def test_the_traffic_switch_reloads_with_a_new_setup(drill) -> None:
    host, link, picture = drill
    settle(host, link, picture)
    old_setup, sessions = host.setup, picture.sessions
    link.set_traffic("SIM")
    settle(host, link, picture)
    assert host.setup is not old_setup and host.setup.traffic == "SIM" and picture.sessions == sessions + 1


def test_a_late_console_sees_only_the_running_session() -> None:
    host = drill_host(ai=False)
    try:
        link = SimLink(host.bus)
        link.load(SessionSetup(scenario="WAO1", config=WAOSessionConfig(seed=3)).to_json())
        settle(host, link)
        late = ConsolePicture(host.bus)
        late.update()
        assert late.sessions == 1 and late.trainee_position == "WAO1"
        assert late.session.scenario == "WAOTrainingScenario"
    finally:
        host.close()


def test_the_instructor_picture_comes_again_while_paused(drill) -> None:
    host, link, _picture = drill
    while not core_agent(host).rationale and host.step():
        pass
    link.pause()
    link.want_instructor(True)
    host.pump(0.0)
    link.update()
    first = link.instructor
    assert first is not None and first.ai_notes
    link.want_instructor(False)
    link.want_instructor(True)                       # the overlay off and on again, still paused
    host.pump(0.0)
    link.update()
    assert link.instructor is not None and link.instructor.stamp.tick == first.stamp.tick
    link.set_ai(False)
    host.pump(0.0)
    link.update()
    assert link.instructor.ai_notes == []            # the AI's notes go at once, also paused


def test_a_second_key_press_acts_on_the_request_not_the_old_status(drill) -> None:
    host, link, _picture = drill
    settle(host, link)
    link.pause()
    assert link.paused                               # before the simulator answers
    link.resume() if link.paused else link.pause()
    link.set_speed(8)
    assert link.speed == 8
    settle(host, link)
    assert not link.paused and link.speed == 8 and link.status.speed == 8
    link.set_speed(3)                                # refused: the status speaks again
    settle(host, link)
    assert link.speed == 8 and link.take_refusals() == ["speed x3"]


def test_the_control_channel_outlives_a_session_end(drill) -> None:
    host, link, _picture = drill
    link.set_speed(3)                                # refused, then a load in the same batch
    link.reset()
    settle(host, link)
    assert link.take_refusals() == ["speed x3"]


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_a_request_with_no_answer_goes_again_and_runs_once() -> None:
    # 0-4d3: on DDS the first request may go before the console's writer and the simulator's
    # reader have met; the console sends it again, the simulator carries it out once
    host = drill_host(ai=False)
    clock = Clock()
    link = SimLink(host.bus, clock=clock)
    try:
        link.pause()
        settle(host, link)
        tick = host.engine.clock.tick
        request = link.step()
        clock.now += 1.5                              # no answer yet (nothing read the request)
        link.update()                                 # so it goes again
        assert link.pending and host.bus.published[topics.SIM_CONTROL] == 3
        settle(host, link)                            # both copies arrive
        assert host.engine.clock.tick == tick + 1     # one tick, not two
        assert link.answered(request) and not link.pending and link.take_refusals() == []
    finally:
        host.close()


def test_a_request_never_answered_is_given_up() -> None:
    bus = default_bus()
    clock = Clock()
    link = SimLink(bus, clock=clock)                  # no simulator on this bus
    link.pause()
    assert link.paused
    for _ in range(RESEND_LIMIT + 2):
        clock.now += 1.5
        link.update()
    assert not link.pending and not link.paused
    assert link.take_refusals() == ["no answer from the simulator"]


def test_the_setup_goes_apart_from_the_status(drill) -> None:
    # 0-4d3: the setup (with the whole day plan) only when it changes, not with each status
    host, link, _picture = drill
    settle(host, link)
    assert link.ready and SessionSetup.from_json(link.setup_json).scenario == "DRILL-CONFLICT"
    assert not hasattr(link.status, "setup_json")
    sent = host.bus.published[topics.SIM_SETUP]
    link.set_speed(8)
    host.pump(5.0)
    assert host.bus.published[topics.SIM_SETUP] == sent
    link.set_ai(False)
    settle(host, link)
    assert host.bus.published[topics.SIM_SETUP] == sent + 1 and not SessionSetup.from_json(link.setup_json).ai
