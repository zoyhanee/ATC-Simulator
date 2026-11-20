import json

from commands.mcrc_commands import AcceptHandoffCommand, OfferHandoffCommand
from controller.rule_based_wao import RuleBasedWAO
from operations.sortie import SortieStatus
from recording.session_recorder import SessionRecorder
from runtime.sim_event import EventKind
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.wao_scenario import WAOScenario


def run_agent(seed: int = 7, recorder=None):
    engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=seed))
    agent = RuleBasedWAO(engine.world.operations.airspace, "WAO1")
    engine.set_controllers([agent])
    engine.recorder = recorder
    events = []
    while not engine.is_finished():
        events.extend(
            e for e in engine.tick().events if getattr(e, "kind", None)
        )
    return engine, events


def kinds(events, kind):
    return [e for e in events if e.kind == kind]


def test_rule_based_wao_hands_all_sorties_to_weapons_control() -> None:
    engine, events = run_agent()

    result = engine.result()
    assert result.completed and result.success
    assert kinds(events, EventKind.LOSS_OF_SEPARATION) == []
    assert kinds(events, EventKind.COMMAND_REJECTED) == []


def test_long_delay_triggers_reassignment_to_nearest_available_moa() -> None:
    engine, events = run_agent()

    reassigned = kinds(events, EventKind.MOA_REASSIGNED)
    falcon = [e for e in reassigned if e.data["callsign"] == "FALCON01"]
    assert len(falcon) == 1
    assert falcon[0].data["from_moa"] == "MOA 1"
    assert falcon[0].data["expected_wait_s"] > 600
    sortie = engine.world.operations.sorties["FALCON01"]
    assert sortie.assigned_moa == falcon[0].data["to_moa"]
    # nothing reserved by another sortie was taken
    assert sortie.assigned_moa not in ("MOA 88", "MOA 80")


def test_short_delay_holds_and_enters_planned_moa() -> None:
    engine, events = run_agent()

    eagle = engine.world.operations.sorties["EAGLE11"]
    assert eagle.assigned_moa == "MOA 88"
    assert eagle.status in (SortieStatus.WEAPONS_CONTROL, SortieStatus.COMPLETE)
    started = [
        e for e in kinds(events, EventKind.MISSION_STARTED)
        if e.data["callsign"] == "EAGLE11"
    ]
    released = [
        e for e in kinds(events, EventKind.MOA_RELEASED) if e.data["moa"] == "MOA 88"
    ]
    assert started and released
    assert started[0].sim_time >= released[0].sim_time


def test_scenario_is_deterministic_for_a_seed() -> None:
    _, first = run_agent(seed=3)
    _, second = run_agent(seed=3)

    summary = lambda evs: [(e.tick, e.kind, str(e.data)) for e in evs]  # noqa: E731
    assert summary(first) == summary(second)


def test_trainee_needs_to_accept_before_commanding() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    while not engine.world.operations.handoff.pending_for("WAO1"):
        engine.tick()
    aircraft_id = engine.world.operations.handoff.pending_for("WAO1")[0]

    engine.submit_command(
        OfferHandoffCommand(aircraft_id=aircraft_id, to_position="WC-MOA 1", issuer="WAO1")
    )
    result = engine.tick()
    assert result.command_results[0].success is False

    engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft_id, issuer="WAO1"))
    result = engine.tick()
    assert result.command_results[0].success is True
    assert engine.command_processor.authority.has_control(aircraft_id)


def test_reset_rebuilds_operations() -> None:
    engine = SimulationEngine(world=World(), scenario=WAOScenario())
    for _ in range(300):
        engine.tick()
    engine.reset()

    operations = engine.world.operations
    assert operations is not None
    assert engine.clock.tick == 0
    # background occupants are back in their MOAs
    assert operations.board.status("MOA 1").occupant == "VIPER11"


def test_session_recorder_writes_jsonl(tmp_path) -> None:
    path = tmp_path / "session.jsonl"
    recorder = SessionRecorder(
        str(path), scenario="WAO1", seed=7, position="WAO1", controller="RuleBasedWAO"
    )
    engine, _ = run_agent(recorder=recorder)
    recorder.close(engine.result())

    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert lines[0]["type"] == "header"
    assert lines[-1]["type"] == "footer"
    types = {line["type"] for line in lines}
    assert {"event", "radar"} <= types
    radar = next(line for line in lines if line["type"] == "radar" and line["tracks"])
    assert {"callsign", "lat", "lon", "alt_ft", "owner"} <= set(radar["tracks"][0])
