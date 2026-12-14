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

Everything comes from the core's bus messages (console.picture, phase
0-4b): a symbol is a system track (key: its track number), the block
and the identity come from its flight's strip (by the track's callsign).
A track whose speed is not estimated yet shows no vector and "--" for
its speed. The ground truth (loss of separation) is drawn only by the
instructor overlay (draw_truth_lines).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import pygame

from bus import v1
from knowledge.identity import identity
from ui import theme
from ui.labels import LabelPlacer

SYMBOL_HIT_RADIUS = 9
GAP = 8
HALO = (4, 8, 12)


DOT_HIT_RADIUS = 6


@dataclass(frozen=True, slots=True)
class PlotRef:
    """Where a history dot came from: the radar site of the track's plot, seen from that site."""
    site: str | None
    range_nm: float | None
    bearing_deg: float | None
    altitude_ft: float


@dataclass(frozen=True, slots=True)
class HistoryDot:
    """A past position of a track at one of its plots (scope coordinates in NM)."""
    time: float
    x: float
    y: float
    plot: Any = None     # PlotRef (site, range, bearing, altitude)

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


def flight_name(track, strip) -> str:
    """Name of a track on the scope: its flight's callsign (formation size), else its track number."""
    if strip is not None:
        return strip.callsign + (f" x{strip.formation_size}" if strip.formation_size > 1 else "")
    return track.callsign or f"#{track.track_number}"


@dataclass
class TrackLayout:
    track_number: int
    callsign: str        # correlated flight ("" uncorrelated)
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
    owner: str = ""                                    # hand-off owner of the flight (its strip)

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
        # keys: system track numbers
        self.manual_offsets: dict[int, tuple[int, int]] = {}
        self._auto_choice: dict[int, int] = {}
        self.layouts: dict[int, TrackLayout] = {}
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

    def symbol_at(self, px: float, py: float) -> int | None:
        best, best_d = None, max(SYMBOL_HIT_RADIUS, self.symbol_px * 0.75) + 1
        for layout in self.layouts.values():
            d = math.hypot(layout.pos[0] - px, layout.pos[1] - py)
            if d < best_d:
                best, best_d = layout.track_number, d
        return best

    def block_at(self, px: float, py: float) -> int | None:
        for layout in self.layouts.values():
            if layout.block_rect is not None and layout.block_rect.collidepoint(px, py):
                return layout.track_number
        return None

    def layout_of(self, callsign: str | None) -> TrackLayout | None:
        """The drawn track of a flight."""
        if not callsign:
            return None
        return next((layout for layout in self.layouts.values() if layout.callsign == callsign), None)

    def set_manual_offset(self, track_number: int, rect_topleft, symbol_pos) -> None:
        self.manual_offsets[track_number] = (
            int(rect_topleft[0] - symbol_pos[0]),
            int(rect_topleft[1] - symbol_pos[1]),
        )

    def clear_manual_offset(self, track_number: int) -> None:
        self.manual_offsets.pop(track_number, None)

    # ------------------------------------------------------------------

    def _block_lines(self, app, track, strip) -> list[str]:
        trend = "^" if track.vertical_speed_fpm > 100 else "v" if track.vertical_speed_fpm < -100 else " "
        cfl = strip.cleared.altitude_ft if strip is not None else None
        cfl_txt = fmt_fl(cfl) if cfl is not None and abs(cfl - track.altitude_ft) >= 100 else ""
        speed = f"{int(round(track.ground_speed_kt / 10.0)):02d}" if track.velocity_known else "--"
        line2 = f"{fmt_fl(track.altitude_ft)}{trend}{cfl_txt} {speed}"
        line3 = ""
        offered_out = strip is not None and strip.offered_to and strip.owner == app.position
        if strip is None:
            pass
        elif strip.kind == v1.FlightKind.KIND_TRANSIT:
            line3 = f"RTB {strip.destination or '?'}"
            if offered_out:
                nxt = strip.offered_to
                line3 += " >" + ("APP" if nxt.startswith("APP-") else nxt.replace("WAO", "W"))
        elif strip.kind != v1.FlightKind.KIND_CIVIL and strip.assigned_moa:
            line3 = strip.assigned_moa.replace("MOA ", "M")
            if strip.assigned_moa != strip.planned_moa:
                line3 += "*"
            if strip.nav_mode == v1.NavMode.NAV_HOLD:
                line3 += " HLD"
            if offered_out:
                line3 += " >AREA" if strip.kind == v1.FlightKind.KIND_TEST else " >WC"
        elif strip.destination:
            line3 = strip.destination
        elif strip.aircraft_type:
            line3 = strip.aircraft_type
        if strip is not None and strip.commit_target:
            line3 = (line3 + " " if line3 else "") + f"CMT>{strip.commit_target}"
        return [flight_name(track, strip), line2] + ([line3] if line3 else [])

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
        picture = app.picture
        alerted = {name for alert in picture.alerts.values() for name in (alert.first, alert.second)}
        show_blocks = view.range_nm <= 600

        entries = []
        for track in picture.tracks.values():
            sx, sy = view.to_screen(track.latitude, track.longitude)
            if not view.contains_screen(sx, sy):
                continue
            strip = picture.strip_of(track.callsign) if track.callsign else None
            ident = identity(strip.identity if strip is not None else "U")   # no flight data: unknown
            x, y = view.project(track.latitude, track.longitude)
            if track.velocity_known:
                length_nm = track.ground_speed_kt * minutes / 60.0
                heading = math.radians(track.heading_deg)
                vector_end = view.nm_to_screen(
                    x + length_nm * math.sin(heading), y + length_nm * math.cos(heading)
                )
            else:
                vector_end = (sx, sy)       # speed not estimated yet: no vector
            ring = theme.ALERT if track.callsign and track.callsign in alerted else None
            history_end = None
            if trails is not None and history_s > 0:
                shown = history_window(trails.get(track.track_number, ()), picture.time_s, history_s)
                if shown:
                    history_end = view.nm_to_screen(shown[-1].x, shown[-1].y)
            entries.append(TrackLayout(
                track_number=track.track_number,
                callsign=track.callsign,
                pos=(sx, sy),
                vector_end=vector_end,
                symbol=ident.code,
                symbol_color=ident.color,
                block_color=app._track_color(strip),
                lines=self._block_lines(app, track, strip),
                block_rect=None,
                ring=ring,
                selected=bool(track.callsign) and track.callsign == app.selected,
                history_end=history_end,
                owner=strip.owner if strip is not None else "",
            ))

        # Symbols reserve their space first.
        half = self.symbol_px // 2 + 1
        for entry in entries:
            placer.reserve(pygame.Rect(int(entry.pos[0]) - half, int(entry.pos[1]) - half, 2 * half, 2 * half))

        def priority(entry):
            return (
                0 if entry.selected else 1,
                0 if entry.ring is not None else 1,
                0 if entry.track_number in self.manual_offsets else 1,
                0 if entry.owner and entry.owner == app.position else 1,
            )

        self.hidden_blocks = 0
        gap = max(GAP, self.symbol_px // 2 + 3)
        line_h = self.font_small.get_linesize()
        for entry in sorted(entries, key=priority):
            if not show_blocks and not entry.selected:
                continue
            width = max(self.font_small.size(line)[0] for line in entry.lines) + 4
            height = line_h * len(entry.lines) + 2
            manual = self.manual_offsets.get(entry.track_number)
            if manual is not None:
                rect = pygame.Rect(int(entry.pos[0] + manual[0]), int(entry.pos[1] + manual[1]), width, height)
                placer.reserve(rect)
                entry.block_rect = rect
                continue
            candidates = self._candidates(entry.pos, (width, height), gap) + self._candidates(
                entry.pos, (width, height), gap * 4
            )
            previous = self._auto_choice.get(entry.track_number)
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
            self._auto_choice[entry.track_number] = chosen
            entry.block_rect = candidates[chosen]
            placer.reserve(candidates[chosen])

        self.layouts = {entry.track_number: entry for entry in entries}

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
        tracks = app.picture.tracks
        background = theme.RADAR_BG
        now = app.picture.time_s
        rect = app.view.rect
        for track_number, trail in trails.items():
            if track_number not in tracks:
                continue
            layout = self.layouts.get(track_number)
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
                self.drawn_dots.append((px, py, track_number, dot))

    def dot_at(self, px: float, py: float):
        """(track number, HistoryDot) of the drawn history dot nearest to a point."""
        best, best_d = None, DOT_HIT_RADIUS + 0.5
        for x, y, track_number, dot in getattr(self, "drawn_dots", ()):
            d = math.hypot(x - px, y - py)
            if d < best_d:
                best, best_d = (track_number, dot), d
        return best

    def draw_commit_lines(self, app) -> None:
        """Dashed line from each committed asset to its target (the asset's strip)."""
        for strip in app.picture.strips.values():
            if not strip.commit_target:
                continue
            a = self.layout_of(strip.callsign)
            b = self.layout_of(strip.commit_target)
            if a is None or b is None:
                continue
            _dashed(app.screen, theme.COMMIT, a.pos, b.pos)

    def draw_alert_lines(self, app) -> None:
        """A line between the two tracks of each STCA alert of the core."""
        for alert in app.picture.alerts.values():
            a = self.layout_of(alert.first)
            b = self.layout_of(alert.second)
            if a is None or b is None:
                continue
            pygame.draw.line(app.screen, theme.ALERT, a.pos, b.pos, 1)

    def draw_truth_lines(self, app, pairs) -> None:
        """
        Instructor overlay: loss of separation in the ground truth,
        `pairs` of callsigns, as a line and a ring on both tracks.
        """
        ring_r = max(9, int(self.symbol_px * 0.75)) + 3
        for first, second in pairs:
            a = self.layout_of(first)
            b = self.layout_of(second)
            for layout in (a, b):
                if layout is not None:
                    pygame.draw.circle(app.screen, theme.LOS, (int(layout.pos[0]), int(layout.pos[1])), ring_r, 1)
            if a is not None and b is not None:
                pygame.draw.line(app.screen, theme.LOS, a.pos, b.pos, 1)


def _dashed(screen, color, start, end, dash_px: int = 8) -> None:
    (x0, y0), (x1, y1) = start, end
    length = max(1.0, math.hypot(x1 - x0, y1 - y0))
    steps = int(length // dash_px)
    for i in range(0, steps, 2):
        t0, t1 = i / steps, min(1.0, (i + 1) / steps)
        pygame.draw.line(screen, color,
                         (x0 + (x1 - x0) * t0, y0 + (y1 - y0) * t0),
                         (x0 + (x1 - x0) * t1, y0 + (y1 - y0) * t1), 1)
