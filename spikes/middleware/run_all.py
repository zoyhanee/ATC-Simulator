"""
Runs the middleware spike: every test for ZeroMQ and Cyclone DDS, as
separate processes on one host. Writes results.json next to this file.

    python run_all.py            # all tests
    python run_all.py --quick    # fewer ticks/plots
"""

from __future__ import annotations

import json
import os
import platform
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
QUICK = "--quick" in sys.argv


class Proc:
    def __init__(self, script: str, *args: str):
        self.p = subprocess.Popen(
            [sys.executable, "-u", script, *map(str, args)],
            cwd=HERE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.lines: queue.Queue = queue.Queue()
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self.p.stdout:
            line = line.strip()
            if line.startswith("{"):
                self.lines.put(json.loads(line))

    def next(self, timeout: float) -> dict | None:
        try:
            return self.lines.get(timeout=timeout)
        except queue.Empty:
            return None

    def wait(self, timeout: float) -> list[dict]:
        try:
            self.p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.p.kill()
        time.sleep(0.1)
        items = []
        while not self.lines.empty():
            items.append(self.lines.get())
        err = self.p.stderr.read().strip()
        if self.p.returncode not in (0, -9) and err:
            items.append({"stderr": err[-800:]})
        return items

    def kill(self) -> int:
        t = time.monotonic_ns()
        self.p.send_signal(signal.SIGKILL)
        return t


def pair(first: tuple, second: tuple, timeout: float, gap: float = 0.3) -> list[dict]:
    a = Proc(*first)
    time.sleep(gap)
    b = Proc(*second)
    return b.wait(timeout) + a.wait(timeout)


def detect(sub: Proc, pub: Proc, settle: float = 1.5) -> dict:
    try:
        alive = sub.next(20)
        if not alive or alive.get("event") != "alive":
            return {"error": "never alive", "got": alive}
        time.sleep(settle)
        t_kill = pub.kill()
        lost = sub.next(20)
        if not lost or lost.get("event") != "lost":
            return {"error": "loss not detected within 20 s"}
        return {"detect_ms": round((lost["t"] - t_kill) / 1e6, 1)}
    finally:
        pub.p.kill()
        sub.p.kill()


def main() -> None:
    rate, secs = (2000, 2) if QUICK else (2000, 5)
    batch_ticks, single_ticks = (100, 20) if QUICK else (1000, 100)
    results: dict = {
        "host": {"machine": platform.machine(), "system": platform.system(), "python": platform.python_version(),
                 "cpus": os.cpu_count()},
        "params": {"stream_rate": rate, "stream_s": secs, "plots_per_tick": 500,
                   "batch_ticks": batch_ticks, "single_ticks": single_ticks},
    }
    for lib, script in (("zmq", "bench_zmq.py"), ("dds", "bench_dds.py")):
        r: dict = {}
        print(f"[{lib}] stream", flush=True)
        r["stream"] = pair((script, "stream", "sub"), (script, "stream", "pub", rate, secs), 60)
        print(f"[{lib}] lockstep batch", flush=True)
        r["lockstep_batch"] = pair((script, "lockstep", "core"), (script, "lockstep", "sim", batch_ticks, "batch"), 300)
        print(f"[{lib}] lockstep single", flush=True)
        r["lockstep_single"] = pair((script, "lockstep", "core"),
                                    (script, "lockstep", "sim", single_ticks, "single"), 300)
        if lib == "dds":
            print("[dds] lockstep soa", flush=True)
            r["lockstep_soa"] = pair((script, "lockstep", "core", "soa"),
                                     (script, "lockstep", "sim", batch_ticks, "soa"), 300)
        print(f"[{lib}] late joiner", flush=True)
        if lib == "zmq":
            r["late_plain"] = pair((script, "late", "core", 5, "plain"), (script, "late", "display", "plain"), 20, 2.0)
            r["late_snapshot"] = pair((script, "late", "core", 5, "snapshot"),
                                      (script, "late", "display", "snapshot"), 20, 2.0)
        else:
            r["late"] = pair((script, "late", "core", 5), (script, "late", "display"), 20, 2.0)
        print(f"[{lib}] liveness", flush=True)
        lease = "1.0"
        sub = Proc(script, "liveness", "sub", lease)
        time.sleep(0.3)
        pub = Proc(script, "liveness", "pub", *([] if lib == "zmq" else [lease]))
        r["liveness"] = detect(sub, pub)
        if lib == "dds":
            print("[dds] failover", flush=True)
            reader = Proc(script, "failover", "reader", "0.5", 8)
            time.sleep(0.3)
            primary = Proc(script, "failover", "writer", "PRIMARY", 10, "0.5")
            standby = Proc(script, "failover", "writer", "STANDBY", 5, "0.5")
            time.sleep(3.0)
            t_kill = primary.kill()
            events = reader.wait(15)
            standby.p.kill()
            switch = [e for e in events if e.get("source") == "STANDBY" and e.get("t", 0) > t_kill]
            r["failover"] = {
                "events": events,
                "switch_after_kill_ms": round((switch[0]["t"] - t_kill) / 1e6, 1) if switch else None,
            }
        results[lib] = r
    print("[codec] encode/decode cost", flush=True)
    results["codec"] = Proc("codec_bench.py").wait(120)
    (HERE / "results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
