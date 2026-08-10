from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    """
    Result of a scenario evaluation.
    """

    completed: bool
    success: bool
    reason: str | None = None