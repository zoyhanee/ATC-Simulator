from __future__ import annotations

from dataclasses import dataclass, field

from navigation.navigation_follower import NavigationFollower
from navigation.route_tracker import RouteTracker
from physics.aircraft_dynamics import AircraftDynamics
from runtime.clock import SimulationClock
from runtime.event import BaseEvent
from runtime.event_processor import EventProcessor
from runtime.scheduler import Scheduler
from runtime.world import World
from scenario.base_scenario import BaseScenario


@dataclass(slots=True)
class SimulationEngine:
    """
    Central runtime orchestrator.

    The SimulationEngine advances simulation time and
    coordinates all runtime subsystems.
    """

    world: World

    scenario: BaseScenario | None = None

    clock: SimulationClock = field(default_factory=SimulationClock)

    scheduler: Scheduler = field(init=False)

    event_processor: EventProcessor = field(init=False)

    def __post_init__(self) -> None:
        self.scheduler = Scheduler(self.clock)
        self.event_processor = EventProcessor(self.world)

        if self.scenario is not None:
            self.scenario.initialize(self.world)

    def tick(self) -> list[BaseEvent]:
        """
        Advance the simulation by one tick.

        Returns
        -------
        list[BaseEvent]
            Events processed during this tick.
        """

        self.clock.advance()

        self._update_scenario()

        processed_events = self._process_events()

        self._update_navigation()

        self._update_physics()

        return processed_events

    def _update_scenario(self) -> None:
        """
        Update the active scenario.
        """

        if self.scenario is None:
            return

        self.scenario.update(
            world=self.world,
            simulation_time=float(self.clock.tick),
        )

    def _process_events(self) -> list[BaseEvent]:
        """
        Process all scheduled events.
        """

        scheduled_events = self.scheduler.pop_ready_events()

        processed_events: list[BaseEvent] = []

        for scheduled in scheduled_events:
            self.event_processor.process(scheduled.event)
            processed_events.append(scheduled.event)

        return processed_events

    def _update_navigation(self) -> None:
        """
        Update all navigation systems.
        """

        RouteTracker.update_world(self.world)
        NavigationFollower.update_world(self.world)

    def _update_physics(self) -> None:
        """
        Update all aircraft dynamics.
        """

        AircraftDynamics.update_world(
            world=self.world,
            dt=1.0,
        )

    def reset(self) -> None:
        """
        Reset the simulation runtime.
        """

        self.clock.reset()
        self.scheduler.clear()