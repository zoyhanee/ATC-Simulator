"""
Domain events and tick markers on the bus (phase 0-2 slice E,
docs/architecture/21_phase0_engine_split.md).

* `publish(events)`: each event of the tick as an `Event` message, with
  the id the session log has ("<tick>.<n>"). Ids are given in one place
  (World.emit, one counter per tick for both sides), so the simulator's
  events (loss of separation, state changes) and the core's are numbered
  in the order they happened. Encoded only when someone reads the topic.
* `time_sync(...)`: the lockstep markers of slice F - PHASE_INPUT_COMPLETE
  (the simulator has given the core this tick's inputs) and
  PHASE_TICK_DONE (the core has finished the tick). Until then the
  coordinator calls both sides and the markers only say where the tick
  stands.
"""

from __future__ import annotations

import json

from bus import topics, v1
from runtime.event_catalog import EVENT_CATALOG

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


def event_message(event) -> v1.Event:
    _name, category, _meaning = EVENT_CATALOG.get(event.kind, ("", "Operational", ""))
    return v1.Event(
        stamp=v1.Stamp(tick=event.tick, time_s=event.sim_time),
        event_id=event.id,
        kind=event.kind,
        category=CATEGORY[category],
        source=getattr(event, "source", None) or "",
        target=getattr(event, "target", None) or "",
        cause=getattr(event, "cause", None) or "",
        data_json=json.dumps(event.data, ensure_ascii=False, default=str),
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

    def time_sync(self, tick: int, time: float, phase, sender: str) -> None:
        self.bus.publish(topics.TIME, v1.TimeSync(
            stamp=v1.Stamp(tick=tick, time_s=time),
            mode=v1.ClockMode.CLOCK_LOCKSTEP,
            speed=1.0,
            phase=phase,
            sender=sender,
            sent=[],        # one process: the coordinator calls both sides, nothing to wait for
        ))
