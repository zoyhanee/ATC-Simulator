from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(slots=True)
class BaseEvent:
    """
    Base class for all simulation events.

    An event represents an immutable fact that occurred
    during the simulation.
    """

    tick: int

    event_id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=utc_now)

    source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def event_type(self) -> str:
        return self.__class__.__name__