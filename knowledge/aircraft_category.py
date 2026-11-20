from __future__ import annotations

from enum import Enum


class AircraftCategory(str, Enum):
    """
    Traffic category.

    MILITARY : operational air traffic (OAT) controlled by MCRC.
    CIVIL    : general air traffic (GAT) controlled by ACC/APP.
    """

    MILITARY = "MILITARY"
    CIVIL = "CIVIL"
