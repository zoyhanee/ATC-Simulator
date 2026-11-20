from operations.moa_board import MOABoard


def test_occupy_and_release() -> None:
    board = MOABoard(["A", "B"])
    board.occupy("A", "VIPER11", 900.0)

    status = board.status("A")
    assert status.occupant == "VIPER11"
    assert status.free_time_for("EAGLE11", now=100.0) == 900.0
    assert status.free_time_for("VIPER11", now=100.0) == 100.0
    assert not board.can_enter("A", "EAGLE11")

    assert board.release("A") == "VIPER11"
    assert board.can_enter("A", "EAGLE11")


def test_delay_moves_release_time() -> None:
    board = MOABoard(["A"])
    board.occupy("A", "VIPER11", 900.0)
    board.delay("A", 2400.0)
    assert board.status("A").expected_release_time == 2400.0


def test_reservation_is_unique_per_sortie() -> None:
    board = MOABoard(["A", "B"])
    board.reserve("A", "FALCON01")
    board.reserve("B", "FALCON01")

    assert board.status("A").reserved_by == []
    assert board.status("B").reserved_by == ["FALCON01"]
    assert board.status("B").reserved_by_other("EAGLE11")
    assert not board.status("B").reserved_by_other("FALCON01")


def test_occupy_clears_own_reservation() -> None:
    board = MOABoard(["A"])
    board.reserve("A", "FALCON01")
    board.occupy("A", "FALCON01", 3000.0)
    assert board.status("A").reserved_by == []


def test_inactive_moa_cannot_be_entered() -> None:
    board = MOABoard(["A"])
    board.set_active("A", False)
    assert not board.can_enter("A", "FALCON01")
