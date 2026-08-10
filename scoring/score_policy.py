from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScorePolicy:
    """
    Defines game scoring rules.
    """

    conflict_penalty: float = 10.0