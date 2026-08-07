from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from runtime.event import BaseEvent
from runtime.world import World

EventHandler = Callable[[World, BaseEvent], None]


@dataclass(slots=True)
class EventProcessor:
    """
    Processes simulation events and applies them to the world.
    """

    world: World

    _handlers: dict[type[BaseEvent], EventHandler] = field(
        default_factory=dict
    )

    def register(
        self,
        event_type: type[BaseEvent],
        handler: EventHandler,
    ) -> None:
        """
        Register an event handler.
        """
        self._handlers[event_type] = handler

    def unregister(
        self,
        event_type: type[BaseEvent],
    ) -> None:
        """
        Remove a registered event handler.
        """
        self._handlers.pop(event_type, None)

    def process(
        self,
        event: BaseEvent,
    ) -> bool:
        """
        Process a single event.

        Returns
        -------
        bool
            True if the event was handled.
        """

        handler = self._handlers.get(type(event))

        if handler is None:
            return False

        handler(self.world, event)

        return True

    def clear(self) -> None:
        """
        Remove all registered handlers.
        """
        self._handlers.clear()

    def has_handler(
        self,
        event_type: type[BaseEvent],
    ) -> bool:
        """
        Return True if a handler is registered.
        """
        return event_type in self._handlers

    def __len__(self) -> int:
        """
        Return the number of registered handlers.
        """
        return len(self._handlers)