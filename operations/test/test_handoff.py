from uuid import uuid4

import pytest

from operations.handoff import HandoffManager


def test_offer_accept_transfers_ownership_and_notifies() -> None:
    changes = []
    manager = HandoffManager(on_change=lambda aid, owner: changes.append(owner))
    aircraft_id = uuid4()

    manager.assign(aircraft_id, "DEP-SEOSAN")
    manager.offer(aircraft_id, "DEP-SEOSAN", "WAO1", time=10.0)

    assert manager.offered_to(aircraft_id) == "WAO1"
    assert manager.pending_for("WAO1") == [aircraft_id]

    previous = manager.accept(aircraft_id, "WAO1")

    assert previous == "DEP-SEOSAN"
    assert manager.owner(aircraft_id) == "WAO1"
    assert manager.offered_to(aircraft_id) is None
    assert changes == ["DEP-SEOSAN", "WAO1"]


def test_only_owner_can_offer() -> None:
    manager = HandoffManager()
    aircraft_id = uuid4()
    manager.assign(aircraft_id, "DEP-SEOSAN")

    with pytest.raises(PermissionError):
        manager.offer(aircraft_id, "WAO1", "WC-MOA 1", time=0.0)


def test_only_offered_position_can_accept() -> None:
    manager = HandoffManager()
    aircraft_id = uuid4()
    manager.assign(aircraft_id, "WAO1")
    manager.offer(aircraft_id, "WAO1", "WC-MOA 1", time=0.0)

    with pytest.raises(PermissionError):
        manager.accept(aircraft_id, "WC-MOA 88")
