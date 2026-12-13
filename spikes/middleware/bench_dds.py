"""
DDS (Eclipse Cyclone DDS) side of the middleware spike.
Usage: python bench_dds.py <test> <role> [args]

Tests:
  stream    one-way latency, individual plots at a fixed rate
  lockstep  sim -> core tick batch (500 plots), core -> sim TickDone
  late      late-joining display gets the current MOA board (TRANSIENT_LOCAL)
  liveness  reader detects a killed writer (LIVELINESS lease)
  failover  primary/standby writers, EXCLUSIVE ownership by strength

cyclonedds resolves IdlStruct field types at runtime, so this module must
not use `from __future__ import annotations`.
"""

import json
import sys
import time
from dataclasses import dataclass

import cyclonedds.idl.types as t
from cyclonedds.core import (
    InstanceState, Listener, Policy, Qos, ReadCondition, SampleState, ViewState, WaitSet,
)
from cyclonedds.domain import DomainParticipant
from cyclonedds.idl import IdlStruct
from cyclonedds.idl.annotations import key
from cyclonedds.pub import DataWriter
from cyclonedds.sub import DataReader
from cyclonedds.topic import Topic
from cyclonedds.util import duration

from payload import MOA_COUNT, PLOTS_PER_TICK, make_plot, now_ns, summary_us

END = 0xFFFFFFFF


@dataclass
class Plot(IdlStruct, typename="atc.spike.SurveillancePlot"):
    track_seq: t.uint32
    sac: t.uint8
    sic: t.uint8
    mode3a: t.uint16
    mode_c_ft: t.int32
    mode_s: t.uint32
    t_send_ns: t.int64
    time_of_day: t.float64
    rho_nm: t.float64
    theta_deg: t.float64
    lat: t.float64
    lon: t.float64


@dataclass
class TickInput(IdlStruct, typename="atc.spike.TickInput"):
    tick: t.uint32
    t_send_ns: t.int64
    end_of_tick: bool
    plots: t.sequence[Plot]


@dataclass
class PlotBatch(IdlStruct, typename="atc.spike.PlotBatch"):
    """One tick of plots as arrays of primitives (structure of arrays).
    cyclonedds Python encodes primitive sequences in bulk, ~12x cheaper
    than a sequence of structs; the C++ side does not care."""
    tick: t.uint32
    t_send_ns: t.int64
    track_seq: t.sequence[t.uint32]
    sac: t.sequence[t.uint8]
    sic: t.sequence[t.uint8]
    mode3a: t.sequence[t.uint16]
    mode_c_ft: t.sequence[t.int32]
    mode_s: t.sequence[t.uint32]
    time_of_day: t.sequence[t.float64]
    rho_nm: t.sequence[t.float64]
    theta_deg: t.sequence[t.float64]
    lat: t.sequence[t.float64]
    lon: t.sequence[t.float64]


def plot_batch(tick: int, t_send: int, n: int) -> "PlotBatch":
    if n == 0:
        return PlotBatch(tick, t_send, *([] for _ in range(11)))
    cols = list(zip(*(make_plot(i, t_send) for i in range(n))))
    return PlotBatch(tick, t_send, *(list(cols[k]) for k in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11)))


@dataclass
class TickDone(IdlStruct, typename="atc.spike.TickDone"):
    tick: t.uint32


@dataclass
class MoaState(IdlStruct, typename="atc.spike.MoaState"):
    moa_id: t.uint32
    key("moa_id")
    name: str
    state: t.uint8
    occupant: str
    until_s: t.float64


@dataclass
class Heartbeat(IdlStruct, typename="atc.spike.Heartbeat"):
    seq: t.uint32


@dataclass
class TrackUpdate(IdlStruct, typename="atc.spike.TrackUpdate"):
    track_id: t.uint32
    key("track_id")
    source: str
    seq: t.uint32
    t_send_ns: t.int64


RELIABLE_ALL = Qos(Policy.Reliability.Reliable(duration(seconds=1)), Policy.History.KeepAll)


def out(**kw) -> None:
    print(json.dumps(kw), flush=True)


def plot(i: int, t_send: int) -> Plot:
    return Plot(*make_plot(i, t_send))


def wait_matched(writer: DataWriter, timeout_s: float = 15.0) -> None:
    end = time.perf_counter() + timeout_s
    while writer.get_publication_matched_status().current_count < 1:
        if time.perf_counter() > end:
            raise TimeoutError("no subscriber matched")
        time.sleep(0.02)


class Blocking:
    """Blocking take; drops InvalidSample (instance state changes such as
    a writer going away), keeping only samples of the topic type."""

    def __init__(self, dp: DomainParticipant, reader: DataReader, cls: type):
        self.reader = reader
        self.cls = cls
        self.ws = WaitSet(dp)
        self.ws.attach(ReadCondition(reader, SampleState.Any | ViewState.Any | InstanceState.Any))

    def take(self, timeout_s: float, n: int = 1000) -> list:
        end = time.perf_counter() + timeout_s
        while True:
            samples = [s for s in self.reader.take(N=n) if isinstance(s, self.cls)]
            if samples:
                return samples
            remaining = end - time.perf_counter()
            if remaining <= 0:
                return []
            self.ws.wait(duration(seconds=remaining))


# ---------------------------------------------------------------- stream
def stream_pub(rate: int, seconds: float) -> None:
    dp = DomainParticipant(0)
    w = DataWriter(dp, Topic(dp, "spike_stream", Plot, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    wait_matched(w)
    time.sleep(0.5)
    total = int(rate * seconds)
    chunk = max(1, rate // 100)
    start = time.perf_counter()
    sent = 0
    while sent < total:
        target = start + sent / rate
        while time.perf_counter() < target:
            pass
        for _ in range(min(chunk, total - sent)):
            w.write(plot(sent, now_ns()))
            sent += 1
    end_plot = plot(0, now_ns())
    end_plot.track_seq = END
    w.write(end_plot)
    time.sleep(1.0)
    out(role="pub", sent=sent)


def stream_sub() -> None:
    dp = DomainParticipant(0)
    r = DataReader(dp, Topic(dp, "spike_stream", Plot, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    b = Blocking(dp, r, Plot)
    lat = []
    while True:
        samples = b.take(15.0)
        if not samples:
            break
        t_now = now_ns()
        stop = False
        for s in samples:
            if s.track_seq == END:
                stop = True
                break
            lat.append(t_now - s.t_send_ns)
        if stop:
            break
    out(role="sub", received=len(lat), latency=summary_us(lat))


# -------------------------------------------------------------- lockstep
def lockstep_sim(ticks: int, mode: str) -> None:
    dp = DomainParticipant(0)
    soa = mode == "soa"
    if soa:
        w = DataWriter(dp, Topic(dp, "spike_tick_soa", PlotBatch, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    else:
        w = DataWriter(dp, Topic(dp, "spike_tick_in", TickInput, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    r = DataReader(dp, Topic(dp, "spike_tick_done", TickDone, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    b = Blocking(dp, r, TickDone)
    wait_matched(w)
    while True:                                   # handshake: tick 0
        w.write(plot_batch(0, now_ns(), 0) if soa else TickInput(0, now_ns(), True, []))
        if b.take(0.1):
            break
    rtt = []
    start = time.perf_counter()
    for tick in range(1, ticks + 1):
        t0 = now_ns()
        if soa:
            w.write(plot_batch(tick, t0, PLOTS_PER_TICK))
        elif mode == "batch":
            w.write(TickInput(tick, t0, True, [plot(i, t0) for i in range(PLOTS_PER_TICK)]))
        else:
            for i in range(PLOTS_PER_TICK):
                w.write(TickInput(tick, t0, False, [plot(i, t0)]))
            w.write(TickInput(tick, t0, True, []))
        while True:
            got = b.take(5.0)
            if got and got[-1].tick == tick:
                break
            if not got:
                raise TimeoutError(f"tick {tick}")
        rtt.append(now_ns() - t0)
    wall = time.perf_counter() - start
    w.write(plot_batch(END, now_ns(), 0) if soa else TickInput(END, now_ns(), True, []))
    time.sleep(0.3)
    out(role="sim", mode=mode, ticks=ticks, ticks_per_s=round(ticks / wall, 1), rtt=summary_us(rtt))


def lockstep_core(mode: str = "batch") -> None:
    dp = DomainParticipant(0)
    soa = mode == "soa"
    topic = Topic(dp, "spike_tick_soa", PlotBatch, qos=RELIABLE_ALL) if soa else \
        Topic(dp, "spike_tick_in", TickInput, qos=RELIABLE_ALL)
    r = DataReader(dp, topic, qos=RELIABLE_ALL)
    w = DataWriter(dp, Topic(dp, "spike_tick_done", TickDone, qos=RELIABLE_ALL), qos=RELIABLE_ALL)
    b = Blocking(dp, r, PlotBatch if soa else TickInput)
    plots = 0
    answered = set()
    while True:
        samples = b.take(30.0)
        if not samples:
            break
        stop = False
        for s in samples:
            if s.tick == END:
                stop = True
                break
            plots += len(s.track_seq) if soa else len(s.plots)
            if (soa or s.end_of_tick) and s.tick not in answered:
                answered.add(s.tick)
                w.write(TickDone(s.tick))
        if stop:
            break
    out(role="core", plots=plots)


# ------------------------------------------------------------------ late
BOARD_QOS = Qos(
    Policy.Reliability.Reliable(duration(seconds=1)),
    Policy.Durability.TransientLocal,
    Policy.History.KeepLast(1),
)


def late_core(seconds: float) -> None:
    dp = DomainParticipant(0)
    w = DataWriter(dp, Topic(dp, "spike_moa_board", MoaState, qos=BOARD_QOS), qos=BOARD_QOS)
    for i in range(MOA_COUNT):                    # written once, before the display joins
        w.write(MoaState(i, f"MOA {i}", i % 3, f"FALCON {i}", 36000.0 + i))
    time.sleep(seconds)
    out(role="core")


def late_display() -> None:
    t0 = now_ns()
    dp = DomainParticipant(0)
    r = DataReader(dp, Topic(dp, "spike_moa_board", MoaState, qos=BOARD_QOS), qos=BOARD_QOS)
    b = Blocking(dp, r, MoaState)
    have = {}
    deadline = time.perf_counter() + 5.0
    while len(have) < MOA_COUNT and time.perf_counter() < deadline:
        for s in b.take(0.2):
            have[s.moa_id] = s
    out(role="display", moas=len(have), of=MOA_COUNT,
        ms=round((now_ns() - t0) / 1e6, 1) if len(have) == MOA_COUNT else None)


# -------------------------------------------------------------- liveness
def live_qos(lease_s: float) -> Qos:
    return Qos(
        Policy.Reliability.Reliable(duration(seconds=1)),
        Policy.History.KeepLast(1),
        Policy.Liveliness.Automatic(duration(seconds=lease_s)),
    )


def liveness_pub(lease_s: float) -> None:
    dp = DomainParticipant(0)
    q = live_qos(lease_s)
    w = DataWriter(dp, Topic(dp, "spike_hb", Heartbeat, qos=q), qos=q)
    seq = 0
    while True:                                    # killed by the runner
        w.write(Heartbeat(seq))
        seq += 1
        time.sleep(0.25)


def liveness_sub(lease_s: float) -> None:
    state = {"alive": 0}

    def changed(_reader, status):
        if status.alive_count > state["alive"]:
            out(role="sub", event="alive", t=now_ns())
        elif status.alive_count < state["alive"]:
            out(role="sub", event="lost", t=now_ns())
        state["alive"] = status.alive_count

    dp = DomainParticipant(0)
    q = live_qos(lease_s)
    reader = DataReader(  # keep a reference: a collected reader stops listening
        dp, Topic(dp, "spike_hb", Heartbeat, qos=q), qos=q, listener=Listener(on_liveliness_changed=changed),
    )
    end = time.perf_counter() + 20
    while time.perf_counter() < end:
        time.sleep(0.05)
    del reader


# -------------------------------------------------------------- failover
def owned_qos(lease_s: float, strength: int | None = None) -> Qos:
    policies = [
        Policy.Reliability.Reliable(duration(seconds=1)),
        Policy.History.KeepLast(1),
        Policy.Ownership.Exclusive,
        Policy.Liveliness.Automatic(duration(seconds=lease_s)),
    ]
    if strength is not None:
        policies.append(Policy.OwnershipStrength(strength))
    return Qos(*policies)


def failover_writer(name: str, strength: int, lease_s: float) -> None:
    dp = DomainParticipant(0)
    topic = Topic(dp, "spike_owned_track", TrackUpdate, qos=owned_qos(lease_s))
    w = DataWriter(dp, topic, qos=owned_qos(lease_s, strength))
    seq = 0
    while True:                                    # killed by the runner
        w.write(TrackUpdate(1, name, seq, now_ns()))
        seq += 1
        time.sleep(0.05)                           # 20 Hz


def failover_reader(lease_s: float, seconds: float) -> None:
    dp = DomainParticipant(0)
    q = owned_qos(lease_s)
    r = DataReader(dp, Topic(dp, "spike_owned_track", TrackUpdate, qos=q), qos=q)
    b = Blocking(dp, r, TrackUpdate)
    last_source, last_t = None, None
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        for s in b.take(0.1):
            t_now = now_ns()
            if s.source != last_source:
                out(role="reader", event="source", source=s.source, t=t_now,
                    gap_ms=round((t_now - last_t) / 1e6, 1) if last_t else None)
                last_source = s.source
            last_t = t_now


if __name__ == "__main__":
    test, role, *args = sys.argv[1:]
    {
        ("stream", "pub"): lambda: stream_pub(int(args[0]), float(args[1])),
        ("stream", "sub"): stream_sub,
        ("lockstep", "sim"): lambda: lockstep_sim(int(args[0]), args[1]),
        ("lockstep", "core"): lambda: lockstep_core(*args),
        ("late", "core"): lambda: late_core(float(args[0])),
        ("late", "display"): late_display,
        ("liveness", "pub"): lambda: liveness_pub(float(args[0])),
        ("liveness", "sub"): lambda: liveness_sub(float(args[0])),
        ("failover", "writer"): lambda: failover_writer(args[0], int(args[1]), float(args[2])),
        ("failover", "reader"): lambda: failover_reader(float(args[0]), float(args[1])),
    }[(test, role)]()
