"""
The bus agent controls a session on its own (phase 0-5a): the engine runs
without an agent of its own, the BusAgent reads its messages after every
tick and its inputs reach the core at the next one. The core records the
agent as staffing the position (0-5b).
"""

from collections import Counter

from agent.runner import BusAgent
from bus import topics, v1
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from scenario.sortie_plan import WAOSessionConfig
from scenario.wao_training_scenario import WAOTrainingScenario


def test_the_bus_agent_runs_the_position():
    config = WAOSessionConfig(position="WAO1", seed=1, difficulty="HARD")
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config, live_traffic=None))
    agent = BusAgent(engine.bus)
    events = engine.bus.reader(topics.EVENTS)
    results = engine.bus.reader(topics.CONTROL_RESULT)
    kinds, makers, outcomes, sent, staffed = Counter(), Counter(), Counter(), [], []
    for _ in range(1500):
        engine.tick()
        sent += agent.step()
        for event in events.take():
            kinds[event.kind] += 1
            if event.kind == "DECISION_MADE":
                makers[event.source] += 1
            if event.kind == "CONTROLLER_STAFFED":
                staffed.append((event.stamp.tick, event.source))
        for result in results.take():
            for outcome in result.outcomes:
                outcomes[v1.CommandStatus(outcome.status).name] += 1
    assert agent.acting_position == "WAO1"
    assert sent and all(i.issuer == "WAO1" and i.agent == "RuleBasedWAO" for i in sent)
    # its decisions are recorded as the agent's, and its commands carried out
    assert makers["RuleBasedWAO@WAO1"] == sum(1 for i in sent if i.decision)
    assert kinds["HANDOFF_ACCEPTED"] > 0 and kinds["TRACK_IDENTITY_CHANGED"] > 0 and kinds["HANDOFF_OFFERED"] > 0
    assert outcomes["CS_REJECTED"] <= 1 and outcomes["CS_ACKNOWLEDGED"] > 10, outcomes
    # a human until its first input, then the agent; every input was answered within a tick
    assert [agent for _tick, agent in staffed] == ["HUMAN@WAO1", "RuleBasedWAO@WAO1"], staffed
    assert agent.held == 0 and not agent.pending and agent.failed == 0


def test_an_agent_that_joins_later_gets_the_whole_picture():
    """Strips, board and alerts are sent when they change; a reader that joins mid-session still gets them all."""
    from console.picture import ConsolePicture

    config = WAOSessionConfig(position="WAO1", seed=1, difficulty="HARD")
    engine = SimulationEngine(world=World(), scenario=WAOTrainingScenario(config=config, live_traffic=None))
    console = ConsolePicture(engine.bus)
    for _ in range(600):
        engine.tick()
        console.update()
    agent = BusAgent(engine.bus)
    for _ in range(300):
        engine.tick()
        console.update()
        agent.step()
        assert agent.picture.strips == console.strips
        assert agent.picture.moas == console.moas
        assert agent.picture.alerts == console.alerts
    assert agent.failed == 0 and agent.sent > 0
