from __future__ import annotations

from typing import Any, Iterable

from conflict.conflict_result import ConflictResult
from runtime.sim_event import EventKind
from scoring.score_policy import ScorePolicy
from scoring.score_result import ScoreResult


class ScoringEngine:
    """
    Calculates the session score.

    `evaluate` keeps the legacy per-tick conflict penalty.
    `evaluate_step` is event based: a loss of separation costs a
    fixed onset penalty plus a small per-second penalty, timely
    hand-offs are rewarded and holding / late acceptance cost a
    little. The same function is used as the agent reward.
    """

    def __init__(
        self,
        policy: ScorePolicy | None = None,
        initial_score: float = 1000.0,
    ) -> None:
        self.policy = policy or ScorePolicy()
        self.score = initial_score
        self._active_pairs: set[frozenset] = set()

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

    def evaluate_step(
        self,
        conflicts: list[ConflictResult],
        events: Iterable[Any],
        dt: float,
        holding_aircraft: int = 0,
        trainee_position: str | None = None,
    ) -> ScoreResult:
        policy = self.policy
        breakdown: dict[str, float] = {}

        pairs = {
            frozenset((c.first_aircraft_id, c.second_aircraft_id))
            for c in conflicts
        }
        new_pairs = pairs - self._active_pairs
        self._active_pairs = pairs

        if new_pairs:
            breakdown["los_onset"] = -policy.loss_of_separation_onset * len(new_pairs)
        if pairs:
            breakdown["los_duration"] = (
                -policy.loss_of_separation_per_second * len(pairs) * dt
            )
        if holding_aircraft:
            breakdown["holding"] = -policy.holding_per_second * holding_aircraft * dt

        for event in events:
            kind = getattr(event, "kind", None)
            data = getattr(event, "data", {}) or {}

            if kind == EventKind.HANDOFF_ACCEPTED:
                to_position = str(data.get("to_position", ""))
                if to_position.startswith("WC-"):
                    breakdown["handoff_wc"] = (
                        breakdown.get("handoff_wc", 0.0)
                        + policy.handoff_to_weapons_controller
                    )
                elif trainee_position and to_position == trainee_position:
                    delay = float(data.get("delay_s") or 0.0)
                    late = max(0.0, delay - policy.handoff_accept_grace_s)
                    if late:
                        breakdown["late_accept"] = (
                            breakdown.get("late_accept", 0.0)
                            - policy.handoff_accept_delay_per_second * late
                        )
            elif kind == EventKind.CDCM and data.get("first") and trainee_position \
                    and data.get("responsible") == trainee_position:
                if data.get("correct"):
                    breakdown["cdcm"] = breakdown.get("cdcm", 0.0) + policy.cdcm_correct
                else:
                    breakdown["cdcm"] = breakdown.get("cdcm", 0.0) - policy.cdcm_wrong
                late = max(0.0, float(data.get("delay_s") or 0.0) - policy.cdcm_grace_s)
                if late:
                    breakdown["cdcm_late"] = breakdown.get("cdcm_late", 0.0) - policy.cdcm_delay_per_second * late
            elif kind == EventKind.CDCM_OVERDUE and trainee_position and data.get("responsible") == trainee_position:
                breakdown["cdcm_overdue"] = breakdown.get("cdcm_overdue", 0.0) - policy.cdcm_overdue
            elif kind == EventKind.COMMAND_REJECTED:
                breakdown["rejected"] = (
                    breakdown.get("rejected", 0.0) - policy.command_rejected
                )

        score_delta = sum(breakdown.values())
        previous = self.score
        self.score += score_delta

        return ScoreResult(
            previous_score=previous,
            score_delta=score_delta,
            current_score=self.score,
            conflict_count=len(conflicts),
            conflict_penalty=-(
                breakdown.get("los_onset", 0.0) + breakdown.get("los_duration", 0.0)
            ),
            breakdown=breakdown,
        )

    def reset(
        self,
        score: float = 1000.0,
    ) -> None:
        self.score = score
        self._active_pairs = set()
