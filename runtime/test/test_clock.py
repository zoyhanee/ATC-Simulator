from runtime.clock import SimulationClock


def test_clock_initial_state():
    clock = SimulationClock()

    assert clock.tick == 0
    assert clock.time == 0.0


def test_clock_advance():
    clock = SimulationClock(tick_rate=2)

    clock.advance()

    assert clock.tick == 1
    assert clock.time == 0.5


def test_clock_reset():
    clock = SimulationClock()

    clock.advance()
    clock.advance()

    clock.reset()

    assert clock.tick == 0
    assert clock.time == 0.0