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


def default_bus():
    """
    The bus an engine uses when it is given none: ATC_BUS=dds selects
    bus.dds.DdsBus (ATC_BUS_PARTITION joins the processes of one
    session), otherwise (ATC_BUS unset or "inproc") InProcessBus.
    """

    import os

    kind = os.environ.get("ATC_BUS", "inproc").strip().lower()
    if kind == "dds":
        from bus.dds import DdsBus

        return DdsBus(partition=os.environ.get("ATC_BUS_PARTITION") or None)
    if kind in ("", "inproc"):
        return InProcessBus()
    raise ValueError(f"ATC_BUS={kind!r}: use inproc or dds")


__all__ = ["Disposed", "InProcessBus", "Reader", "default_bus", "topics", "v1"]
