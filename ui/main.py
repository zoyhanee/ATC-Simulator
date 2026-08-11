from __future__ import annotations

import sys
import math

import pygame

from knowledge.aircraft import Aircraft
from runtime.simulation_engine import SimulationEngine
from runtime.simulation_step_result import SimulationStepResult
from runtime.world import World
from commands.heading_command import HeadingCommand
from commands.altitude_command import AltitudeCommand
from commands.speed_command import SpeedCommand
from scenario.simple_arrival_scenario import SimpleArrivalScenario
from scenario.conflict_scenario import ConflictScenario


WIDTH = 1280
HEIGHT = 720

RADAR_WIDTH = 900
PANEL_WIDTH = WIDTH - RADAR_WIDTH

FPS = 60
SIMULATION_TICK_INTERVAL = 0.1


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
        
        self.scenario_name = "CONFLICT"

        self.engine = self._create_engine()

        self.last_result = None

        self.running = True
        
        self.simulation_running = True
        
        self._simulation_accumulator = 0.0
        
        self.selected_aircraft_id = None
        
        self.command_popup_open = False
        self.command_input = ""
        self.command_input_mode: str | None = None

    def _create_engine(self) -> SimulationEngine:
        """Create a fresh simulation engine."""

        world = World()

        if self.scenario_name == "ARRIVAL":
            scenario = SimpleArrivalScenario()
        else:
            scenario = ConflictScenario()

        return SimulationEngine(
            world=world,
            scenario=scenario,
        )

    def reset(self) -> None:
        """Reset the simulation."""

        self.engine = self._create_engine()

        self.last_result = None
        self.selected_aircraft_id = None
        
        self.command_popup_open = False
        self.command_input = ""
        self.command_input_mode = None
        
        self._simulation_accumulator = 0.0

    def step(self) -> None:
        """Advance the simulation by one tick."""

        if self.engine.is_finished():
            return

        self.last_result = self.engine.tick()
    
    def toggle_simulation(self) -> None:
        """Pause or resume the simulation."""

        self.simulation_running = (
            not self.simulation_running
        )

    def run(self) -> None:
        """Run the Pygame event loop."""

        while self.running:
            dt = self.clock.tick(FPS) / 1000.0
            self._handle_events()
            
            if self.simulation_running:
                self._simulation_accumulator += dt
                
                while(
                    self._simulation_accumulator
                    >= SIMULATION_TICK_INTERVAL
                ):
                    if not self.engine.is_finished():
                        self.step()
                    self._simulation_accumulator -= (
                        SIMULATION_TICK_INTERVAL
                    )
                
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
        
        if not self.command_popup_open:
            return
        
        if self.command_input_mode is None:
            return
        
        if event.key == pygame.K_BACKSPACE:
            self.command_input = (
                self.command_input[:-1]
            )
            return
        
        if event.key == pygame.K_RETURN:
            self._submit_command()
            return
        
        if event.key == pygame.K_ESCAPE:
            self.command_input_mode = None
            self.command_input = ""
            return
            
        if event.unicode.isdigit():
            self.command_input += event.unicode
            
        if event.key == pygame.K_SPACE:
            self.toggle_simulation()

        elif event.key == pygame.K_r:
            self.reset()

        elif event.key == pygame.K_LEFT:
            self._change_heading(-10.0)

        elif event.key == pygame.K_RIGHT:
            self._change_heading(10.0)

        elif event.key == pygame.K_ESCAPE:
            self.running = False

    def _handle_mouse(
        self,
        event: pygame.event.Event,
    ) -> None:
        x, y = event.pos

        # Popup has priority
        if self.command_popup_open:
            self._handle_command_popup_click(x, y)
            return

        # Scenario buttons
        if self._arrival_scenario_button_rect().collidepoint(x, y):
            self._select_scenario("ARRIVAL")
            return

        if self._conflict_scenario_button_rect().collidepoint(x, y):
            self._select_scenario("CONFLICT")
            return

        # Step
        if self._step_button_rect().collidepoint(x, y):
            self.step()
            return

        # Reset
        if self._reset_button_rect().collidepoint(x, y):
            self.reset()
            return

        # Heading / altitude buttons
        if self._heading_minus_button_rect().collidepoint(x, y):
            self._change_heading(-10)
            return

        if self._heading_plus_button_rect().collidepoint(x, y):
            self._change_heading(10)
            return

        if self._altitude_down_button_rect().collidepoint(x, y):
            self._change_altitude(-1000)
            return

        if self._altitude_up_button_rect().collidepoint(x, y):
            self._change_altitude(1000)
            return

        # Aircraft selection
        self._select_aircraft(x, y)
        
    def _select_aircraft(
        self,
        x: int,
        y: int,
    ) -> None:
        """Select an aircraft by clicking its radar position."""

        for aircraft in self.engine.world.aircraft():
            aircraft_x, aircraft_y = self._world_to_screen(
                aircraft.state.location.latitude,
                aircraft.state.location.longitude,
            )

            distance = (
                (x - aircraft_x) ** 2
                + (y - aircraft_y) ** 2
            ) ** 0.5

            if distance <= 15:
                self.selected_aircraft_id = aircraft.id
                
                self.engine.command_processor.authority.grant(
                    aircraft.id,
                )
                
                self.command_popup_open = True
                self.command_input = ""
                self.command_input_mode = None
                
                return

    def _draw(self) -> None:
        """Render the complete UI."""

        self.screen.fill((15, 20, 28))

        self._draw_radar()
        self._draw_side_panel()
        self._draw_conflict_alert()
        self._draw_bottom_bar()
        
        if self.command_popup_open:
            self._draw_command_popup()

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
        
        for aircraft in self.engine.world.aircraft():
            self._draw_aircraft(aircraft)
        
        self._draw_conflict_lines()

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

        aircraft = None

        if self.selected_aircraft_id is not None:
            entity = self.engine.world.get_entity(
                self.selected_aircraft_id,
            )

            if isinstance(entity, Aircraft):
                aircraft = entity

        if aircraft is None:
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

    def _draw_aircraft(
        self,
        aircraft: Aircraft,
    ) -> None:
        """Draw a single aircraft."""

        x, y = self._world_to_screen(
            aircraft.state.location.latitude,
            aircraft.state.location.longitude,
        )

        is_selected = (
            aircraft.id == self.selected_aircraft_id
        )

        if is_selected:
            pygame.draw.circle(
                self.screen,
                (255, 255, 255),
                (x, y),
                16,
                2,
            )

        pygame.draw.circle(
            self.screen,
            (255, 220, 80),
            (x, y),
            9,
        )

        self._draw_aircraft_label(
            aircraft,
            x,
            y,
        )

        self._draw_aircraft_heading(
            aircraft,
            x,
            y,
        )
        
    def _draw_aircraft_label(
        self,
        aircraft: Aircraft,
        x: int,
        y: int,
    ) -> None:
        """Draw the aircraft callsign."""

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
        
    def _draw_aircraft_heading(
        self,
        aircraft: Aircraft,
        x: int,
        y: int,
    ) -> None:
        """Draw the aircraft heading indicator."""

        heading_rad = math.radians(
            aircraft.state.heading,
        )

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
        
        x = RADAR_WIDTH + 30
        
        # Scenario
        self._draw_text(
            "SCENARIO",
            x,
            25,
            large=True,
        )

        self._draw_button(
            self._arrival_scenario_button_rect(),
            "ARRIVAL",
        )

        self._draw_button(
            self._conflict_scenario_button_rect(),
            "CONFLICT",
        )
        # Aircraft
        self._draw_text(
            "AIRCRAFT",
            x,
            140,
            large=True,
        )

        aircraft = next(
            self.engine.world.aircraft(),
            None,
        )

        if aircraft is None:
            self._draw_text(
                "No aircraft",
                x,
                190,
            )
            return

        y = 190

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

        y += 30

        self._draw_text(
            f"Speed      {aircraft.state.ground_speed:.0f} kt",
            x,
            y,
        )

        y += 30

        self._draw_text(
            f"Heading    {aircraft.state.heading:.1f}°",
            x,
            y,
        )

        y += 30

        self._draw_text(
            f"Vertical   {aircraft.state.vertical_speed:.0f} ft/min",
            x,
            y,
        )

        y += 30

        target = None

        if aircraft.navigation is not None:
            target = aircraft.navigation.current_target()

        if target is not None:
            self._draw_text(
                f"Target     {target.identifier}",
                x,
                y,
            )

        # Command buttons
        self._draw_button(
            self._heading_minus_button_rect(),
            "HDG -10°",
        )

        self._draw_button(
            self._heading_plus_button_rect(),
            "HDG +10°",
        )

        self._draw_button(
            self._altitude_up_button_rect(),
            "ALT +1000",
        )

        self._draw_button(
            self._altitude_down_button_rect(),
            "ALT -1000",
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

        if self.engine.is_finished():
            status = "COMPLETED"
        elif self.simulation_running:
            status = "RUNNING"
        else:
            status = "PAUSED"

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
        

    def _change_heading(
        self,
        delta: float,
    ) -> None:
        """Issue a heading command for the selected aircraft."""

        if self.selected_aircraft_id is None:
            return

        aircraft = self.engine.world.get_entity(
            self.selected_aircraft_id,
        )

        if not isinstance(aircraft, Aircraft):
            return

        new_heading = (
            aircraft.state.heading + delta
        ) % 360.0

        command = HeadingCommand(
            aircraft_id=self.selected_aircraft_id,
            heading=new_heading,
        )

        self.engine.command_queue.push(command)
        

    def _change_altitude(
        self,
        delta: float,
    ) -> None:
        """Issue an altitude command for the selected aircraft."""

        if self.selected_aircraft_id is None:
            return

        aircraft = self.engine.world.get_entity(
            self.selected_aircraft_id,
        )

        if not isinstance(aircraft, Aircraft):
            return

        new_altitude = max(
            0.0,
            aircraft.state.location.altitude + delta,
        )

        command = AltitudeCommand(
            aircraft_id=self.selected_aircraft_id,
            altitude=new_altitude,
        )
        
        print(
            f"[ALT COMMAND] "
            f"{aircraft.callsign}: "
            f"{aircraft.state.location.altitude} "
            f"-> {new_altitude}"
        )

        self.engine.command_queue.push(command)
        
        
    def _draw_conflict_alert(self) -> None:
        """Draw the current conflict warning."""

        if self.last_result is None:
            return

        conflicts = self.last_result.conflicts

        if not conflicts:
            return

        for conflict in conflicts:
            separation = conflict.separation

        alert_rect = pygame.Rect(
            25,
            25,
            300,
            70,
        )

        pygame.draw.rect(
            self.screen,
            (120, 35, 35),
            alert_rect,
            border_radius=8,
        )

        conflict_count = len(conflicts)

        self._draw_text(
            "CONFLICT ALERT",
            40,
            35,
        )

        self._draw_text(
            f"{conflict_count} conflict(s) detected",
            40,
            65,
        )
        
    
    def _draw_conflict_lines(self) -> None:
        """Draw separation lines between conflicting aircraft."""

        if self.last_result is None:
            return

        conflicts = self.last_result.conflicts

        if not conflicts:
            return

        for conflict in conflicts:
            first = self.engine.world.get_entity(
                conflict.first_aircraft_id,
            )

            second = self.engine.world.get_entity(
                conflict.second_aircraft_id,
            )

            if not isinstance(first, Aircraft):
                continue

            if not isinstance(second, Aircraft):
                continue

            first_x, first_y = self._world_to_screen(
                first.state.location.latitude,
                first.state.location.longitude,
            )

            second_x, second_y = self._world_to_screen(
                second.state.location.latitude,
                second.state.location.longitude,
            )

            pygame.draw.line(
                self.screen,
                (255, 80, 80),
                (first_x, first_y),
                (second_x, second_y),
                2,
            )

            distance = conflict.separation.horizontal_distance_nm

            label = self.font.render(
                f"{distance:.1f} NM",
                True,
                (255, 255, 255),
            )

            center_x = (
                first_x + second_x
            ) // 2

            center_y = (
                first_y + second_y
            ) // 2

            label_rect = label.get_rect(
                center=(
                    center_x,
                    center_y - 10,
                ),
            )

            self.screen.blit(
                label,
                label_rect,
            )
            
    def _draw_command_popup(self) -> None:
        """Draw the aircraft command popup."""

        aircraft = self.engine.world.get_entity(
            self.selected_aircraft_id,
        )

        if not isinstance(aircraft, Aircraft):
            return

        rect = self._command_popup_rect()

        pygame.draw.rect(
            self.screen,
            (25, 30, 40),
            rect,
            border_radius=10,
        )

        pygame.draw.rect(
            self.screen,
            (100, 110, 125),
            rect,
            2,
            border_radius=10,
        )

        self._draw_text(
            aircraft.callsign,
            rect.x + 20,
            rect.y + 20,
        )

        self._draw_text(
            f"ALT {aircraft.state.location.altitude:.0f} ft",
            rect.x + 20,
            rect.y + 55,
        )

        self._draw_text(
            f"HDG {aircraft.state.heading:.0f}°",
            rect.x + 20,
            rect.y + 80,
        )

        self._draw_text(
            f"SPD {aircraft.state.ground_speed:.0f} kt",
            rect.x + 20,
            rect.y + 105,
        )

        self._draw_text(
            "HEADING",
            rect.x + 20,
            rect.y + 145,
        )

        self._draw_input_box(
            rect.x + 20,
            rect.y + 170,
            "heading",
        )

        self._draw_text(
            "ALTITUDE",
            rect.x + 20,
            rect.y + 220,
        )

        self._draw_input_box(
            rect.x + 20,
            rect.y + 245,
            "altitude",
        )

        self._draw_text(
            "SPEED",
            rect.x + 20,
            rect.y + 295,
        )

        self._draw_input_box(
            rect.x + 20,
            rect.y + 320,
            "speed",
        )

        self._draw_button(
            pygame.Rect(
                rect.x + 20,
                rect.bottom - 45,
                110,
                30,
            ),
            "CLOSE",
        )
        
    def _select_scenario(
        self,
        scenario_name: str,
    ) -> None:
        """Switch to a new simulation scenario."""

        if scenario_name == self.scenario_name:
            return

        self.scenario_name = scenario_name

        self.selected_aircraft_id = None
        self.command_popup_open = False
        self.command_input = ""
        self.command_input_mode = None
        self.last_result = None
        self._simulation_accumulator = 0.0

        self.engine = self._create_engine()
            
        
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
        
    def _draw_input_box(
        self,
        x: int,
        y: int,
        mode: str,
    ) -> None:
        """Draw a command input box."""

        rect = pygame.Rect(
            x,
            y,
            170,
            35,
        )

        active = (
            self.command_input_mode == mode
        )

        border_color = (
            (255, 220, 80)
            if active
            else (100, 110, 125)
        )

        pygame.draw.rect(
            self.screen,
            (15, 20, 28),
            rect,
            border_radius=5,
        )

        pygame.draw.rect(
            self.screen,
            border_color,
            rect,
            2,
            border_radius=5,
        )

        value = (
            self.command_input
            if active
            else "Click to enter"
        )

        self._draw_text(
            value,
            x + 10,
            y + 8,
        )
        
    def _submit_command(self) -> None:
        """Submit the current command."""

        if not self.command_input:
            return

        if self.selected_aircraft_id is None:
            return

        try:
            value = float(self.command_input)
        except ValueError:
            self.command_input = ""
            return

        if self.command_input_mode == "heading":
            if not 0.0 <= value < 360.0:
                self.command_input = ""
                return

            command = HeadingCommand(
                aircraft_id=self.selected_aircraft_id,
                heading=value,
            )

        elif self.command_input_mode == "altitude":
            if value < 0.0:
                self.command_input = ""
                return

            command = AltitudeCommand(
                aircraft_id=self.selected_aircraft_id,
                altitude=value,
            )

        elif self.command_input_mode == "speed":
            if value < 0.0:
                self.command_input = ""
                return

            command = SpeedCommand(
                aircraft_id=self.selected_aircraft_id,
                ground_speed=value,
            )

        else:
            return

        self.engine.command_queue.push(command)

        self.command_input = ""
        self.command_input_mode = None
        

    def _handle_command_popup_click(
        self,
        x: int,
        y: int,
    ) -> bool:
        """Handle clicks inside the command popup."""

        rect = self._command_popup_rect()

        if not rect.collidepoint(x, y):
            return False

        if pygame.Rect(
            rect.x + 20,
            rect.y + 170,
            170,
            35,
        ).collidepoint(x, y):
            self.command_input_mode = "heading"
            self.command_input = ""
            return True

        if pygame.Rect(
            rect.x + 20,
            rect.y + 245,
            170,
            35,
        ).collidepoint(x, y):
            self.command_input_mode = "altitude"
            self.command_input = ""
            return True

        if pygame.Rect(
            rect.x + 20,
            rect.y + 320,
            170,
            35,
        ).collidepoint(x, y):
            self.command_input_mode = "speed"
            self.command_input = ""
            return True

        close_rect = pygame.Rect(
            rect.x + 20,
            rect.bottom - 45,
            110,
            30,
        )

        if close_rect.collidepoint(x, y):
            self.command_popup_open = False
            self.command_input_mode = None
            self.command_input = ""
            return True

        return True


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
        
    @staticmethod
    def _heading_minus_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 30,
            420,
            120,
            40,
        )


    @staticmethod
    def _heading_plus_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 165,
            420,
            120,
            40,
        )


    @staticmethod
    def _altitude_down_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 30,
            470,
            120,
            40,
        )


    @staticmethod
    def _altitude_up_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 165,
            470,
            120,
            40,
        )
        

    @staticmethod
    def _arrival_scenario_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 30,
            70,
            120,
            40,
        )


    @staticmethod
    def _conflict_scenario_button_rect() -> pygame.Rect:
        return pygame.Rect(
            RADAR_WIDTH + 165,
            70,
            120,
            40,
        )
        
    
    @staticmethod
    def _command_popup_rect() -> pygame.Rect:
        """Return the command popup rectangle."""

        return pygame.Rect(
            WIDTH - 330,
            70,
            300,
            430,
        )


def main() -> None:
    """Application entry point."""

    app = ATCSimulatorUI()
    app.run()


if __name__ == "__main__":
    main()