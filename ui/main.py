from __future__ import annotations

import sys

import pygame

from runtime.simulation_engine import SimulationEngine
from runtime.simulation_step_result import SimulationStepResult
from runtime.world import World
from scenario.simple_arrival_scenario import SimpleArrivalScenario


WIDTH = 1280
HEIGHT = 720

RADAR_WIDTH = 900
PANEL_WIDTH = WIDTH - RADAR_WIDTH

FPS = 60


class ATCSimulatorUI:
    """Pygame visualization for the ATC simulator."""

    def __init__(self) -> None:
        pygame.init()

        self.screen = pygame.display.set_mode(
            (WIDTH, HEIGHT),
        )
        pygame.display.set_caption(
            "ATC Simulator",
        )

        self.clock = pygame.time.Clock()

        self.font = pygame.font.SysFont(
            "Arial",
            20,
        )

        self.small_font = pygame.font.SysFont(
            "Arial",
            16,
        )

        self.title_font = pygame.font.SysFont(
            "Arial",
            28,
        )

        self.engine = self._create_engine()

        self.last_result: SimulationStepResult | None = None

        self.running = True

    def _create_engine(self) -> SimulationEngine:
        """Create a fresh simulation engine."""

        world = World()

        scenario = SimpleArrivalScenario()

        return SimulationEngine(
            world=world,
            scenario=scenario,
        )

    def reset(self) -> None:
        """Reset the simulation."""

        self.engine.reset()

        self.last_result = None

    def step(self) -> None:
        """Advance the simulation by one tick."""

        if self.engine.is_finished():
            return

        self.last_result = self.engine.tick()

    def run(self) -> None:
        """Run the Pygame event loop."""

        while self.running:
            self._handle_events()
            self._draw()

            pygame.display.flip()

            self.clock.tick(FPS)

        pygame.quit()
        sys.exit()

    def _handle_events(self) -> None:
        """Handle Pygame input events."""

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False

            elif event.type == pygame.KEYDOWN:
                self._handle_key(event)

            elif event.type == pygame.MOUSEBUTTONDOWN:
                self._handle_mouse(event)

    def _handle_key(
        self,
        event: pygame.event.Event,
    ) -> None:
        """Handle keyboard input."""

        if event.key == pygame.K_SPACE:
            self.step()

        elif event.key == pygame.K_r:
            self.reset()

        elif event.key == pygame.K_ESCAPE:
            self.running = False

    def _handle_mouse(
        self,
        event: pygame.event.Event,
    ) -> None:
        """Handle mouse input."""

        if event.button != 1:
            return

        x, y = event.pos

        if self._step_button_rect().collidepoint(x, y):
            self.step()

        elif self._reset_button_rect().collidepoint(x, y):
            self.reset()

    def _draw(self) -> None:
        """Render the complete UI."""

        self.screen.fill((15, 20, 28))

        self._draw_radar()
        self._draw_side_panel()
        self._draw_bottom_bar()

    def _draw_radar(self) -> None:
        """Draw radar display."""

        radar_rect = pygame.Rect(
            0,
            0,
            RADAR_WIDTH,
            HEIGHT,
        )

        pygame.draw.rect(
            self.screen,
            (10, 35, 45),
            radar_rect,
        )

        self._draw_radar_grid()
        self._draw_route()
        self._draw_aircraft()

    def _draw_radar_grid(self) -> None:
        """Draw a simple radar grid."""

        for x in range(0, RADAR_WIDTH, 100):
            pygame.draw.line(
                self.screen,
                (20, 60, 70),
                (x, 0),
                (x, HEIGHT),
            )

        for y in range(0, HEIGHT, 100):
            pygame.draw.line(
                self.screen,
                (20, 60, 70),
                (0, y),
                (RADAR_WIDTH, y),
            )

    def _draw_route(self) -> None:
        """Draw scenario route."""

        aircraft = next(
            self.engine.world.aircraft(),
            None,
        )

        if aircraft is None:
            return

        navigation = aircraft.navigation

        if navigation is None:
            return

        route = navigation.route

        points: list[tuple[int, int]] = []

        for leg in route.legs:
            waypoint = leg.end

            if waypoint is None:
                continue

            points.append(
                self._world_to_screen(
                    waypoint.location.latitude,
                    waypoint.location.longitude,
                )
            )

        if len(points) >= 2:
            pygame.draw.lines(
                self.screen,
                (60, 130, 160),
                False,
                points,
                2,
            )

        for index, point in enumerate(points):
            pygame.draw.circle(
                self.screen,
                (80, 180, 210),
                point,
                6,
            )

            label = self.font.render(
                self._waypoint_name(
                    route.legs[index].end,
                ),
                True,
                (180, 220, 230),
            )

            self.screen.blit(
                label,
                (
                    point[0] + 10,
                    point[1] - 10,
                ),
            )

    def _draw_aircraft(self) -> None:
        """Draw all aircraft."""

        for aircraft in self.engine.world.aircraft():
            x, y = self._world_to_screen(
                aircraft.state.location.latitude,
                aircraft.state.location.longitude,
            )

            pygame.draw.circle(
                self.screen,
                (255, 220, 80),
                (x, y),
                9,
            )

            label = self.font.render(
                aircraft.callsign,
                True,
                (255, 255, 255),
            )

            self.screen.blit(
                label,
                (
                    x + 14,
                    y - 12,
                ),
            )

            heading = aircraft.state.heading

            import math

            heading_rad = math.radians(heading)

            end_x = x + int(
                30 * math.sin(heading_rad)
            )

            end_y = y - int(
                30 * math.cos(heading_rad)
            )

            pygame.draw.line(
                self.screen,
                (255, 220, 80),
                (x, y),
                (end_x, end_y),
                3,
            )

    def _draw_side_panel(self) -> None:
        """Draw aircraft information panel."""

        panel_rect = pygame.Rect(
            RADAR_WIDTH,
            0,
            PANEL_WIDTH,
            HEIGHT - 100,
        )

        pygame.draw.rect(
            self.screen,
            (25, 30, 40),
            panel_rect,
        )

        title = self.title_font.render(
            "AIRCRAFT",
            True,
            (230, 235, 240),
        )

        self.screen.blit(
            title,
            (RADAR_WIDTH + 30, 30),
        )

        aircraft = next(
            self.engine.world.aircraft(),
            None,
        )

        if aircraft is None:
            self._draw_text(
                "No aircraft",
                RADAR_WIDTH + 30,
                90,
            )
            return

        x = RADAR_WIDTH + 30
        y = 90

        self._draw_text(
            aircraft.callsign,
            x,
            y,
            large=True,
        )

        y += 50

        self._draw_text(
            f"Altitude   {aircraft.state.location.altitude:.0f} ft",
            x,
            y,
        )

        y += 35

        self._draw_text(
            f"Speed      {aircraft.state.ground_speed:.0f} kt",
            x,
            y,
        )

        y += 35

        self._draw_text(
            f"Heading    {aircraft.state.heading:.1f}°",
            x,
            y,
        )

        y += 35

        self._draw_text(
            f"Vertical   {aircraft.state.vertical_speed:.0f} ft/min",
            x,
            y,
        )

        y += 50

        target = None

        if aircraft.navigation is not None:
            target = aircraft.navigation.current_target()

        if target is not None:
            self._draw_text(
                f"Target     {target.identifier}",
                x,
                y,
            )

    def _draw_bottom_bar(self) -> None:
        """Draw simulation controls and status."""

        y = HEIGHT - 100

        pygame.draw.rect(
            self.screen,
            (20, 25, 35),
            (0, y, WIDTH, 100),
        )

        tick = self.engine.clock.tick

        self._draw_text(
            f"TICK: {tick}",
            25,
            y + 20,
        )

        status = (
            "COMPLETED"
            if self.engine.is_finished()
            else "RUNNING"
        )

        self._draw_text(
            f"STATUS: {status}",
            25,
            y + 55,
        )

        self._draw_button(
            self._step_button_rect(),
            "STEP",
        )

        self._draw_button(
            self._reset_button_rect(),
            "RESET",
        )

    def _draw_button(
        self,
        rect: pygame.Rect,
        text: str,
    ) -> None:
        """Draw a button."""

        pygame.draw.rect(
            self.screen,
            (45, 65, 80),
            rect,
            border_radius=6,
        )

        label = self.font.render(
            text,
            True,
            (240, 245, 250),
        )

        label_rect = label.get_rect(
            center=rect.center,
        )

        self.screen.blit(
            label,
            label_rect,
        )

    def _draw_text(
        self,
        text: str,
        x: int,
        y: int,
        *,
        large: bool = False,
    ) -> None:
        """Draw text."""

        font = (
            self.title_font
            if large
            else self.font
        )

        surface = font.render(
            text,
            True,
            (230, 235, 240),
        )

        self.screen.blit(
            surface,
            (x, y),
        )

    @staticmethod
    def _waypoint_name(waypoint) -> str:
        """Return a waypoint label."""

        if waypoint is None:
            return "UNKNOWN"

        return waypoint.identifier or waypoint.name or "WAYPOINT"

    @staticmethod
    def _world_to_screen(
        latitude: float,
        longitude: float,
    ) -> tuple[int, int]:
        """
        Convert geographic coordinates to radar coordinates.

        This is intentionally a simple local projection for the MVP.
        """

        min_lat = 36.8
        max_lat = 38.0

        min_lon = 125.8
        max_lon = 127.5

        x_ratio = (
            longitude - min_lon
        ) / (
            max_lon - min_lon
        )

        y_ratio = (
            latitude - min_lat
        ) / (
            max_lat - min_lat
        )

        x = int(
            x_ratio * RADAR_WIDTH
        )

        y = int(
            (1.0 - y_ratio) * HEIGHT
        )

        return (
            max(0, min(RADAR_WIDTH, x)),
            max(0, min(HEIGHT, y)),
        )

    @staticmethod
    def _step_button_rect() -> pygame.Rect:
        return pygame.Rect(
            WIDTH - 270,
            HEIGHT - 75,
            100,
            45,
        )

    @staticmethod
    def _reset_button_rect() -> pygame.Rect:
        return pygame.Rect(
            WIDTH - 150,
            HEIGHT - 75,
            100,
            45,
        )


def main() -> None:
    """Application entry point."""

    app = ATCSimulatorUI()
    app.run()


if __name__ == "__main__":
    main()