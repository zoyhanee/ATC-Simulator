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


# the DDS partition of the processes of one local session (simulator, consoles, AI agent) when
# ATC_BUS_PARTITION is not set
LOCAL_PARTITION = "atc-local"


def use_dds(parser, what: str) -> str:
    """
    Processes of one session meet on DDS: ATC_BUS=dds (set here when unset) and one partition
    (ATC_BUS_PARTITION, LOCAL_PARTITION when unset). The partition. `parser`: an argparse parser
    whose error() stops the program when another bus is asked for.
    """

    import os

    kind = os.environ.get("ATC_BUS", "").strip().lower()
    if kind not in ("", "dds"):
        parser.error(f"{what} needs the DDS bus (ATC_BUS=dds), not ATC_BUS={kind}")
    os.environ["ATC_BUS"] = "dds"
    return os.environ.setdefault("ATC_BUS_PARTITION", LOCAL_PARTITION)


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


__all__ = ["LOCAL_PARTITION", "Disposed", "InProcessBus", "Reader", "default_bus", "topics", "use_dds", "v1"]
