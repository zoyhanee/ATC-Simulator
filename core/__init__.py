"""
Operational core (docs/architecture/21_phase0_engine_split.md): the parts
that work from bus messages only - never the ground truth - and are
ported to C++ in phase 1. Slice A: the radar tracker.

Rule (core/test/test_boundary.py): modules here import nothing from the
simulator side or the legacy engine packages.
"""
