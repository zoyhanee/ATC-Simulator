from __future__ import annotations

from dataclasses import dataclass, field

from runtime.clock import SimulationClock
from runtime.event import BaseEvent
from runtime.scheduler import Scheduler
from runtime.world import World


@dataclass(slots=True)
class SimulationEngine:
    """
    Central runtime orchestrator.

    The SimulationEngine advances simulation time and
    coordinates all runtime subsystems.
    """

    world: World

    clock: SimulationClock = field(default_factory=SimulationClock)

    scheduler: Scheduler = field(init=False)

    def __post_init__(self) -> None:
        self.scheduler = Scheduler(self.clock)

    def tick(self) -> list[BaseEvent]:
        """
        Advance the simulation by one tick.

        Returns
        -------
        list[BaseEvent]
            Events that are ready to execute at the current tick.
        """

        self.clock.advance()

        scheduled_events = self.scheduler.pop_ready_events()

        return [scheduled.event for scheduled in scheduled_events]

    def reset(self) -> None:
        """
        Reset the simulation runtime.
        """

        self.clock.reset()
        self.scheduler.clear()