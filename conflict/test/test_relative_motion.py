from conflict.relative_motion import (
    RelativeMotion,
    classify_relative_motion,
    heading_difference,
)


def test_heading_difference_returns_smallest_angle() -> None:
    assert heading_difference(90.0, 100.0) == 10.0
    assert heading_difference(100.0, 90.0) == 10.0
    assert heading_difference(0.0, 180.0) == 180.0


def test_heading_difference_handles_wraparound() -> None:
    assert heading_difference(359.0, 1.0) == 2.0
    assert heading_difference(1.0, 359.0) == 2.0


def test_same_direction_when_heading_difference_is_within_threshold() -> None:
    result = classify_relative_motion(
        90.0,
        100.0,
    )

    assert result is RelativeMotion.SAME_DIRECTION


def test_different_direction_when_heading_difference_exceeds_threshold() -> None:
    result = classify_relative_motion(
        90.0,
        120.0,
    )

    assert result is RelativeMotion.DIFFERENT_DIRECTION


def test_heading_difference_equal_to_threshold_is_same_direction() -> None:
    result = classify_relative_motion(
        90.0,
        105.0,
        threshold=15.0,
    )

    assert result is RelativeMotion.SAME_DIRECTION


def test_heading_wraparound_is_classified_correctly() -> None:
    result = classify_relative_motion(
        359.0,
        10.0,
        threshold=15.0,
    )

    assert result is RelativeMotion.SAME_DIRECTION