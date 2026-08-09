from navigation.heading_math import heading_error


def test_heading_error_when_target_is_ahead() -> None:
    assert heading_error(90.0, 180.0) == 90.0


def test_heading_error_when_target_is_behind() -> None:
    assert heading_error(180.0, 90.0) == -90.0


def test_heading_error_wraps_clockwise() -> None:
    assert heading_error(359.0, 1.0) == 2.0


def test_heading_error_wraps_counterclockwise() -> None:
    assert heading_error(1.0, 359.0) == -2.0


def test_heading_error_at_same_heading() -> None:
    assert heading_error(270.0, 270.0) == 0.0