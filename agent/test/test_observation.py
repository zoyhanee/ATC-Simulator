"""
The agent's observation from the bus gives the core's own agent's decisions
(phase 0-5a, docs/architecture/21_phase0_engine_split.md section 15).

A headless WAO session runs with the rule-based agent inside the engine
(the golden path). A second agent, `agent.runner.BusAgent` with sending
off, reads the same session's bus at the same point of each tick (the
strips and MOA board published just before the engine's agent decides)
and decides on its own. Tick by tick both make the same decisions and
the same commands; only the CDCM's margin differs, by the strip's fuel
in whole minutes.
"""

from __future__ import annotations

import argparse
from collections import Counter

import pytest

from agent.observation import flight_id
from agent.runner import BusAgent
from controller.rule_based_wao import RuleBasedWAO
from runtime.simulation_engine import SimulationEngine
from runtime.world import World
from tools.run_headless import make_scenario


def _comparable(decision: dict) -> dict:
    """A decision record without the CDCM's numbers (its fuel: exact in the core, whole minutes on the strip)."""
    if decision["objective"] != "CDCM":
        return decision
    return {key: value for key, value in decision.items()
            if key not in ("rationale", "candidates", "confidence", "situation")}


def _command(command) -> tuple:
    return (type(command).__name__, command.aircraft_id, command.parameters(), command.issuer, command.decision_id)


class _Shadowed(SimulationEngine):
    """The engine with a bus agent beside its own: both decide on every tick from the same moment."""

    def setup_shadow(self, shadow: BusAgent) -> None:
        self.shadow = shadow
        self.ticks: list[tuple] = []
        run_own = self.core_tick.run_controller

        def run_both(picture, model, truth):
            return self._run_both(run_own, picture, model, truth)

        self.core_tick.run_controller = run_both      # the core's agents run inside its tick (runtime.core_tick)

    def _run_both(self, run_own, picture, model, truth):
        operations = self.operations
        operations.publish_flight_data(self.core_world)        # the strips and board as the agent sees them now
        observation = run_own(picture, model, truth)      # publishes the tick's system tracks
        own_commands = list(self.core.command_queue._commands)
        own = [decision.to_data() for decision in self.controller_runner.decisions]
        self.shadow.step()
        codec = self.core.control.codec
        shadow_commands = [command for message in self.shadow.inputs for command in codec.decode(message)]
        self.ticks.append((
            observation.tick, own, [d.to_data() for d in self.shadow.decisions],
            [_command(c) for c in own_commands], [_command(c) for c in shadow_commands],
        ))
        return observation


def _run(position: str, ticks: int, encounters: bool = True):
    args = argparse.Namespace(
        position=position, difficulty="HARD", start="09:00", duration=60.0, script=False, plan=None,
        civil=None, civil_start=0.0, no_separation=False, encounters=encounters,
        scoring=False,
    )
    scenario, _ = make_scenario(args, 1)
    engine = _Shadowed(world=World(), scenario=scenario)
    operations = engine.operations
    engine.set_controllers([RuleBasedWAO(operations.airspace, operations.trainee_position)])
    engine.setup_shadow(BusAgent(engine.bus, sending=False, whole_ticks=False))
    for _ in range(ticks):
        if engine.is_finished():
            break
        engine.tick()
    return engine


@pytest.mark.parametrize("position,ticks", [("WAO1", 1500), ("WAO6", 2200)])
def test_the_bus_agent_decides_as_the_cores_own(position, ticks):
    engine = _run(position, ticks)
    objectives = Counter()
    for tick, own, shadow, own_commands, shadow_commands in engine.ticks:
        assert [_comparable(d) for d in shadow] == [_comparable(d) for d in own], f"tick {tick}"
        assert shadow_commands == own_commands, f"tick {tick}"
        for decision in own:
            objectives[decision["objective"]] += 1
    # the session covers what the agent does: hand-offs both ways, CDCM, transit, separation
    for objective in ("ACCEPT_HANDOFF", "HANDOFF", "CDCM", "TRANSIT", "SEPARATION"):
        assert objectives[objective] > 0, (objective, objectives)
    assert engine.shadow.failed == 0


def test_a_flight_is_named_by_the_same_id_everywhere():
    assert flight_id("FALCON A") == flight_id("FALCON A")
    assert flight_id("FALCON A") != flight_id("FALCON B")
