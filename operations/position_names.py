"""Names of the controller positions the operations model refers to."""

ACC_POSITION = "ACC"


def departure_position(base_id: str) -> str:
    """Base departure control of `base_id` (simulated counterpart)."""
    return f"DEP-{base_id}"
