"""
Shared payloads for the middleware spike (docs/architecture/20_system_reform.md, 0-1).

A plot mirrors the core of an ASTERIX CAT048 target report (site SAC/SIC,
time of day, range/bearing, Mode 3/A, Mode C, Mode S address) plus the
spike's send timestamp. ZeroMQ frames use a fixed little-endian struct
(64 bytes a plot), a stand-in for a binary schema such as FlatBuffers.
"""

from __future__ import annotations

import struct
import time

PLOT_FMT = struct.Struct("<IBBHiIqddddd")   # 64 bytes
BATCH_HEAD = struct.Struct("<Iq")            # tick, t_send_ns
MOA_FMT = struct.Struct("<I16sB16sd")        # moa id, name, state, occupant, until

PLOTS_PER_TICK = 500
MOA_COUNT = 40


def now_ns() -> int:
    return time.monotonic_ns()


def make_plot(i: int, t_send: int) -> tuple:
    return (
        i,                     # track_seq
        25, 10 + i % 9,        # SAC, SIC (site)
        0o4000 + i % 512,      # Mode 3/A
        20000 + i * 10,        # Mode C ft
        0x710000 + i,          # Mode S address
        t_send,
        36000.0 + i * 0.01,    # time of day s
        50.0 + i % 200,        # rho NM
        (i * 7.3) % 360.0,     # theta deg
        35.0 + (i % 100) * 0.03,
        127.0 + (i % 100) * 0.03,
    )


def pack_batch(tick: int, n: int) -> bytes:
    t = now_ns()
    return BATCH_HEAD.pack(tick, t) + b"".join(PLOT_FMT.pack(*make_plot(i, t)) for i in range(n))


def unpack_batch(buf: bytes) -> tuple[int, int, list[tuple]]:
    tick, t = BATCH_HEAD.unpack_from(buf, 0)
    plots = list(PLOT_FMT.iter_unpack(buf[BATCH_HEAD.size:]))
    return tick, t, plots


def percentile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    k = min(len(s) - 1, max(0, round(q / 100.0 * (len(s) - 1))))
    return s[k]


def summary_us(values_ns: list[int]) -> dict:
    us = [v / 1000.0 for v in values_ns]
    return {
        "n": len(us),
        "p50_us": round(percentile(us, 50), 1),
        "p99_us": round(percentile(us, 99), 1),
        "max_us": round(max(us), 1) if us else None,
    }
