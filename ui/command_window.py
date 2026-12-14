"""
Command window: the selected track's state and the controller's
command entry in one window on the scope.

    select a track, press C (or H / A / S to start on that field)

    TALON A x2  F15K  [I]                         x
    OWNER WAO6  FUEL 93m  M13W 6NM ETA 0:43  CDCM I
    RADAR 0s +-0.08NM
             NOW     CLR      NEW
    HDG      293     292    [270L ]
    ALT      FL255   FL255  [200  ]
    SPD      M.88    CRZ    [M.85 ]
    TURN LEFT HEADING 270, DESCEND AND MAINTAIN FL200 ...
    [SEND Enter] [CLR] [PICK] [CRZ] INTENT AUTO
    ACCEPT  DCT MOA  HOLD  REASSIGN  HO WC  RESUME
    CDCM I  CDCM A  COMMIT

NOW is the radar track, CLR the cleared value (flight data), NEW the
entry. Tab / Up / Down (or H / A / S) move between the fields, the
mouse wheel on a field steps it, Enter sends every filled field as
one transmission, Esc clears the entries (a second Esc closes).
Only the controlling position can enter H / A / S; the window is
read-only for other tracks.

Entry formats: HDG 270, 270L, R090   ALT 250 (FL) or 14000 (ft)
SPD M.85 / 85 (Mach) or 450 (kt), CRZ = resume cruise.
"""

from __future__ import annotations

import pygame

from knowledge.atmosphere import kt_to_mach, mach_to_kt
from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.location import Location
from ui import theme

FIELDS = ("HDG", "ALT", "SPD")
ALLOWED = {
    "HDG": set("0123456789LR"),
    "ALT": set("0123456789F"),
    "SPD": set("0123456789M.CRZ"),
}
JUMP = {pygame.K_h: 0, pygame.K_a: 1, pygame.K_s: 2}
INTENTS = (None, "SEPARATION", "TRANSIT", "HOLD_FOR_MOA", "VECTOR")
INTENT_LABEL = {None: "AUTO", "SEPARATION": "SEP", "TRANSIT": "TRANSIT", "HOLD_FOR_MOA": "HOLD", "VECTOR": "OTHER"}

W = 430
ROW = 18


def _fl(altitude):
    if altitude is None:
        return "---"
    return f"FL{int(round(altitude / 100.0)):03d}"


class CommandWindow:
    def __init__(self, app) -> None:
        self.app = app
        self.visible = False
        self.aircraft_id = None
        self.values = {f: "" for f in FIELDS}
        self.focus = 0
        self.intent = None
        self.picking = False
        self.pos: tuple[int, int] | None = None
        self.rect: pygame.Rect | None = None
        self.field_rects: dict[str, pygame.Rect] = {}
        self._drag = None

    # -- open / close -----------------------------------------------------

    def open(self, focus: int = 0) -> None:
        aircraft = self.app._selected()
        if aircraft is None:
            self.app.flash("select a track first")
            return
        if aircraft.id != self.aircraft_id or not self.visible:
            self._bind(aircraft)
            self.pos = None
        self.visible = True
        self.focus = focus

    def close(self) -> None:
        self.visible = False
        self.picking = False

    def _bind(self, aircraft) -> None:
        self.aircraft_id = aircraft.id if aircraft is not None else None
        self.values = {f: "" for f in FIELDS}
        self.intent = None
        self.picking = False

    def clear(self) -> None:
        self.values = {f: "" for f in FIELDS}
        self.picking = False

    @property
    def pending(self) -> bool:
        return any(self.values.values())

    def contains(self, pos) -> bool:
        return self.visible and self.rect is not None and self.rect.collidepoint(pos)

    # -- authority --------------------------------------------------------

    def _info(self, aircraft):
        operations = self.app.operations
        return operations.track_info(aircraft) if operations is not None else None

    def can_command(self, aircraft) -> bool:
        if self.app.replay is not None:
            return False
        if self.app.operations is None:
            return True
        info = self._info(aircraft)
        return info is not None and info.owner == self.app.position   # not a flight the core does not know

    # -- composing --------------------------------------------------------

    def composer(self, aircraft):
        """The app's ClearanceComposer loaded with the entries."""
        composer = self.app.clearance
        composer.bind(aircraft)
        composer.clear()
        errors = []
        for name, text in self.values.items():
            text = text.strip().upper()
            if not text:
                continue
            if name == "SPD" and text in ("C", "CR", "CRZ"):
                composer.set_cruise()
                continue
            if name == "ALT" and text.startswith("F"):
                text = text.lstrip("F")
            if name == "HDG":
                digits = text.strip("LR")
                if not digits.isdigit() or not 0 < int(digits) <= 360:
                    errors.append(name)
                    continue
            field = {"HDG": "HDG", "ALT": "FL", "SPD": "SPD"}[name]
            if not composer.apply_text(aircraft, field, text) or not self._in_range(aircraft, composer, name):
                errors.append(name)
        composer.intent = self.intent
        return composer, errors

    @staticmethod
    def _in_range(aircraft, composer, name) -> bool:
        perf = aircraft.performance
        if name == "HDG":
            return composer.heading is not None and 0.0 < composer.heading <= 360.0
        if name == "ALT":
            return composer.altitude is not None and 1000.0 <= composer.altitude <= perf.service_ceiling_ft
        altitude = aircraft.state.location.altitude
        if composer.mach is not None:
            kt = mach_to_kt(composer.mach, altitude)
        else:
            kt = composer.speed_kt
        return kt is not None and perf.min_speed_kt <= kt <= perf.max_speed_kt

    def send(self) -> bool:
        aircraft = self.app._selected()
        if aircraft is None or not self.pending:
            return False
        if not self.can_command(aircraft):
            self.app.flash("no control of this track")
            return False
        composer, errors = self.composer(aircraft)
        if errors:
            self.app.flash(f"check {' / '.join(errors)}")
            return False
        self.app.send_clearance()
        self.clear()
        return True

    # -- input ------------------------------------------------------------

    def handle_key(self, event) -> bool:
        """True when the window used the key."""
        if not self.visible:
            return False
        aircraft = self.app._selected()
        if aircraft is None or aircraft.id != self.aircraft_id:
            self._bind(aircraft)
            if aircraft is None:
                self.close()
                return False
        key = event.key
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.send()
            return True
        if key == pygame.K_ESCAPE:
            if self.picking:
                self.picking = False
            elif self.pending:
                self.clear()
            else:
                self.close()
            return True
        if key == pygame.K_TAB:
            step = -1 if event.mod & pygame.KMOD_SHIFT else 1
            self.focus = (self.focus + step) % len(FIELDS)
            return True
        if key in (pygame.K_UP, pygame.K_DOWN):
            self.focus = (self.focus + (-1 if key == pygame.K_UP else 1)) % len(FIELDS)
            return True
        name = FIELDS[self.focus]
        if key == pygame.K_BACKSPACE:
            self.values[name] = self.values[name][:-1]
            return True
        char = (event.unicode or "").upper()
        if not self.can_command(aircraft):
            return key in JUMP or (char and char in ALLOWED[name])
        if char and char in ALLOWED[name]:
            if len(self.values[name]) < 6:
                self.values[name] += char
            return True
        if key in JUMP:
            self.focus = JUMP[key]
            return True
        return False

    def mouse_down(self, pos, button) -> bool:
        if not self.contains(pos):
            return False
        for index, name in enumerate(FIELDS):
            rect = self.field_rects.get(name)
            if rect is not None and rect.collidepoint(pos):
                self.focus = index
                return True
        if button == 1 and pos[1] < self.rect.y + 20:
            self._drag = (pos[0] - self.rect.x, pos[1] - self.rect.y)
        return True

    def mouse_motion(self, pos) -> bool:
        if self._drag is None:
            return False
        self.pos = (pos[0] - self._drag[0], pos[1] - self._drag[1])
        return True

    def mouse_up(self) -> bool:
        if self._drag is None:
            return False
        self._drag = None
        return True

    def wheel(self, pos, dy: int) -> bool:
        if not self.contains(pos):
            return False
        aircraft = self.app._selected()
        if aircraft is None or not self.can_command(aircraft):
            return True
        for index, name in enumerate(FIELDS):
            rect = self.field_rects.get(name)
            if rect is None or not rect.collidepoint(pos):
                continue
            self.focus = index
            composer, _ = self.composer(aircraft)
            if name == "HDG":
                composer.nudge_heading(aircraft, 5 * dy)
                self.values[name] = f"{int(round(composer.heading)) % 360 or 360:03d}" + (composer.turn or "")
            elif name == "ALT":
                composer.nudge_altitude(aircraft, 1000 * dy)
                self.values[name] = f"{int(round(composer.altitude / 100.0)):03d}"
            else:
                composer.nudge_speed(aircraft, dy)
                if composer.mach is not None:
                    self.values[name] = f"M{composer.mach:.2f}".replace("M0.", "M.")
                elif composer.speed_kt is not None:
                    self.values[name] = f"{composer.speed_kt:.0f}"
            return True
        return True

    def pick_at(self, latitude: float, longitude: float) -> None:
        aircraft = self.app._selected()
        seen = self.app.seen(aircraft) if aircraft is not None else None
        self.picking = False
        if seen is None:
            return
        bearing = initial_bearing_deg(seen.location, Location(latitude, longitude))
        self.values["HDG"] = f"{(round(bearing / 5.0) * 5) % 360 or 360:03d}"
        self.focus = 0

    def toggle_cruise(self) -> None:
        self.values["SPD"] = "" if self.values["SPD"] == "CRZ" else "CRZ"

    def cycle_intent(self) -> None:
        self.intent = INTENTS[(INTENTS.index(self.intent) + 1) % len(INTENTS)]

    # -- drawing ----------------------------------------------------------

    def draw(self) -> None:
        if not self.visible:
            self.rect = None
            return
        app = self.app
        aircraft = app._selected()
        if aircraft is None:
            self.close()
            self.rect = None
            return
        if aircraft.id != self.aircraft_id:
            self._bind(aircraft)
        info = self._info(aircraft)
        seen = app.seen(aircraft)
        own = self.can_command(aircraft)
        font, small = app.font, app.font_small
        lines = self._status_lines(aircraft, info, seen)
        composer, errors = self.composer(aircraft) if own else (None, [])
        rt = composer.phraseology(aircraft) if composer is not None and composer.pending else ""
        rt_lines = self._wrap(rt, small, W - 16)

        height = 26 + ROW * len(lines) + 18 + ROW * 3 + 8 + ROW * len(rt_lines) + 28 + 28 + 28
        view = app.view.rect
        if self.pos is None:
            layout = app.tracks.layout_of(aircraft.callsign)
            sx, sy = layout.pos if layout is not None else (view.centerx, view.centery)
            x = sx + 40 if sx + 40 + W < view.right else sx - 40 - W
            self.pos = (int(x), int(sy - height // 2))
        x = min(max(view.x + 4, self.pos[0]), view.right - W - 4)
        y = min(max(view.y + 4, self.pos[1]), view.bottom - height - 4)
        self.pos = (x, y)
        box = pygame.Rect(x, y, W, height)
        self.rect = box
        screen = app.screen
        pygame.draw.rect(screen, theme.PANEL_BG, box)
        pygame.draw.rect(screen, theme.SELECT if own else theme.PANEL_BORDER, box, 1)

        # title
        name = aircraft.callsign + (f" x{aircraft.formation_size}" if aircraft.formation_size > 1 else "")
        code = info.identity if info is not None else "-"
        title = f"{name}  {aircraft.aircraft_type or '----'}  [{code}]  {aircraft.category.value}"
        app._text(title, (x + 8, y + 5), app._track_color(app.picture.strip_of(aircraft.callsign)), font)
        mode = "COMMAND" if own else ("VIEW (owner " + (info.owner if info and info.owner else "-") + ")")
        app._text(mode, (box.right - 30, y + 6), theme.PENDING if own else theme.TEXT_DIM, small, "topright")
        app._button((box.right - 22, y + 4, 18, 16), "x", self.close)
        ty = y + 26
        for text, color in lines:
            app._text(text, (x + 8, ty), color, small)
            ty += ROW

        # table
        cols = (x + 8, x + 60, x + 140, x + 220)
        app._text("NOW", (cols[1], ty), theme.TEXT_DIM, small)
        app._text("CLR", (cols[2], ty), theme.TEXT_DIM, small)
        app._text("NEW", (cols[3], ty), theme.TEXT_DIM, small)
        ty += 18
        state = aircraft.state
        rows = {
            "HDG": (f"{seen.heading:03.0f}" if seen else "---",
                    "---" if state.target_heading is None else f"{state.target_heading % 360 or 360:03.0f}"
                    + (state.turn_direction or "")),
            "ALT": (_fl(seen.location.altitude) if seen else "---", _fl(state.target_altitude)),
            "SPD": (self._speed(seen) if seen else "---", self._cleared_speed(aircraft)),
        }
        self.field_rects = {}
        for index, field in enumerate(FIELDS):
            now, cleared = rows[field]
            focused = own and index == self.focus
            app._text(field, (cols[0], ty + 2), theme.TEXT_BRIGHT if focused else theme.TEXT, font)
            app._text(now, (cols[1], ty + 2), theme.TEXT, font)
            app._text(cleared, (cols[2], ty + 2), theme.TEXT, font)
            rect = pygame.Rect(cols[3], ty, 110, ROW - 1)
            self.field_rects[field] = rect
            if own:
                bad = field in errors
                pygame.draw.rect(screen, (30, 40, 52), rect, border_radius=3)
                border = theme.LOS if bad else theme.PENDING if (focused or self.values[field]) else theme.PANEL_BORDER
                pygame.draw.rect(screen, border, rect, 1, border_radius=3)
                cursor = "_" if focused and int(pygame.time.get_ticks() / 500) % 2 == 0 else ""
                app._text(self.values[field] + cursor, (rect.x + 6, rect.y + 1),
                          theme.PENDING if self.values[field] else theme.TEXT_DIM, font)
            else:
                app._text("-", (rect.x + 6, rect.y + 1), theme.TEXT_DIM, font)
            ty += ROW
        ty += 8
        for text in rt_lines:
            app._text(text, (x + 8, ty), theme.PENDING, small)
            ty += ROW

        # entry buttons
        bx = x + 8
        for label, action, width, enabled, active in (
            ("SEND Enter", self.send, 90, own and self.pending and not errors, False),
            ("CLR Esc", self.clear, 66, own and self.pending, False),
            ("PICK", lambda: setattr(self, "picking", not self.picking), 46, own, self.picking),
            ("CRZ", self.toggle_cruise, 40, own, self.values["SPD"] == "CRZ"),
            (f"INTENT {INTENT_LABEL[self.intent]}", self.cycle_intent, 120, own, self.intent is not None),
        ):
            app._button((bx, ty, width, 22), label, action, enabled, active)
            bx += width + 6
        ty += 28

        # procedures
        transit = info is not None and info.sortie_kind == "TRANSIT"
        has_moa = info is not None and bool(info.assigned_moa)
        pending_offer = info is not None and info.offered_to == app.position and info.owner != app.position
        has_next = info is not None and info.next_position is not None
        procedures = [
            ("ACCEPT K", app.cmd_accept, pending_offer, False),
            ("DCT DEST" if transit else "DCT MOA", app.cmd_direct_moa, own and (has_moa or transit), False),
            ("HOLD", app.cmd_hold, own and has_moa, False),
            ("REASGN", app.toggle_reassign, own and has_moa and info.sortie_kind == "MOA", app.show_reassign),
            ("HO " + self._short(info.next_position if has_next else None), app.cmd_offer_handoff,
             own and has_next, False),
            ("RESUME", app.cmd_resume, own and aircraft.navigation is not None, False),
        ]
        self._button_row(procedures, x + 8, ty)
        ty += 28
        sortie_track = info is not None and bool(info.sortie_status)
        cdcm_ok = sortie_track and app.position in (info.cdcm_responsible, info.owner) and app.replay is None
        committed = info is not None and bool(info.commit_target)
        mission = [
            ("CDCM I", lambda: app.cmd_cdcm("I"), cdcm_ok, info is not None and info.identity == "I"),
            ("CDCM A", lambda: app.cmd_cdcm("A"), cdcm_ok, info is not None and info.identity == "A"),
            ("CNX CMT" if committed else "COMMIT",
             app.cmd_cancel_commit if committed else app.toggle_commit_pick,
             cdcm_ok and info.identity == "I", app.commit_pick),
        ]
        self._button_row(mission, x + 8, ty)

    @staticmethod
    def _short(position: str | None) -> str:
        if not position:
            return "WC"
        if position.startswith("WC-") or position.startswith("TEST"):
            return "WC"
        if position.startswith("APP-"):
            return "APP"
        return position.replace("WAO", "W")

    @staticmethod
    def _wrap(text: str, font, width: int) -> list[str]:
        if not text:
            return []
        lines, current = [], ""
        for part in text.split(", "):
            candidate = part if not current else f"{current}, {part}"
            if font.size(candidate)[0] <= width or not current:
                current = candidate
            else:
                lines.append(current + ",")
                current = part
        lines.append(current)
        return lines

    def _button_row(self, specs, x, y) -> None:
        width = (W - 16 - 5 * 4) // 6
        for index, (label, action, enabled, active) in enumerate(specs):
            self.app._button((x + index * (width + 4), y, width, 22), label, action, enabled, active)

    def _status_lines(self, aircraft, info, seen):
        app = self.app
        lines = []
        if seen is None:
            return [("NO RADAR CONTACT", theme.ALERT)]
        parts = []
        if info is not None:
            parts.append(f"OWNER {info.owner or '-'}" + (f" > {info.offered_to}" if info.offered_to else ""))
        if seen.fuel_minutes is not None:
            parts.append(f"FUEL {seen.fuel_minutes:.0f}m")
        if info is not None and info.mission_duration_s:
            parts.append(f"MSN {info.mission_duration_s / 60:.0f}m")
        vs = seen.vertical_speed
        parts.append(f"VS {vs:+.0f}" if abs(vs) > 100 else "LEVEL")
        parts.append(aircraft.nav_mode.value)
        lines.append(("  ".join(parts), theme.TEXT))
        operations = app.operations
        if info is not None and operations is not None:
            route = ""
            if info.sortie_kind == "TRANSIT" and info.destination_base:
                dest = operations.airspace.bases[info.destination_base]
                d = distance_nm(seen.location, dest.location)
                route = f"RTB {dest.icao}  {d:.0f}NM ETA {d / max(seen.ground_speed, 1.0) * 60:.0f}m"
            elif info.assigned_moa:
                moa = operations.airspace.moas.get(info.assigned_moa)
                route = info.assigned_moa + ("" if info.assigned_moa == info.planned_moa else f" (plan {info.planned_moa})")
                if moa is not None:
                    d = distance_nm(seen.location, moa.entry.location)
                    route += f"  {d:.0f}NM ETA {d / max(seen.ground_speed, 1.0) * 60:.0f}m"
            elif info.origin or info.destination:
                route = f"{info.origin or '????'} > {info.destination or '????'}"
            extra = []
            if info.sortie_status:
                extra.append("CDCM PENDING" if info.identity == "F" and info.cdcm_responsible == app.position
                             else f"CDCM {info.identity}")
            if info.commit_target:
                extra.append(f"CMT>{info.commit_target}")
            text = "  ".join(p for p in [route] + extra if p)
            if text:
                lines.append((text, theme.TEXT))
        observation = app.engine.last_observation
        quality = observation.quality.get(aircraft.id) if observation is not None else None
        if quality is not None and quality.source == "RADAR":
            site = f" {quality.site}" if getattr(quality, "site", None) else ""
            lines.append((f"RADAR{site} plot {quality.age_s:.0f}s ago  +-{quality.sigma_nm:.2f}NM", theme.TEXT_DIM))
        agent = app.agent
        if agent is not None and agent.enabled and aircraft.callsign in agent.rationale:
            lines.append((f"AI: {agent.rationale[aircraft.callsign]}"[:66], theme.OFFERED_OUT))
        return lines

    @staticmethod
    def _speed(state) -> str:
        mach = kt_to_mach(state.ground_speed, state.location.altitude)
        return f"{state.ground_speed:.0f} M{mach:.2f}".replace("M0.", "M.")

    @staticmethod
    def _cleared_speed(aircraft) -> str:
        state = aircraft.state
        if state.cruise_speed:
            return "CRZ"
        if state.target_mach is not None:
            return f"M{state.target_mach:.2f}".replace("M0.", "M.")
        if state.target_speed is not None:
            return f"{state.target_speed:.0f}"
        return "---"
