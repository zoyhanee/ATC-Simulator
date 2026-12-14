"""
Lockstep between two processes (phase 0-2 slice F1): the simulator
closes each tick's inputs, a core process takes exactly those inputs,
and the simulator does not go on before the core has finished the tick.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("cyclonedds")

from bus import topics, v1  # noqa: E402
from bus.dds import DdsBus  # noqa: E402
from bus.lockstep import LockstepSimulator, wait_for_readers  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TICKS = 200


def test_core_process_finishes_each_tick_before_the_next() -> None:
    bus = DdsBus()
    sim = LockstepSimulator(bus)
    results = bus.reader(topics.EVENTS)
    core = subprocess.Popen(
        [sys.executable, "-m", "bus.lockstep", "core", "--partition", bus.partition, "--ticks", str(TICKS)],
        cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT)},
    )
    try:
        wait_for_readers(bus, topics.TIME)
        wait_for_readers(bus, topics.COORDINATION)
        start = time.perf_counter()
        for tick in range(1, TICKS + 1):
            for k in range(tick % 3):                               # 0..2 inputs per tick
                bus.publish(topics.COORDINATION, v1.Coordination(
                    stamp=v1.Stamp(tick=tick, time_s=float(tick)), kind=v1.CoordinationKind.CO_MOA_DELAY,
                    origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 10", to_position="", callsign="X",
                    moa_id="MOA 10", base_id="", ssr_code=None, value=tick * 10.0 + k, value2=None, text="", cleared=None,
                ))
            sim.input_complete(tick, float(tick))
            sim.wait_done(tick)
            (report,) = [m for m in results.take() if m.kind == "LOCKSTEP_TICK"]
            assert report.stamp.tick == tick
            assert json.loads(report.data_json)["values"] == [tick * 10.0 + k for k in range(tick % 3)]
        per_tick_ms = (time.perf_counter() - start) / TICKS * 1000.0
        print(f"lockstep round trip: {per_tick_ms:.2f} ms per tick")
        assert per_tick_ms < 50.0
        assert core.wait(timeout=10) == 0
    finally:
        if core.poll() is None:
            core.kill()


def test_core_keeps_inputs_of_a_later_tick() -> None:
    """A simulator running ahead (two ticks closed) must not hand tick 2's input to tick 1."""
    from bus import InProcessBus, topics, v1
    from bus.lockstep import LockstepCore, LockstepSimulator

    bus = InProcessBus()
    core = LockstepCore(bus, [topics.COORDINATION])
    sim = LockstepSimulator(bus)

    def coordination(tick):
        return v1.Coordination(
            stamp=v1.Stamp(tick=tick, time_s=float(tick)), kind=v1.CoordinationKind.CO_MOA_DELAY,
            origin=v1.Origin.ORIGIN_SIM, from_position="WC-MOA 1", to_position="", callsign="",
            moa_id="MOA 1", base_id="", ssr_code=None, value=float(tick), value2=None, text="", cleared=None,
        )

    for tick in (1, 2):
        bus.publish(topics.COORDINATION, coordination(tick))
        sim.input_complete(tick, float(tick))
    tick, _t, inputs = core.next_tick(timeout_s=1.0)
    assert tick == 1 and [m.value for m in inputs[topics.COORDINATION]] == [1.0]
    tick, _t, inputs = core.next_tick(timeout_s=1.0)
    assert tick == 2 and [m.value for m in inputs[topics.COORDINATION]] == [2.0]
