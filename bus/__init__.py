"""
Message bus between the simulator, the operational core, the console
and the agents (docs/architecture/21_phase0_engine_split.md).

    from bus import InProcessBus, topics, v1

    bus = InProcessBus()
    plots = bus.reader(topics.PLOTS)
    bus.publish(topics.PLOTS, v1.PlotBatch(...))
    for batch in plots.take(): ...

Messages are the types generated from interfaces/atc.idl.
"""

from bus._contract import v1
from bus import topics
from bus.inproc import Disposed, InProcessBus, Reader

__all__ = ["Disposed", "InProcessBus", "Reader", "topics", "v1"]
