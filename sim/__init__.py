"""
Simulator side (docs/architecture/21_phase0_engine_split.md): the parts
that own the ground truth - radar plot generation, and in later slices
traffic, pseudo-pilots, counterpart positions and the truth-based
evaluation. They talk to the operational core only through bus messages.
"""
