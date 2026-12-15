"""Names of the controller positions (and the instructor) the operations model refers to."""

ACC_POSITION = "ACC"
# the instructor of a training session (sets a base's runway / wind in the simulator)
INSTRUCTOR = "INSTRUCTOR"


def departure_position(base_id: str) -> str:
    """Base departure control of `base_id` (simulated counterpart)."""
    return f"DEP-{base_id}"
