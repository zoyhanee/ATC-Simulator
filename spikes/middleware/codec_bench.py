"""
In-process encode/decode cost of one 500-plot tick, without any transport:
struct (ZeroMQ side) vs cyclonedds Python CDR (DDS side). Separates the
Python binding cost from the middleware cost.
"""

import json
import time

from bench_dds import Plot, PlotBatch, TickInput, plot_batch
from payload import PLOTS_PER_TICK, make_plot, now_ns, pack_batch, summary_us, unpack_batch

ROUNDS = 200


def timed(fn) -> list[int]:
    out = []
    for _ in range(ROUNDS):
        t0 = time.perf_counter_ns()
        fn()
        out.append(time.perf_counter_ns() - t0)
    return out


def struct_encode():
    return pack_batch(1, PLOTS_PER_TICK)


def dds_encode():
    t = now_ns()
    return TickInput(1, t, True, [Plot(*make_plot(i, t)) for i in range(PLOTS_PER_TICK)]).serialize()


def soa_encode():
    return plot_batch(1, now_ns(), PLOTS_PER_TICK).serialize()


struct_buf = struct_encode()
dds_buf = dds_encode()
soa_buf = soa_encode()

print(json.dumps({
    "bytes": {"struct": len(struct_buf), "dds_cdr": len(dds_buf), "dds_soa": len(soa_buf)},
    "struct_encode": summary_us(timed(struct_encode)),
    "struct_decode": summary_us(timed(lambda: unpack_batch(struct_buf))),
    "dds_encode": summary_us(timed(dds_encode)),
    "dds_decode": summary_us(timed(lambda: TickInput.deserialize(dds_buf))),
    "dds_soa_encode": summary_us(timed(soa_encode)),
    "dds_soa_decode": summary_us(timed(lambda: PlotBatch.deserialize(soa_buf))),
}))
