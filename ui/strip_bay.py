"""
Strip bay: flight-plan strips of the trainee WAO (left) and the MOA
timeline (right), docked under the scope. Toggle with B / STRIPS.

Strip:  CDCM(I / A / ? pending)  CALLSIGN xN  TYPE  BASE  T/O  PLAN>ASGN  ETA  END  PHASE  WAIT
Phases: SCHED  DEP (base departure)  PREV (another WAO, transit)
        OFFER (hand-off offered to the WAO)  WAO  HOLD  >WC (offered to
        the weapons controller / test area)  >NEXT (transit offered to
        the next WAO / approach)  WC (mission in the MOA)  HO (handed on)
Timeline: per MOA of the board, 10 min back to 110 min ahead;
        purple = in the MOA (dim: other unit), amber = reported
        overrun, green = own sortie planned (outline) / airborne
        (filled), red edge = planned entry before the MOA is free.

Drawn from the bus only (phase 0-4b3): the day plan, the strips, the MOA
board and the system tracks kept in the console picture
(console.day_plan), with the static airspace.
"""

from __future__ import annotations

import pygame

from console.day_plan import build_day_plan
from ui import theme

BAY_H = 236
ROW_H = 19
STRIP_W = 560
PAST_S = 600.0
AHEAD_S = 6600.0

PHASE_COLORS = {
    "SCHED": theme.TEXT_DIM,
    "DEP": theme.DEPARTURE,
    "OFFER": theme.PENDING,
    "WAO": theme.OWN,
    "HOLD": theme.ALERT,
    ">WC": theme.OFFERED_OUT,
    ">NEXT": theme.OFFERED_OUT,
    "PREV": theme.TEXT_DIM,
    "WC": theme.WEAPONS,
    "HO": theme.TEXT_DIM,
    "DONE": theme.TEXT_DIM,
}
OTHER_UNIT = (110, 80, 130)


class StripBay:
    def __init__(self, app) -> None:
        self.app = app
        self.enabled = True
        self.scroll = 0
        self.rect = pygame.Rect(0, 0, 0, 0)
        self._hits: list[tuple[pygame.Rect, bool, str]] = []   # (box, airborne, callsign)
        self._view = None
        self._view_time = None

    @property
    def visible(self) -> bool:
        app = self.app
        airspace = getattr(app, "airspace", None)
        picture = getattr(app, "picture", None)
        return (
            self.enabled and airspace is not None and picture is not None
            and picture.trainee_position in airspace.wao_positions
        )

    def toggle(self) -> None:
        self.enabled = not self.enabled

    def view(self):
        picture = self.app.picture
        now = (picture.tick, picture.time_s)
        if self._view is None or self._view_time != now:
            self._view = build_day_plan(picture, self.app.airspace)
            self._view_time = now
        return self._view

    def invalidate(self) -> None:
        self._view = None
        self.scroll = 0

    # ------------------------------------------------------------------

    def contains(self, pos) -> bool:
        return self.visible and self.rect.collidepoint(pos)

    def wheel(self, pos, dy: int) -> None:
        if pos[0] < self.rect.x + STRIP_W:
            self.scroll = max(0, self.scroll - dy)

    def click(self, pos) -> None:
        for rect, airborne, callsign in self._hits:
            if rect.collidepoint(pos):
                app = self.app
                app.selected = callsign if airborne else None
                app.selected_base = None
                app.input_mode = None
                app.show_reassign = False
                if not airborne:
                    app.flash(f"{callsign}: not airborne yet")
                return

    # ------------------------------------------------------------------

    def draw(self, rect: pygame.Rect) -> None:
        self.rect = rect
        self._hits = []
        app, screen = self.app, self.app.screen
        screen.fill(theme.PANEL_BG, rect)
        pygame.draw.line(screen, theme.PANEL_BORDER, rect.topleft, rect.topright)
        view = self.view()
        strip_w = min(STRIP_W, rect.width // 2)
        self._draw_strips(pygame.Rect(rect.x, rect.y, strip_w, rect.height), view)
        pygame.draw.line(screen, theme.PANEL_BORDER, (rect.x + strip_w, rect.y), (rect.x + strip_w, rect.bottom))
        self._draw_timeline(pygame.Rect(rect.x + strip_w + 1, rect.y, rect.width - strip_w - 1, rect.height), view)

    def _draw_strips(self, rect: pygame.Rect, view) -> None:
        app, screen = self.app, self.app.screen
        font = app.font_small
        x, y = rect.x + 8, rect.y + 5
        strips = view.strips
        airborne = sum(1 for s in strips if s.phase not in ("SCHED", "WC", "HO"))
        app._text(
            f"FLIGHT STRIPS {app.position}  airborne {airborne}  sched {sum(1 for s in strips if s.phase == 'SCHED')}"
            f"  in MOA {sum(1 for s in strips if s.phase == 'WC')}",
            (x, y), theme.TEXT_DIM, font,
        )
        y += 16
        app._text("  CALLSIGN    TYPE BASE  T/O   MOA        ETA   END   PHASE  WAIT", (x, y), theme.TEXT_DIM, font)
        y += 15
        rows = max(1, (rect.bottom - y - 4) // ROW_H)
        self.scroll = min(self.scroll, max(0, len(strips) - rows))
        clock = app.sim_clock
        for strip in strips[self.scroll:self.scroll + rows]:
            color = PHASE_COLORS.get(strip.phase, theme.TEXT)
            box = pygame.Rect(rect.x + 4, y, rect.width - 8, ROW_H - 2)
            selected = strip.airborne and strip.callsign == app.selected
            pygame.draw.rect(screen, (24, 32, 42), box)
            pygame.draw.rect(screen, color, (box.x, box.y, 4, box.height))
            if selected:
                pygame.draw.rect(screen, theme.SELECT, box, 1)
            name = f"{strip.callsign}" + (f" x{strip.formation_size}" if strip.formation_size > 1 else "")
            moa = strip.assigned_moa.replace("MOA ", "M")
            if strip.kind == "TRANSIT":
                moa = f"RTB {strip.destination_icao or '?'}"
            elif strip.kind == "TEST":
                moa = f"{moa} TEST"
            if strip.reassigned:
                moa = f"{strip.planned_moa.replace('MOA ', 'M')}>{moa}*"
            eta = clock(strip.eta)[:5] if strip.eta is not None else "  -  "
            end = clock(strip.end_time)[:5] if strip.end_time is not None else "  -  "
            tko = clock(strip.takeoff_time)[:5] if strip.takeoff_time >= 0 else "  -  "
            wait = f"{strip.expected_wait_s / 60:.0f}m" if strip.expected_wait_s > 30 else ""
            mark = strip.mark
            text = (
                f"{mark} {name:<11.11} {strip.aircraft_type:<4} {strip.base_icao or strip.base_id[:4]:<4}  {tko} "
                f" {moa:<10} {eta} {end} {strip.phase:<5}"
            )
            app._text(text, (box.x + 4, box.y + 2), color, font)
            if wait:
                advice = strip.advice
                wcolor = theme.LOS if advice == "REASSIGN?" else theme.ALERT
                app._text(f"{wait} {advice or ''}", (box.x + 446, box.y + 2), wcolor, font)
            if strip.extended and strip.phase == "WC":
                app._text("EXT", (box.x + 446, box.y + 2), theme.ALERT, font)
            self._hits.append((box, strip.airborne, strip.callsign))
            y += ROW_H
        if len(strips) > rows:
            app._text(f"{self.scroll + 1}-{min(len(strips), self.scroll + rows)}/{len(strips)} (wheel)",
                      (rect.right - 8, rect.y + 5), theme.TEXT_DIM, font, "topright")

    def _draw_timeline(self, rect: pygame.Rect, view) -> None:
        app, screen = self.app, self.app.screen
        font, tiny = app.font_small, app.font_tiny
        now = view.now
        label_w = 64
        x0 = rect.x + label_w
        x1 = rect.right - 10
        t0, t1 = now - PAST_S, now + AHEAD_S

        def tx(t: float) -> float:
            return x0 + (t - t0) / (t1 - t0) * (x1 - x0)

        app._text("MOA TIMELINE", (rect.x + 8, rect.y + 5), theme.TEXT_DIM, font)
        axis_y = rect.y + 22
        # ticks every 15 min on the local clock (or T+)
        session = app.picture.session
        offset = session.start_clock_s if session is not None else 0.0
        first = (int((t0 + offset) // 900) + 1) * 900 - offset
        t = first
        moas = list(view.timeline)
        rows_top = axis_y + 14
        row_h = max(12, min(20, (rect.bottom - rows_top - 4) // max(1, len(moas))))
        rows_bottom = rows_top + row_h * len(moas)
        while t < t1:
            px = tx(t)
            major = int(round(t + offset)) % 3600 == 0
            pygame.draw.line(screen, theme.PANEL_BORDER if major else (30, 40, 52), (px, axis_y + 12), (px, rows_bottom))
            if int(round(t + offset)) % 1800 == 0:
                app._text(app.sim_clock(t)[:5], (px, axis_y), theme.TEXT_DIM, tiny, "midtop")
            t += 900
        for i, moa_id in enumerate(moas):
            y = rows_top + i * row_h
            status = app.picture.moas.get(moa_id)
            if status is None:
                label_color = theme.MOA_FREE
            else:
                label_color = theme.MOA_BUSY if status.occupant else (
                    theme.MOA_RESERVED if status.reserved_by else theme.MOA_FREE)
            app._text(moa_id.replace("MOA ", "MOA"), (rect.x + 8, y + 1), label_color, font)
            pygame.draw.line(screen, (28, 36, 46), (x0, y + row_h - 1), (x1, y + row_h - 1))
            for bar in view.timeline[moa_id]:
                start = t0 if bar.start is None else max(t0, bar.start)
                end = t1 if bar.end is None else min(t1, bar.end)
                if end <= t0 or start >= t1 or end <= start:
                    continue
                box = pygame.Rect(int(tx(start)), y + 2, max(2, int(tx(end) - tx(start))), row_h - 5)
                if bar.kind == "OCCUPIED":
                    pygame.draw.rect(screen, theme.WEAPONS if bar.own else OTHER_UNIT, box)
                    if bar.overrun_from is not None and bar.overrun_from < end:
                        ext = pygame.Rect(int(tx(max(start, bar.overrun_from))), box.y, 0, box.height)
                        ext.width = box.right - ext.x
                        pygame.draw.rect(screen, theme.ALERT, ext)
                    text_color = theme.BACKGROUND
                elif bar.kind == "OWN_AIRBORNE":
                    pygame.draw.rect(screen, theme.OWN, box)
                    text_color = theme.BACKGROUND
                else:
                    pygame.draw.rect(screen, theme.OWN, box, 1)
                    text_color = theme.OWN
                if bar.conflict:
                    pygame.draw.rect(screen, theme.LOS, (box.x, box.y, 3, box.height))
                if bar.airborne and bar.callsign == app.selected:
                    pygame.draw.rect(screen, theme.SELECT, box.inflate(2, 2), 1)
                label = bar.callsign
                if tiny.size(label)[0] + 6 <= box.width:
                    app._text(label, (box.x + 4, box.centery), text_color, tiny, "midleft")
                self._hits.append((box, bar.airborne, bar.callsign))
        pygame.draw.line(screen, theme.LOS, (tx(now), axis_y + 10), (tx(now), rows_bottom), 1)
