from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ScorePolicy:
    """
    Scoring rules (also used as the reward definition for agents).

    conflict_penalty is the legacy per-tick penalty per conflicting
    pair used by `ScoringEngine.evaluate`.
    """

    conflict_penalty: float = 10.0

    # Event based scoring (ScoringEngine.evaluate_step)
    loss_of_separation_onset: float = 100.0
    loss_of_separation_per_second: float = 1.0
    handoff_to_weapons_controller: float = 50.0
    handoff_accept_grace_s: float = 60.0
    handoff_accept_delay_per_second: float = 0.1
    holding_per_second: float = 0.05
    command_rejected: float = 5.0
    moa_double_occupancy: float = 200.0
    # CDCM of the trainee's sorties (operations.cdcm)
    cdcm_correct: float = 10.0
    cdcm_wrong: float = 30.0
    cdcm_grace_s: float = 90.0
    cdcm_delay_per_second: float = 0.1
    cdcm_overdue: float = 20.0
