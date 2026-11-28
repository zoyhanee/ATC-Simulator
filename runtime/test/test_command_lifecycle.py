"""
Command records (command_id, receiver, objective, priority, status
lifecycle) and the event catalogue.
"""

import json

from commands.altitude_command import AltitudeCommand
from commands.heading_command import HeadingCommand
from commands.mcrc_commands import AcceptHandoffCommand
from replay.test.test_replay import H, events, record
from runtime.command_registry import CommandRegistry
from runtime.decision import Candidate, Decision
from runtime.event_catalog import EVENT_CATALOG, ontology_name
from runtime.sim_event import EventKind
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def test_every_event_kind_is_catalogued() -> None:
    kinds = {k for k in vars(EventKind).values() if isinstance(k, str) and k.isupper()}
    kinds |= {getattr(EventKind, n) for n in dir(EventKind) if n.isupper()}
    assert kinds <= set(EVENT_CATALOG)
    names = [v[0] for v in EVENT_CATALOG.values()]
    assert len(names) == len(set(names))
    assert all(n[0].isupper() and "_" not in n for n in names)
    assert ontology_name(EventKind.COMMAND_EXECUTED) == "CommandIssued"


def test_command_ids_are_deterministic() -> None:
    registry = CommandRegistry()
    assert [registry.new_id(5), registry.new_id(5), registry.new_id(6)] == ["5.c1", "5.c2", "6.c1"]


def _run(tmp_path, decide=False):
    path = tmp_path / "cmd.jsonl"
    cfg = WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=900, seed=3)
    done = set()

    def script(engine):
        ops = engine.world.operations
        for aircraft in list(engine.world.aircraft()):
            if ops.handoff.offered_to(aircraft.id) == "WAO1" and aircraft.id not in done:
                done.add(aircraft.id)
                engine.submit_command(AcceptHandoffCommand(aircraft_id=aircraft.id, issuer="WAO1"))
                heading = HeadingCommand(aircraft_id=aircraft.id, heading=(aircraft.state.heading + 90) % 360, issuer="WAO1")
                if decide and len(done) == 1:
                    decision = Decision(
                        decision_id="WAO1-H-1", decision_maker="WAO1", target=ops.callsign_for(aircraft.id),
                        objective="SEPARATION", rationale="test", time=engine.time, tick=engine.clock.tick,
                        candidates=[Candidate("turn")], selected="turn",
                    )
                    heading.decision_id = decision.decision_id
                    engine.submit_decision(decision)
                engine.submit_command(heading)
                engine.submit_command(AltitudeCommand(aircraft_id=aircraft.id, altitude=30000.0, issuer="WAO1"))
                engine.submit_command(AltitudeCommand(aircraft_id=aircraft.id, altitude=20000.0, issuer="WAO1"))

    engine = record(path, WAOTrainingScenario(config=cfg), ai=False, script=script)
    return engine, events(path), path


def test_lifecycle_and_receivers(tmp_path) -> None:
    engine, log, path = _run(tmp_path, decide=True)
    issued = {e["data"]["command_id"]: e for e in log if e["kind"] == "COMMAND_EXECUTED"}
    accept = next(e for e in issued.values() if e["data"]["command"] == "AcceptHandoffCommand")
    assert accept["data"]["receiver"].startswith("DEP-")
    heading = next(e for e in issued.values() if e["data"]["command"] == "HeadingCommand")
    assert heading["data"]["receiver"] == heading["target"]
    assert heading["data"]["objective"] == "SEPARATION" and heading["data"]["priority"] == "HIGH"
    assert heading["data"]["status"] == "ACKNOWLEDGED"

    records = engine.command_log.records
    h = records[heading["data"]["command_id"]]
    assert [s for s, _t in h.history] == ["VALIDATED", "ISSUED", "ACKNOWLEDGED", "EXECUTING", "COMPLETED"]
    assert records[accept["data"]["command_id"]].status == "COMPLETED"

    # the first altitude command is replaced by the second: CANCELLED
    altitudes = [e for e in issued.values() if e["data"]["command"] == "AltitudeCommand"][:2]
    first = records[altitudes[0]["data"]["command_id"]]
    assert first.status == "CANCELLED"
    superseded = next(e for e in log if e["kind"] == "COMMAND_SUPERSEDED")
    assert superseded["data"]["command_id"] == first.command_id
    assert superseded["data"]["superseded_by_command"] == altitudes[1]["data"]["command_id"]

    # every completion names its command
    for e in log:
        if e["kind"] == "COMMAND_COMPLETED":
            assert e["data"]["command_id"] in records

    header = json.loads(open(path).readline())
    assert header["schema_version"] >= "1.2"
    assert header["event_catalog"]["COMMAND_EXECUTED"] == {"name": "CommandIssued", "category": "Command"}


def test_rejected_command_is_recorded(tmp_path) -> None:
    from uuid import uuid4

    from runtime.simulation_engine import SimulationEngine
    from runtime.world import World

    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(
        config=WAOSessionConfig(position="WAO1", start_clock_s=10 * H, duration_s=600, seed=3)))
    engine.submit_command(HeadingCommand(aircraft_id=uuid4(), heading=90, issuer="WAO1"))
    step = engine.tick()
    record_ = next(iter(engine.command_log.records.values()))
    assert record_.status == "REJECTED"
    assert any(e.kind == EventKind.COMMAND_REJECTED and e.data["command_id"] == record_.command_id
               for e in step.events)
