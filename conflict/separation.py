"""
Separation minima - defined in the operational core (core/separation.py,
phase 0-2 slice D); re-exported here for the simulator's
loss-of-separation evaluation and existing imports.
"""

from core.separation import (  # noqa: F401
    DEFAULT_RULES,
    HIGH_LEVEL_SEPARATION,
    HORIZONTAL_SEPARATION_NM,
    STANDARD_SEPARATION,
    SeparationRules,
    SeparationStandard,
    get_separation_standard,
)
