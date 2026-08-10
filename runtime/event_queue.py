from __future__ import annotations

import heapq
from dataclasses import dataclass, field
from itertools import count
from runtime.event import BaseEvent


_sequence = count()


@dataclass(slots=True)
class ScheduledEvent:
    """
    Event scheduled for future execution.
    """

    tick: int
    event: BaseEvent
    priority: int = 0

    sequence: int = field(init=False)

    def __post_init__(self) -> None:
        self.sequence = next(_sequence)


@dataclass(slots=True)
class EventQueue:
    """
    Priority queue for scheduled events.

    Priority Order

    1. Tick
    2. Priority
    3. Insertion Order
    """

    _queue: list[tuple[int, int, int, ScheduledEvent]] = field(
        default_factory=list
    )

    def push(self, event: ScheduledEvent) -> None:
        heapq.heappush(
            self._queue,
            (
                event.tick,
                event.priority,
                event.sequence,
                event,
            ),
        )

    def pop_ready(self, current_tick: int) -> list[ScheduledEvent]:
        ready: list[ScheduledEvent] = []

        while self._queue and self._queue[0][0] <= current_tick:
            _, _, _, event = heapq.heappop(self._queue)
            ready.append(event)

        return ready

    def peek(self) -> ScheduledEvent | None:
        if self.empty():
            return None

        return self._queue[0][3]

    def clear(self) -> None:
        self._queue.clear()

    def empty(self) -> bool:
        return len(self._queue) == 0

    def __len__(self) -> int:
        return len(self._queue)