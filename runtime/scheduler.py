from __future__ import annotations

from dataclasses import dataclass, field
from runtime.clock import SimulationClock
from runtime.event_queue import EventQueue, ScheduledEvent
from runtime.event import BaseEvent


@dataclass(slots=True)
class Scheduler:
    """
    Schedules events for future execution based on simulation time.
    """

    clock: SimulationClock
    queue: EventQueue = field(default_factory=EventQueue)

    def schedule(
        self,
        event: BaseEvent,
        *,
        delay: int | None = None,
        execute_tick: int | None = None,
        priority: int = 0,
    ) -> None:
        """
        Schedule an event.

        Exactly one of `delay` or `execute_tick` may be specified.
        """

        if delay is not None and execute_tick is not None:
            raise ValueError(
                "Specify either delay or execute_tick, not both."
            )

        if execute_tick is None:
            execute_tick = self.clock.tick + (delay or 0)

        self.queue.push(
            ScheduledEvent(
                tick=execute_tick,
                event=event,
                priority=priority,
            )
        )

    def pop_ready_events(self) -> list[ScheduledEvent]:
        """
        Return all events ready to execute at the current tick.
        """
        return self.queue.pop_ready(self.clock.tick)

    def clear(self) -> None:
        """Remove all scheduled events."""
        self.queue.clear()

    def empty(self) -> bool:
        """Return True if no events are scheduled."""
        return self.queue.empty()

    def __len__(self) -> int:
        """Return the number of scheduled events."""
        return len(self.queue)