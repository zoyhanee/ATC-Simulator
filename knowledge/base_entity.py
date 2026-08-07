from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid4


@dataclass(slots=True)
class BaseEntity:
    """
    Base class for all simulation entities.
    """

    id: UUID = field(default_factory=uuid4)

    name: str = ""

    metadata: dict[str, Any] = field(default_factory=dict)