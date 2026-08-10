from uuid import uuid4

from conflict.conflict_result import ConflictResult
from conflict.separation_checker import SeparationResult
from conflict.relative_motion import RelativeMotion
from scoring.scoring_engine import ScoringEngine
from scoring.score_policy import ScorePolicy


def create_conflict() -> ConflictResult:
    separation = SeparationResult(
        is_separated=False,
        horizontal_distance_nm=2.0,
        vertical_distance_ft=500.0,
        required_horizontal_nm=5.0,
        required_vertical_ft=1000.0,
        relative_motion=RelativeMotion.DIFFERENT_DIRECTION,
    )

    return ConflictResult(
        first_aircraft_id=uuid4(),
        second_aircraft_id=uuid4(),
        separation=separation,
    )


def test_scoring_engine_starts_with_initial_score() -> None:
    engine = ScoringEngine()

    assert engine.score == 1000.0


def test_scoring_engine_does_not_penalize_when_no_conflict() -> None:
    engine = ScoringEngine()

    result = engine.evaluate([])

    assert result.previous_score == 1000.0
    assert result.score_delta == 0.0
    assert result.current_score == 1000.0
    assert result.conflict_count == 0
    assert result.conflict_penalty == 0.0


def test_scoring_engine_penalizes_one_conflict() -> None:
    engine = ScoringEngine()

    conflict = create_conflict()

    result = engine.evaluate([conflict])

    assert result.previous_score == 1000.0
    assert result.score_delta == -10.0
    assert result.current_score == 990.0
    assert result.conflict_count == 1
    assert result.conflict_penalty == 10.0


def test_scoring_engine_penalizes_multiple_conflicts() -> None:
    engine = ScoringEngine()

    conflicts = [
        create_conflict(),
        create_conflict(),
        create_conflict(),
    ]

    result = engine.evaluate(conflicts)

    assert result.previous_score == 1000.0
    assert result.score_delta == -30.0
    assert result.current_score == 970.0
    assert result.conflict_count == 3
    assert result.conflict_penalty == 30.0


def test_scoring_engine_accumulates_score_across_ticks() -> None:
    engine = ScoringEngine()

    first = engine.evaluate(
        [create_conflict()],
    )

    second = engine.evaluate(
        [create_conflict()],
    )

    assert first.current_score == 990.0
    assert second.previous_score == 990.0
    assert second.current_score == 980.0


def test_scoring_engine_can_reset_score() -> None:
    engine = ScoringEngine()

    engine.evaluate([create_conflict()])

    engine.reset()

    assert engine.score == 1000.0