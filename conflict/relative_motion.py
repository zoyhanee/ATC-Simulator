from __future__ import annotations

from enum import Enum


class RelativeMotion(str, Enum):
    """
    Relative flight direction between two aircraft.
    """

    SAME_DIRECTION = "SAME_DIRECTION"
    DIFFERENT_DIRECTION = "DIFFERENT_DIRECTION"


DEFAULT_SAME_DIRECTION_THRESHOLD = 15.0


def heading_difference(
    first_heading: float,
    second_heading: float,
) -> float:
    """
    Return the smallest angular difference between two headings.

    The result is in the range [0, 180].
    """

    difference = abs(first_heading - second_heading)

    return min(
        difference,
        360.0 - difference,
    )


def classify_relative_motion(
    first_heading: float,
    second_heading: float,
    *,
    threshold: float = DEFAULT_SAME_DIRECTION_THRESHOLD,
) -> RelativeMotion:
    """
    Classify the relative motion of two aircraft.
    """

    difference = heading_difference(
        first_heading=first_heading,
        second_heading=second_heading,
    )

    if difference <= threshold:
        return RelativeMotion.SAME_DIRECTION

    return RelativeMotion.DIFFERENT_DIRECTION