"""
DdsBus (phase 0-2 slice F1): the InProcessBus API on Cyclone DDS.
"""

import pytest

pytest.importorskip("cyclonedds")

from bus import Disposed, InProcessBus, topics, v1  # noqa: E402
from bus.dds import DdsBus  # noqa: E402
from controller.rule_based_wao import RuleBasedWAO  # noqa: E402
from runtime.simulation_engine import SimulationEngine  # noqa: E402
from runtime.world import World  # noqa: E402
from scenario.wao_scenario import WAOScenario  # noqa: E402


def offer(i: int) -> v1.Coordination:
    return v1.Coordination(
        stamp=v1.Stamp(tick=i, time_s=float(i)), kind=v1.CoordinationKind.CO_HANDOFF_OFFER,
        origin=v1.Origin.ORIGIN_SIM, from_position="DEP-DAEGU", to_position="WAO6", callsign=f"C{i}",
        moa_id="", base_id="", ssr_code=None, value=float(i), value2=None, text="", cleared=None, order=None,
    )


def alert(pair: str, ttl: float) -> v1.StcaAlert:
    first, second = pair.split("|")
    return v1.StcaAlert(pair_id=pair, first=first, second=second, first_track=0, second_track=0,
                        time_to_los_s=ttl, cpa_distance_nm=1.0, vertical_at_cpa_ft=0.0,
                        current_distance_nm=9.0, first_alert_s=0.0, held=False)


def test_stream_in_publish_order_and_delivered_at_once() -> None:
    bus = DdsBus()
    reader = bus.reader(topics.COORDINATION)
    bus.publish(topics.COORDINATION, offer(1))
    assert [m.callsign for m in reader.take()] == ["C1"]          # same process: there on return
    for i in range(2, 50):
        bus.publish(topics.COORDINATION, offer(i))
    assert [m.callsign for m in reader.take()] == [f"C{i}" for i in range(2, 50)]
    assert bus.published[topics.COORDINATION] == 49
    with pytest.raises(TypeError):
        bus.publish(topics.COORDINATION, alert("A|B", 1.0))


def test_keyed_instances_keep_the_latest_and_end_with_disposed() -> None:
    bus = DdsBus()
    reader = bus.reader(topics.STCA)
    bus.publish(topics.STCA, alert("A|B", 60.0))
    bus.publish(topics.STCA, alert("A|B", 59.0))                   # KEEP_LAST 1: replaces 60
    bus.publish(topics.STCA, alert("C|D", 50.0))
    got = {m.pair_id: m.time_to_los_s for m in reader.take()}
    assert got == {"A|B": 59.0, "C|D": 50.0}
    bus.dispose(topics.STCA, alert("A|B", 59.0))                   # last sample already taken
    (ended,) = reader.take()
    assert isinstance(ended, Disposed) and ended.message.pair_id == "A|B"
    bus.publish(topics.STCA, alert("C|D", 40.0))
    bus.dispose(topics.STCA, alert("C|D", 40.0))                   # not taken yet: sample, then Disposed
    taken = reader.take()
    assert [type(m).__name__ for m in taken] == ["StcaAlert", "Disposed"]
    late = bus.reader(topics.STCA)                                 # TRANSIENT_LOCAL: alive instances only
    assert late.take() == []


def test_a_writer_that_goes_ends_nothing_on_a_topic_with_no_key() -> None:
    # 0-4d3: a console that closes deletes its SimControl writer; the simulator reads on
    import time

    simulator = DdsBus()
    reader = simulator.reader(topics.COORDINATION)
    console = DdsBus(partition=simulator.partition)
    console.publish(topics.COORDINATION, offer(1))
    deadline = time.monotonic() + 5.0
    got: list = []
    while not got and time.monotonic() < deadline:
        got = reader.take()
    assert [m.callsign for m in got] == ["C1"]
    console.close()
    del console
    time.sleep(0.5)
    assert all(not isinstance(m, Disposed) for m in reader.take())


def test_buses_are_isolated_unless_they_share_a_partition() -> None:
    a, b = DdsBus(), DdsBus()
    reader_b = b.reader(topics.COORDINATION)
    a.publish(topics.COORDINATION, offer(1))
    assert reader_b.take() == []
    shared = DdsBus(partition=a.partition)
    reader_shared = shared.reader(topics.COORDINATION)
    assert a.has_readers(topics.COORDINATION)
    a.publish(topics.COORDINATION, offer(2))
    assert [m.callsign for m in reader_shared.take()] == ["C2"]


def test_engine_runs_the_same_on_dds() -> None:
    def run(bus):
        engine = SimulationEngine(world=World(), scenario=WAOScenario(seed=7), bus=bus)
        engine.set_controllers([RuleBasedWAO(engine.operations.airspace, "WAO1")])
        events = []
        for _ in range(900):
            events.extend((e.id, e.kind, e.source) for e in engine.tick().events if getattr(e, "id", ""))
        return events, engine

    expected, _ = run(InProcessBus())
    got, engine = run(DdsBus())
    assert got == expected and len(got) > 50
    assert {"DECISION_MADE", "COMMAND_EXECUTED", "HANDOFF_ACCEPTED"} <= {kind for _i, kind, _s in got}
    assert engine.bus.published[topics.COORDINATION] > 0            # simulated positions crossed DDS
    assert engine.bus.published[topics.CONTROL_INPUT] > 0           # commands too


def test_a_writer_tells_when_another_participant_reads_it() -> None:
    partition = f"t-{id(object())}"
    one, other = DdsBus(partition), DdsBus(partition)
    one.open_writers([topics.TIME])
    one.reader(topics.TIME)                      # a reader of its own participant does not count
    with pytest.raises(TimeoutError, match="atc_v1_time"):
        one.wait_for_readers([topics.TIME], timeout_s=0.3)
    other.reader(topics.TIME)
    one.wait_for_readers([topics.TIME], timeout_s=10.0)
    assert one.remote_readers(topics.TIME) == 1
    one.close()
    other.close()
