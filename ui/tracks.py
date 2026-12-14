"""
Track symbols, speed vectors and data blocks.

* Symbol: the identification letter (F, J, C, R, P, H, S, U, I, A,
  T, N, K) in its identity colour. Alerts add a thin ring.
* Speed: the leader (velocity vector) from the symbol; its length is
  the distance flown in the selected time (DISPLAY settings; none when
  the vector is off).
* History: the radar plots of the last N seconds (DISPLAY settings,
  default 40 s) as dots in the track's colour, the oldest faintest.
  Each dot knows the radar site that made it (Shift+click a dot).
* Data block: callsign / altitude, trend, cleared level, ground speed
  (tens of kt) / destination
  (military: assigned MOA). Colour = control state. Blocks are placed
  automatically without overlapping anything else; a block moved with
  a right-drag keeps its manual offset (right-click it to reset).
"""

from __future__ import annotations

import math
import time as wallclock
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import pygame

from knowledge.aircraft_category import AircraftCategory
from knowledge.identity import identity
from knowledge.nav_mode import NavMode
from ui import theme
from ui.labels import LabelPlacer

SYMBOL_HIT_RADIUS = 9
GAP = 8
HALO = (4, 8, 12)


DOT_HIT_RADIUS = 6


@dataclass(frozen=True, slots=True)
class HistoryDot:
    """A past radar plot of a track (scope coordinates in NM)."""
    time: float
    x: float
    y: float
    plot: Any = None     # runtime.observation_model.RadarPlot (site, range, bearing, altitude)

    @property
    def site(self) -> str | None:
        return getattr(self.plot, "site", None)


def history_window(trail, now: float, seconds: float) -> list:
    """
    The dots to draw from a trail (oldest first, newest last - the
    newest is the plot under the symbol): plots of the last `seconds`,
    without the newest, nearest first.
    """

    if seconds <= 0 or not trail:
        return []
    start = now - seconds - 1e-6
    shown = []
    points = list(trail)
    for dot in reversed(points[:-1]):
        if dot.time < start:
            break
        shown.append(dot)
    return shown


def fmt_fl(altitude_ft) -> str:
    if altitude_ft is None:
        return "---"
    return f"{int(round(altitude_ft / 100.0)):03d}"


@dataclass
class TrackLayout:
    aircraft_id: UUID
    pos: tuple[float, float]
    vector_end: tuple[float, float]
    symbol: str
    symbol_color: tuple
    block_color: tuple
    lines: list[str]
    block_rect: pygame.Rect | None
    ring: tuple | None
    selected: bool
    history_end: tuple[float, float] | None = None   # oldest history dot shown (screen)

    def own_lines(self) -> list:
        """Screen segments of the track's own vector and history."""
        lines = [(self.pos, self.vector_end)]
        if self.history_end is not None:
            lines.append((self.pos, self.history_end))
        return lines

    def covers_own_lines(self, rect: pygame.Rect) -> bool:
        return any(rect.clipline(a, b) for a, b in self.own_lines() if a != b)


class TrackRenderer:
    def __init__(self, font, font_small, font_symbol, symbol_px: int = 12) -> None:
        self.font = font
        self.font_small = font_small
        self.font_symbol = font_symbol
        self.symbol_px = symbol_px
        self.manual_offsets: dict[UUID, tuple[int, int]] = {}
        self._auto_choice: dict[UUID, int] = {}
        self.layouts: dict[UUID, TrackLayout] = {}
        self.hidden_blocks = 0
        self.drawn_dots: list = []

    def reset(self) -> None:
        self.manual_offsets.clear()
        self._auto_choice.clear()
        self.layouts.clear()
        self.drawn_dots = []

    # ------------------------------------------------------------------
    # Hit testing (screen coordinates of the last frame)
    # ------------------------------------------------------------------

    def symbol_at(self, px: float, py: float) -> UUID | None:
        best, best_d = None, max(SYMBOL_HIT_RADIUS, self.symbol_px * 0.75) + 1
        for layout in self.layouts.values():
            d = math.hypot(layout.pos[0] - px, layout.pos[1] - py)
            if d < best_d:
                best, best_d = layout.aircraft_id, d
        return best

    def block_at(self, px: float, py: float) -> UUID | None:
        for layout in self.layouts.values():
            if layout.block_rect is not None and layout.block_rect.collidepoint(px, py):
                return layout.aircraft_id
        return None

    def set_manual_offset(self, aircraft_id: UUID, rect_topleft, symbol_pos) -> None:
        self.manual_offsets[aircraft_id] = (
            int(rect_topleft[0] - symbol_pos[0]),
            int(rect_topleft[1] - symbol_pos[1]),
        )

    def clear_manual_offset(self, aircraft_id: UUID) -> None:
        self.manual_offsets.pop(aircraft_id, None)

    # ------------------------------------------------------------------

    def _block_lines(self, app, aircraft, info) -> list[str]:
        state = app.seen(aircraft) or aircraft.state
        location = state.location
        name = aircraft.callsign + (f" x{aircraft.formation_size}" if aircraft.formation_size > 1 else "")
        trend = "^" if state.vertical_speed > 100 else "v" if state.vertical_speed < -100 else " "
        cfl = state.target_altitude
        cfl_txt = fmt_fl(cfl) if cfl is not None and abs(cfl - location.altitude) >= 100 else ""
        line2 = f"{fmt_fl(location.altitude)}{trend}{cfl_txt} {int(round(state.ground_speed / 10.0)):02d}"
        line3 = ""
        if info is not None and info.sortie_kind == "TRANSIT":
            dest = app.operations.airspace.bases.get(info.destination_base or "")
            line3 = f"RTB {dest.icao if dest else '?'}"
            if info.offered_to and info.owner == app.position:
                nxt = info.offered_to
                line3 += " >" + ("APP" if nxt.startswith("APP-") else nxt.replace("WAO", "W"))
        elif info is not None and info.assigned_moa:
            line3 = info.assigned_moa.replace("MOA ", "M")
            if info.assigned_moa != info.planned_moa:
                line3 += "*"
            if aircraft.nav_mode is NavMode.HOLD:
                line3 += " HLD"
            if info.offered_to and info.owner == app.position:
                line3 += " >AREA" if info.sortie_kind == "TEST" else " >WC"
        else:
            destination = aircraft.metadata.get("destination")
            if destination:
                line3 = destination + ("" if aircraft.metadata.get("route_plausible", True) else "?")
            elif aircraft.aircraft_type:
                line3 = aircraft.aircraft_type
        if info is not None and info.commit_target:
            line3 = (line3 + " " if line3 else "") + f"CMT>{info.commit_target}"
        return [name, line2] + ([line3] if line3 else [])

    def _candidates(self, pos, size, distance: int) -> list[pygame.Rect]:
        x, y = pos
        w, h = size
        d = distance
        offsets = [
            (d, -h - d // 2),        # NE
            (d, d // 2),             # SE
            (-w - d, -h - d // 2),   # NW
            (-w - d, d // 2),        # SW
            (d + 2, -h // 2),        # E
            (-w - d - 2, -h // 2),   # W
            (-w // 2, -h - d - 4),   # N
            (-w // 2, d + 4),        # S
        ]
        return [pygame.Rect(int(x + ox), int(y + oy), w, h) for ox, oy in offsets]

    def layout(self, app, placer: LabelPlacer, minutes: float, trails=None, history_s: float = 0.0) -> None:
        """
        Place symbols and data blocks. A data block goes where it covers
        neither another block nor a symbol; among the free places, those
        clear of the track's own speed vector and history come first.
        """
        view = app.view
        operations = app.operations
        world = app.engine.world
        conflicts = app.engine.last_conflicts
        predictions = app.engine.last_predictions
        alert_ids = {p.first_aircraft_id for p in predictions} | {p.second_aircraft_id for p in predictions}
        los_ids = {c.first_aircraft_id for c in conflicts} | {c.second_aircraft_id for c in conflicts}
        show_blocks = view.range_nm <= 600

        entries = []
        for aircraft in world.aircraft():
            state = app.seen(aircraft)        # radar picture, not the truth
            if state is None:
                continue
            location = state.location
            sx, sy = view.to_screen(location.latitude, location.longitude)
            if not view.contains_screen(sx, sy):
                continue
            if operations is None:
                code = "F" if aircraft.category is AircraftCategory.MILITARY else "T"
            else:
                info = operations.track_info(aircraft)
                code = info.identity if info is not None else "U"   # a flight the core does not know
            ident = identity(code)
            length_nm = state.ground_speed * minutes / 60.0
            heading = math.radians(state.heading)
            x, y = view.project(location.latitude, location.longitude)
            vector_end = view.nm_to_screen(
                x + length_nm * math.sin(heading), y + length_nm * math.cos(heading)
            )
            ring = theme.LOS if aircraft.id in los_ids else theme.ALERT if aircraft.id in alert_ids else None
            history_end = None
            if trails is not None and history_s > 0:
                shown = history_window(trails.get(aircraft.id, ()), app.engine.time, history_s)
                if shown:
                    history_end = view.nm_to_screen(shown[-1].x, shown[-1].y)
            entries.append(TrackLayout(
                aircraft_id=aircraft.id,
                pos=(sx, sy),
                vector_end=vector_end,
                symbol=ident.code,
                symbol_color=ident.color,
                block_color=app._track_color(aircraft, info),
                lines=self._block_lines(app, aircraft, info),
                block_rect=None,
                ring=ring,
                selected=aircraft.id == app.selected_id,
                history_end=history_end,
            ))

        # Symbols reserve their space first.
        half = self.symbol_px // 2 + 1
        for entry in entries:
            placer.reserve(pygame.Rect(int(entry.pos[0]) - half, int(entry.pos[1]) - half, 2 * half, 2 * half))

        def priority(entry):
            info_owner = operations.handoff.owner(entry.aircraft_id) if operations else None
            return (
                0 if entry.selected else 1,
                0 if entry.ring is not None else 1,
                0 if entry.aircraft_id in self.manual_offsets else 1,
                0 if info_owner == app.position else 1,
            )

        self.hidden_blocks = 0
        gap = max(GAP, self.symbol_px // 2 + 3)
        line_h = self.font_small.get_linesize()
        for entry in sorted(entries, key=priority):
            if not show_blocks and not entry.selected:
                continue
            width = max(self.font_small.size(line)[0] for line in entry.lines) + 4
            height = line_h * len(entry.lines) + 2
            manual = self.manual_offsets.get(entry.aircraft_id)
            if manual is not None:
                rect = pygame.Rect(int(entry.pos[0] + manual[0]), int(entry.pos[1] + manual[1]), width, height)
                placer.reserve(rect)
                entry.block_rect = rect
                continue
            candidates = self._candidates(entry.pos, (width, height), gap) + self._candidates(
                entry.pos, (width, height), gap * 4
            )
            previous = self._auto_choice.get(entry.aircraft_id)
            # keep the last place (no jumping), but not over the track's own vector / history
            order = sorted(
                range(len(candidates)),
                key=lambda i: (entry.covers_own_lines(candidates[i]), i != previous, i),
            )
            chosen = next((i for i in order if placer.free(candidates[i])), None)
            if chosen is None:
                # fall back to the callsign alone
                short = pygame.Rect(0, 0, self.font_small.size(entry.lines[0])[0] + 4, line_h + 2)
                small = self._candidates(entry.pos, short.size, gap)
                index = placer.first_free(small)
                if index is None:
                    self.hidden_blocks += 1
                    continue
                entry.lines = entry.lines[:1]
                entry.block_rect = small[index]
                placer.reserve(small[index])
                continue
            self._auto_choice[entry.aircraft_id] = chosen
            entry.block_rect = candidates[chosen]
            placer.reserve(candidates[chosen])

        self.layouts = {entry.aircraft_id: entry for entry in entries}

    # ------------------------------------------------------------------

    def draw(self, app) -> None:
        screen = app.screen
        for entry in self.layouts.values():
            sx, sy = entry.pos
            if math.hypot(entry.vector_end[0] - sx, entry.vector_end[1] - sy) >= 1.0:
                pygame.draw.line(screen, entry.symbol_color, (sx, sy), entry.vector_end, 1)

        ring_r = max(9, int(self.symbol_px * 0.75))
        box = self.symbol_px + 5
        for entry in self.layouts.values():
            sx, sy = entry.pos
            if entry.ring is not None:
                pygame.draw.circle(screen, entry.ring, (int(sx), int(sy)), ring_r, 1)
            if entry.selected:
                pygame.draw.rect(screen, theme.SELECT, pygame.Rect(int(sx) - box // 2, int(sy) - box // 2, box, box), 1)
            # dark halo so the letter stands out over chart lines and labels
            halo = self.font_symbol.render(entry.symbol, True, HALO)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                screen.blit(halo, halo.get_rect(center=(int(sx) + dx, int(sy) + dy)))
            surface = self.font_symbol.render(entry.symbol, True, entry.symbol_color)
            screen.blit(surface, surface.get_rect(center=(int(sx), int(sy))))

            rect = entry.block_rect
            if rect is None:
                continue
            color = entry.block_color
            # leader line to the nearest point of the block
            nx = min(max(sx, rect.left), rect.right)
            ny = min(max(sy, rect.top), rect.bottom)
            clear = max(7, self.symbol_px * 0.6)
            if math.hypot(nx - sx, ny - sy) > clear:
                angle = math.atan2(ny - sy, nx - sx)
                start = (sx + math.cos(angle) * clear, sy + math.sin(angle) * clear)
                pygame.draw.line(screen, color, start, (nx, ny), 1)
            y = rect.y + 1
            for line in entry.lines:
                screen.blit(self.font_small.render(line, True, color), (rect.x + 2, y))
                y += self.font_small.get_linesize()

    def draw_trails(self, app, trails, seconds: float = 40.0, radius: int = 2) -> None:
        """
        Track history: the plots of the last `seconds` as dots in the
        track's colour, fading with age. Remembers where each dot was
        drawn (dot_at) for Shift+click.
        """

        self.drawn_dots = []
        if seconds <= 0:
            return
        world = app.engine.world
        background = theme.RADAR_BG
        now = app.engine.time
        rect = app.view.rect
        for aircraft_id, trail in trails.items():
            if world.get_entity(aircraft_id) is None:
                continue
            layout = self.layouts.get(aircraft_id)
            base = layout.symbol_color if layout is not None else theme.TEXT_DIM
            for dot in history_window(trail, now, seconds):
                age = max(0.0, now - dot.time)
                fade = 1.0 - 0.6 * min(1.0, age / seconds)
                color = tuple(int(c * fade + b * (1.0 - fade)) for c, b in zip(base, background))
                px, py = app.view.nm_to_screen(dot.x, dot.y)
                if not rect.collidepoint(px, py):
                    continue
                if radius <= 1:
                    app.screen.fill(color, pygame.Rect(int(px) - 1, int(py) - 1, 2, 2))
                else:
                    pygame.draw.circle(app.screen, color, (int(px), int(py)), radius)
                self.drawn_dots.append((px, py, aircraft_id, dot))

    def dot_at(self, px: float, py: float):
        """(aircraft id, HistoryDot) of the drawn history dot nearest to a point."""
        best, best_d = None, DOT_HIT_RADIUS + 0.5
        for x, y, aircraft_id, dot in getattr(self, "drawn_dots", ()):
            d = math.hypot(x - px, y - py)
            if d < best_d:
                best, best_d = (aircraft_id, dot), d
        return best

    def draw_commit_lines(self, app) -> None:
        """Dashed line from each committed asset to its target."""
        operations = app.operations
        if operations is None:
            return
        for asset, target in operations.commits.items():
            a = self.layouts.get(asset)
            b = self.layouts.get(target)
            if a is None or b is None:
                continue
            (x0, y0), (x1, y1) = a.pos, b.pos
            length = max(1.0, math.hypot(x1 - x0, y1 - y0))
            steps = int(length // 8)
            for i in range(0, steps, 2):
                t0, t1 = i / steps, min(1.0, (i + 1) / steps)
                pygame.draw.line(app.screen, theme.COMMIT,
                                 (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0),
                                 (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1), 1)

    def draw_alert_lines(self, app) -> None:
        world = app.engine.world
        for items, color in ((app.engine.last_predictions, theme.ALERT), (app.engine.last_conflicts, theme.LOS)):
            for item in items:
                a = self.layouts.get(item.first_aircraft_id)
                b = self.layouts.get(item.second_aircraft_id)
                if a is None or b is None:
                    continue
                pygame.draw.line(app.screen, color, a.pos, b.pos, 1)
