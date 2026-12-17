"""
Domain events and tick markers on the bus (phase 0-2 slice E,
docs/architecture/21_phase0_engine_split.md).

* `publish(events)`: each event of the tick as an `Event` message, with
  the id the session log has ("<tick>.<n>"). Ids are given in one place
  (World.emit, one counter per tick), by the core: the simulator sends
  its events (loss of separation, state changes, the simulated positions'
  events) without an id on topics.SIM_EVENTS (`event_message` with their
  `order`) and the core numbers them at their place in the tick
  (`sim_event_of`, runtime.simulator_link, phase 0-6c3b2), so they and
  the core's are numbered in the order they happened. Encoded only when
  someone reads the topic (in a session the simulator does: its score
  reads the core's events from these messages, `event_of`, phase 0-6c5g,
  and it learns its own events' ids from the messages that carry their
  `order`, phase 0-6c5h).
* `time_sync(...)`: the lockstep markers of slice F - PHASE_INPUT_COMPLETE
  (the simulator has given the core this tick's inputs),
  PHASE_COMMANDS_DONE (the core has sent its clearances and state after
  the commands), PHASE_FLIGHT_DONE (the simulator has sent its flight
  steps' messages; the two mid-tick markers since 0-6c5l) and
  PHASE_TICK_DONE (the core has finished the tick); between ticks
  PHASE_BETWEEN_TICKS (the simulator has sent what goes between ticks:
  the session start, the instructor's input) and PHASE_BETWEEN_TAKEN (the
  core has taken it and answered, phase 0-6c5p). Each carries its
  sender's messages per topic since that sender's last marker (the
  sides' bus.counting views, phase 0-6c5m). In one process the
  coordinator still calls both sides, so nobody waits for the counts,
  except a gated core (gate_core, bus.gate, phase 0-6c5s), which waits
  for the simulator's.
"""

from __future__ import annotations

import json

from bus import topics, v1
from runtime.event_catalog import EVENT_CATALOG
from runtime.sim_event import SimEvent

CATEGORY = {
    "Lifecycle": v1.EventCategory.EC_LIFECYCLE,
    "Decision": v1.EventCategory.EC_DECISION,
    "Command": v1.EventCategory.EC_COMMAND,
    "Operational": v1.EventCategory.EC_OPERATIONAL,
    "StateChange": v1.EventCategory.EC_STATE_CHANGE,
    "Safety": v1.EventCategory.EC_SAFETY,
    "Environment": v1.EventCategory.EC_ENVIRONMENT,
    "Observation": v1.EventCategory.EC_OBSERVATION,
}


def event_message(event, order: v1.SimOrder | None = None) -> v1.Event:
    """
    An event as a message; `order`: its place in the tick, for a simulator
    event (not numbered yet). A simulator event the core numbered carries
    the place it was sent with (SimEvent.order, phase 0-6c5h).
    """
    _name, category, _meaning = EVENT_CATALOG.get(event.kind, ("", "Operational", ""))
    kept = getattr(event, "order", None)
    if order is None and kept is not None:
        order = v1.SimOrder(step=kept[0], seq=kept[1])
    return v1.Event(
        stamp=v1.Stamp(tick=event.tick, time_s=event.sim_time),
        event_id=event.id,
        kind=event.kind,
        category=CATEGORY[category],
        source=getattr(event, "source", None) or "",
        target=getattr(event, "target", None) or "",
        cause=getattr(event, "cause", None) or "",
        data_json=json.dumps(event.data, ensure_ascii=False, default=str),
        order=order,
    )


def sim_event_of(message: v1.Event) -> SimEvent:
    """
    A simulator event from its message, for the core to number (World.emit).
    Its data is what the session log records (JSON: tuples become lists,
    other values their str).
    """
    return event_of(message, origin="sim")


def event_of(message: v1.Event, origin: str | None = None) -> SimEvent:
    """
    An event from its message, with the id it carries (an EVENTS message:
    the one the core gave it; "" on SIM_EVENTS) and its place in the tick
    if the simulator sent it (`order`; origin "sim", else the core's). The
    simulator scores the core's events from these and learns the ids of
    its own (sim.engine.SimulatorEngine.take_core_events, phases 0-6c5g/h).
    """
    order = message.order
    if origin is None:
        origin = "sim" if order is not None else "core"
    return SimEvent(
        tick=message.stamp.tick,
        kind=message.kind,
        sim_time=message.stamp.time_s,
        data=json.loads(message.data_json),
        source=message.source or None,
        target=message.target or None,
        id=message.event_id,
        cause=message.cause or None,
        origin=origin,
        order=(order.step, order.seq) if order is not None else None,
    )


class EventStream:
    def __init__(self, bus) -> None:
        self.bus = bus

    def publish(self, events: list) -> None:
        if not self.bus.has_readers(topics.EVENTS):
            return
        for event in events:
            if getattr(event, "id", ""):
                self.bus.publish(topics.EVENTS, event_message(event))

    def time_sync(self, tick: int, time: float, phase, sender: str, sent: list | None = None) -> None:
        """A tick marker; `sent`: the sender's messages per topic since its last marker (bus.counting)."""
        self.bus.publish(topics.TIME, v1.TimeSync(
            stamp=v1.Stamp(tick=tick, time_s=time),
            mode=v1.ClockMode.CLOCK_LOCKSTEP,
            speed=1.0,
            phase=phase,
            sender=sender,
            sent=list(sent or []),
        ))
