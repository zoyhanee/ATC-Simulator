"""
ZeroMQ side of the middleware spike. Usage: python bench_zmq.py <test> <role> [args]

Tests (same as bench_dds.py):
  stream    one-way latency, individual plots at a fixed rate
  lockstep  sim -> core tick batch (500 plots), core -> sim TickDone
  late      late-joining display gets the current MOA board
  liveness  subscriber detects a killed publisher
ZeroMQ has no ownership/failover, durability or liveliness built in:
'late' needs a snapshot service and 'liveness' needs app heartbeats.
"""

from __future__ import annotations

import json
import sys
import time

import zmq

from payload import (
    MOA_COUNT, MOA_FMT, PLOT_FMT, PLOTS_PER_TICK, make_plot, now_ns, pack_batch, summary_us, unpack_batch,
)

BASE = 47100
ctx = zmq.Context()


def out(**kw) -> None:
    print(json.dumps(kw), flush=True)


# ---------------------------------------------------------------- stream
def stream_pub(rate: int, seconds: float) -> None:
    pub = ctx.socket(zmq.PUB)
    pub.setsockopt(zmq.SNDHWM, 100000)
    pub.bind(f"tcp://127.0.0.1:{BASE}")
    time.sleep(1.0)                      # slow joiner
    total = int(rate * seconds)
    chunk = max(1, rate // 100)          # send every 10 ms
    start = time.perf_counter()
    sent = 0
    while sent < total:
        target = start + sent / rate
        while time.perf_counter() < target:
            pass
        for _ in range(min(chunk, total - sent)):
            pub.send(PLOT_FMT.pack(*make_plot(sent, now_ns())))
            sent += 1
    pub.send(b"END")
    time.sleep(0.5)
    out(role="pub", sent=sent)


def stream_sub() -> None:
    sub = ctx.socket(zmq.SUB)
    sub.setsockopt(zmq.RCVHWM, 100000)
    sub.setsockopt(zmq.SUBSCRIBE, b"")
    sub.connect(f"tcp://127.0.0.1:{BASE}")
    lat = []
    while True:
        if not sub.poll(15000):
            break
        msg = sub.recv()
        t = now_ns()
        if msg == b"END":
            break
        plot = PLOT_FMT.unpack(msg)
        lat.append(t - plot[6])
    out(role="sub", received=len(lat), latency=summary_us(lat))


# -------------------------------------------------------------- lockstep
def lockstep_sim(ticks: int, mode: str) -> None:
    pub = ctx.socket(zmq.PUB)
    pub.setsockopt(zmq.SNDHWM, 100000)
    pub.bind(f"tcp://127.0.0.1:{BASE + 1}")
    done = ctx.socket(zmq.PULL)
    done.bind(f"tcp://127.0.0.1:{BASE + 2}")
    # handshake: repeat tick 0 until the core answers (slow joiner)
    while True:
        pub.send(b"HELLO")
        if done.poll(100):
            done.recv()
            break
    rtt = []
    start = time.perf_counter()
    for tick in range(1, ticks + 1):
        t0 = now_ns()
        if mode == "batch":
            pub.send(pack_batch(tick, PLOTS_PER_TICK))
        else:
            for i in range(PLOTS_PER_TICK):
                pub.send(PLOT_FMT.pack(*make_plot(i, t0)))
            pub.send(b"TICKEND" + tick.to_bytes(4, "little"))
        reply = int.from_bytes(done.recv(), "little")
        assert reply == tick, (reply, tick)
        rtt.append(now_ns() - t0)
    wall = time.perf_counter() - start
    pub.send(b"STOP")
    out(role="sim", mode=mode, ticks=ticks, ticks_per_s=round(ticks / wall, 1), rtt=summary_us(rtt))


def lockstep_core() -> None:
    sub = ctx.socket(zmq.SUB)
    sub.setsockopt(zmq.RCVHWM, 100000)
    sub.setsockopt(zmq.SUBSCRIBE, b"")
    sub.connect(f"tcp://127.0.0.1:{BASE + 1}")
    done = ctx.socket(zmq.PUSH)
    done.connect(f"tcp://127.0.0.1:{BASE + 2}")
    answered_hello = False
    plots = 0
    while True:
        msg = sub.recv()
        if msg == b"HELLO":
            if not answered_hello:
                done.send((0).to_bytes(4, "little"))
                answered_hello = True
            continue
        if msg == b"STOP":
            break
        if msg.startswith(b"TICKEND"):
            done.send(msg[7:11])
            continue
        if len(msg) == PLOT_FMT.size:
            PLOT_FMT.unpack(msg)
            plots += 1
            continue
        tick, _t, batch = unpack_batch(msg)
        plots += len(batch)
        done.send(tick.to_bytes(4, "little"))
    out(role="core", plots=plots)


# ------------------------------------------------------------------ late
# Clone-pattern subset: PUB for updates + ROUTER for snapshots. Without the
# snapshot service a late SUB sees nothing until the next change.
def moa_record(i: int) -> bytes:
    return MOA_FMT.pack(i, f"MOA {i}".encode(), i % 3, f"FALCON {i}".encode(), 36000.0 + i)


def late_core(seconds: float, snapshot: bool) -> None:
    pub = ctx.socket(zmq.PUB)
    pub.bind(f"tcp://127.0.0.1:{BASE + 3}")
    router = ctx.socket(zmq.ROUTER)
    router.bind(f"tcp://127.0.0.1:{BASE + 4}")
    state = {i: moa_record(i) for i in range(MOA_COUNT)}
    for rec in state.values():           # published once, before the display joins
        pub.send(rec)
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if snapshot and router.poll(50):
            ident, _empty, _req = router.recv_multipart()
            for rec in state.values():
                router.send_multipart([ident, b"", rec])
            router.send_multipart([ident, b"", b"KTHXBAI"])
        else:
            time.sleep(0.05)
    out(role="core")


def late_display(snapshot: bool) -> None:
    t0 = now_ns()
    sub = ctx.socket(zmq.SUB)
    sub.setsockopt(zmq.SUBSCRIBE, b"")
    sub.connect(f"tcp://127.0.0.1:{BASE + 3}")
    have = {}
    if snapshot:
        req = ctx.socket(zmq.DEALER)
        req.connect(f"tcp://127.0.0.1:{BASE + 4}")
        req.send_multipart([b"", b"ICANHAZ?"])
        while True:
            _empty, rec = req.recv_multipart()
            if rec == b"KTHXBAI":
                break
            have[MOA_FMT.unpack(rec)[0]] = rec
    deadline = time.perf_counter() + 2.0
    while len(have) < MOA_COUNT and time.perf_counter() < deadline:
        if sub.poll(100):
            rec = sub.recv()
            have[MOA_FMT.unpack(rec)[0]] = rec
    out(role="display", snapshot=snapshot, moas=len(have), of=MOA_COUNT,
        ms=round((now_ns() - t0) / 1e6, 1) if len(have) == MOA_COUNT else None)


# -------------------------------------------------------------- liveness
def liveness_pub() -> None:
    pub = ctx.socket(zmq.PUB)
    pub.bind(f"tcp://127.0.0.1:{BASE + 5}")
    while True:                           # killed by the runner
        pub.send(b"HB")
        time.sleep(0.25)


def liveness_sub(timeout_s: float) -> None:
    sub = ctx.socket(zmq.SUB)
    sub.setsockopt(zmq.SUBSCRIBE, b"")
    sub.connect(f"tcp://127.0.0.1:{BASE + 5}")
    sub.recv()
    out(role="sub", event="alive", t=now_ns())
    last = now_ns()
    while True:
        if sub.poll(50):
            sub.recv()
            last = now_ns()
        elif now_ns() - last > timeout_s * 1e9:
            out(role="sub", event="lost", t=now_ns())
            return


if __name__ == "__main__":
    test, role, *args = sys.argv[1:]
    {
        ("stream", "pub"): lambda: stream_pub(int(args[0]), float(args[1])),
        ("stream", "sub"): stream_sub,
        ("lockstep", "sim"): lambda: lockstep_sim(int(args[0]), args[1]),
        ("lockstep", "core"): lockstep_core,
        ("late", "core"): lambda: late_core(float(args[0]), args[1] == "snapshot"),
        ("late", "display"): lambda: late_display(args[0] == "snapshot"),
        ("liveness", "pub"): liveness_pub,
        ("liveness", "sub"): lambda: liveness_sub(float(args[0])),
    }[(test, role)]()
