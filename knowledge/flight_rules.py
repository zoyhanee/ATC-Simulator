from __future__ import annotations

from enum import Enum


class FlightRules(str, Enum):
    """
    Flight rules under which an aircraft operates.
    """

    IFR = "IFR"
    VFR = "VFR"