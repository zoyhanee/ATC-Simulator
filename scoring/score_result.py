from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ScoreResult:
    """
    Score produced by one scoring evaluation.
    """

    previous_score: float
    score_delta: float
    current_score: float
    conflict_count: int
    conflict_penalty: float
    breakdown: dict[str, float] = field(default_factory=dict)
