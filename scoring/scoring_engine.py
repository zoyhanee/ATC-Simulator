from __future__ import annotations

from conflict.conflict_result import ConflictResult
from scoring.score_policy import ScorePolicy
from scoring.score_result import ScoreResult


class ScoringEngine:
    """
    Calculates game score from simulation events.
    """

    def __init__(
        self,
        policy: ScorePolicy | None = None,
        initial_score: float = 1000.0,
    ) -> None:
        self.policy = policy or ScorePolicy()
        self.score = initial_score

    def evaluate(
        self,
        conflicts: list[ConflictResult],
    ) -> ScoreResult:
        conflict_count = len(conflicts)

        conflict_penalty = (
            conflict_count
            * self.policy.conflict_penalty
        )

        score_delta = -conflict_penalty

        previous_score = self.score
        self.score += score_delta

        return ScoreResult(
            previous_score=previous_score,
            score_delta=score_delta,
            current_score=self.score,
            conflict_count=conflict_count,
            conflict_penalty=conflict_penalty,
        )

    def reset(
        self,
        score: float = 1000.0,
    ) -> None:
        self.score = score