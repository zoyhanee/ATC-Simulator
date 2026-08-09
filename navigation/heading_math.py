from __future__ import annotations


def heading_error(
    current: float,
    target: float,
) -> float:
    """
    Return the shortest signed angular difference.

    The result is in the range [-180, 180).
    """

    return (target - current + 180.0) % 360.0 - 180.0