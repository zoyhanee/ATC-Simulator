from __future__ import annotations

from dataclasses import dataclass, field

from commands.command_result import CommandResult
from runtime.event import BaseEvent


@dataclass(frozen=True, slots=True)
class SimulationStepResult:
    """
    Result produced by one simulation tick.
    """

    tick: int

    events: list[BaseEvent] = field(
        default_factory=list,
    )

    command_results: list[CommandResult] = field(
        default_factory=list,
    )