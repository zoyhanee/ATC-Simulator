from __future__ import annotations

from dataclasses import dataclass, field

from runtime.clock import SimulationClock
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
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

    event_processor: EventProcessor = field(init=False)

    def __post_init__(self) -> None:
        self.scheduler = Scheduler(self.clock)
        self.event_processor = EventProcessor(self.world)

    def tick(self) -> list[BaseEvent]:
        """
        Advance the simulation by one tick.

        Returns
        -------
        list[BaseEvent]
            Events processed during this tick.
        """

        self.clock.advance()

        scheduled_events = self.scheduler.pop_ready_events()

        processed_events: list[BaseEvent] = []

        for scheduled in scheduled_events:
            self.event_processor.process(scheduled.event)
            processed_events.append(scheduled.event)

        return processed_events

    def reset(self) -> None:
        """
        Reset the simulation runtime.
        """

        self.clock.reset()
        self.scheduler.clear()