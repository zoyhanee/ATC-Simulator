from __future__ import annotations

from enum import Enum


class NavMode(str, Enum):
    """
    Lateral guidance mode of an aircraft.

    LNAV    : follow the active navigation (route / direct-to).
    HEADING : fly the assigned heading (radar vector).
    HOLD    : fly a holding pattern.
    """

    LNAV = "LNAV"
    HEADING = "HEADING"
    HOLD = "HOLD"
