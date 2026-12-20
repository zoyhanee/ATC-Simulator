"""
Day flight-plan editor (비행계획 편성): enter, modify and delete the
sorties of every fighter wing, then confirm the plan and start the
day's simulation. Opened from the setup screen (NEXT) for WAO
sessions; the simulation is paused while it is open.

Left   : wings by WAO (formations / sorties, errors), plan issues
Centre : the selected wing's sorties (click to select, wheel scroll)
Right  : edit the selected sortie (callsign, take-off, formation,
         type, MOA, mission time), add / duplicate / delete
Bottom : the wing's take-offs over the day (07:00 - 21:30) with the
         session window

Rules (operations.day_plan): successive take-offs of a wing at least
2 min apart, take-off 07:00 - 21:30, unique callsigns, MOA on the
wing's WAO board. Errors block CONFIRM; MOA overlaps are warnings.

Keys: Up/Down select, Delete remove, Insert add, Enter confirm
(or finish the callsign), Esc back to the setup screen.
"""

from __future__ import annotations

import os
from dataclasses import replace
from datetime import datetime

import pygame

from operations.data.korea_mcrc import (
    BASE_AIRCRAFT,
    BASE_CALLSIGNS,
    KT1_CALLSIGNS,
    KT1_DEPLOY_BASES,
    SACHEON,
    TEST_GROUP_AIRCRAFT,
    TEST_GROUP_AREA,
    TEST_GROUP_CALLSIGNS,
    WAO_POSITIONS,
    _BASES,
)
from operations.day_plan import (
    FIGHTER_TYPES,
    FLYING_DAY_END_S,
    FLYING_DAY_START_S,
    WAO_OF_BASE,
    DayPlan,
    PlannedSortie,
    fmt_hhmm,
    list_plan_files,
    plan_dir,
    flight_s,
    pool_of,
    transit_s,
)
from scenario.sortie_generator import generate_day_plan
from ui import theme

BASE_INFO = {b[0]: (b[1], b[2]) for b in _BASES}
ROW_H = 20


def fmt_hms(clock_s: float) -> str:
    clock_s = int(round(clock_s)) % 86400
    return f"{clock_s // 3600:02d}:{clock_s % 3600 // 60:02d}:{clock_s % 60:02d}"



def shown_path(path: str) -> str:
    """A path as the editor shows it: from the working folder (the app's data folder in the desktop app)."""
    try:
        relative = os.path.relpath(path)
    except ValueError:              # another drive (Windows)
        return path
    return path if relative.startswith("..") else relative


class PlanEditor:
    def __init__(self, app) -> None:
        self.app = app
        self.visible = False
        self.pending = None          # (scenario, config, traffic_mode, ai)
        self.base = None
        self.selected: int | None = None
        self.scroll = 0
        self.editing_callsign = False
        self.callsign_buffer = ""
        self.show_load = False
        self.message = ""
        self._hits: list[tuple[pygame.Rect, str, object]] = []
        self._issues = []
        self._issue_version = None

    # ------------------------------------------------------------------

    @property
    def plan(self) -> DayPlan:
        return self.app.day_plan

    def _wanted_generation(self, config) -> dict:
        from scenario.sortie_plan import national_allocation

        daily = national_allocation(config.difficulty)
        daily.update({b: float(v) for b, v in (config.daily_sorties or {}).items() if b in daily})
        return {"difficulty": config.difficulty, "seed": config.seed, "daily": daily}

    def open(self, scenario: str, config, traffic_mode: str, ai: bool) -> None:
        self.pending = (scenario, config, traffic_mode, ai)
        plan = self.app.day_plan
        if plan is None or (plan.source == "AUTO" and plan.generation != self._wanted_generation(config)):
            self.regenerate(announce=False)
        position = config.position
        bases = next((p.base_ids for p in WAO_POSITIONS if p.identifier == position), [])
        if self.base not in WAO_OF_BASE or WAO_OF_BASE.get(self.base) != position:
            self.base = bases[0] if bases else next(iter(WAO_OF_BASE))
        rows = self.entries()
        nine = [e for e in rows if e.takeoff_s >= config.start_clock_s]
        self.selected = (nine or rows)[0].entry_id if rows else None
        self.scroll = 0
        self._keep_visible(rows)
        self.editing_callsign = False
        self.show_load = False
        self.message = ""
        self.visible = True

    def back(self) -> None:
        self.visible = False
        self.app.setup.visible = True

    def flash(self, text: str) -> None:
        self.message = text

    def _changed(self) -> None:
        self._issue_version = None

    def issues(self):
        if self._issue_version != id(self.plan):
            self._issues = self.plan.validate()
            self._issue_version = id(self.plan)
        return self._issues

    # -- plan actions ---------------------------------------------------

    def regenerate(self, announce: bool = True) -> None:
        _scenario, config, _t, _a = self.pending
        self.app.day_plan = generate_day_plan(config.difficulty, config.seed, config.daily_sorties)
        self.selected = None
        self._changed()
        if announce:
            self.flash(f"자동 생성: {len(self.plan.entries)} 편조 / {self.plan.aircraft_count()} 쏘티 ({config.difficulty}, seed {config.seed})")

    def auto_space(self) -> None:
        moved = self.plan.enforce_spacing()
        self._changed()
        self.flash(f"에어본 간격 정리: {moved} 편조 이륙 시각 조정")

    def save(self) -> None:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(plan_dir(), f"plan_{self.plan.date}_{self.plan.difficulty}_{stamp}.json")
        self.plan.save(path)
        self.flash(f"저장: {shown_path(path)}")

    def load(self, path: str) -> None:
        try:
            self.app.day_plan = DayPlan.load(path)
        except (OSError, ValueError, KeyError) as error:
            self.flash(f"불러오기 실패: {error}")
            return
        self.show_load = False
        self.selected = None
        self._changed()
        self.flash(f"불러옴: {os.path.basename(path)} ({len(self.plan.entries)} 편조)")

    def confirm_and_start(self) -> None:
        errors = self.plan.confirm()
        self._changed()
        if errors:
            first = errors[0]
            entry = self.plan.get(first.entry_ids[0])
            if entry is not None:
                self.base, self.selected = entry.base_id, entry.entry_id
            self.flash(f"오류 {len(errors)}건 - 확정할 수 없습니다: {first.message}")
            return
        scenario, config, traffic_mode, ai = self.pending
        config = replace(config, day_plan=self.plan)
        self.visible = False
        self.app.apply_setup(scenario, config, traffic_mode, ai)

    # -- entry actions --------------------------------------------------

    def entries(self) -> list[PlannedSortie]:
        return self.plan.for_base(self.base)

    def current(self) -> PlannedSortie | None:
        return self.plan.get(self.selected) if self.selected is not None else None

    def add(self, duplicate: bool = False, kind: str | None = None) -> None:
        """
        Add a sortie to the selected wing at its next free take-off
        slot (COPY: like the selected one). Sacheon: kind TEST (52nd
        test group) or KT1_RTB (KT-1 VFR return).
        """

        base = self.base
        source = self.current()
        if duplicate and source is not None:
            kind = source.kind
        kind = kind or ("TEST" if base == SACHEON else "MOA")
        if kind == "KT1_RTB":
            deploy = source.deploy_base if (duplicate and source and source.deploy_base) else KT1_DEPLOY_BASES[0]
            after = source.takeoff_s + 120.0 if (source and source.kind == "KT1_RTB") else 14 * 3600.0
            slot = self.plan.free_takeoff_slot(deploy, after)
            if slot is None:
                self.flash("오늘 남은 이륙 슬롯이 없습니다 (21:30 이후)")
                return
            entry = PlannedSortie(0, self.plan.unique_callsign(KT1_CALLSIGNS[0]), SACHEON, "KT1", 1,
                                  slot, "", 0.0, "KT1_RTB", deploy)
        else:
            after = source.takeoff_s + 120.0 if (source and source.dep_base == base) else 9 * 3600.0
            slot = self.plan.free_takeoff_slot(base, after)
            if slot is None:
                self.flash("오늘 남은 이륙 슬롯이 없습니다 (21:30 이후)")
                return
            if kind == "TEST":
                size = source.formation_size if (duplicate and source) else 1
                prefix = TEST_GROUP_CALLSIGNS[0]
                entry = PlannedSortie(0, self.plan.unique_callsign(prefix, formation=size > 1), SACHEON,
                                      source.aircraft_type if (duplicate and source) else TEST_GROUP_AIRCRAFT[0],
                                      size, slot, TEST_GROUP_AREA,
                                      source.mission_s if (duplicate and source) else 2700.0, "TEST")
            else:
                pool = sorted(pool_of(base), key=lambda m: transit_s(base, m))
                size = source.formation_size if (duplicate and source) else 2
                prefix = DayPlan.callsign_prefix(source.callsign) if (duplicate and source) else BASE_CALLSIGNS.get(base, ["FIGHTER"])[0]
                entry = PlannedSortie(
                    entry_id=0,
                    callsign=self.plan.unique_callsign(prefix, formation=size > 1),
                    base_id=base,
                    aircraft_type=source.aircraft_type if (duplicate and source) else BASE_AIRCRAFT.get(base, ["KF16"])[0],
                    formation_size=size,
                    takeoff_s=slot,
                    planned_moa=source.planned_moa if (duplicate and source) else (pool[0] if pool else ""),
                    mission_s=source.mission_s if (duplicate and source) else 2400.0,
                )
        self.plan.add(entry)
        self.selected = entry.entry_id
        self._changed()
        self.flash(f"{entry.callsign} 추가 - 이륙 {fmt_hhmm(entry.takeoff_s)}"
                   + (f" ({BASE_INFO[entry.deploy_base][0]} 터치앤고)" if entry.kind == "KT1_RTB" else ""))

    def set_formation(self, size: int) -> None:
        """Formation size; the callsign follows the letter / number convention."""
        entry = self.current()
        if entry is None:
            return
        changes = {"formation_size": size}
        if (size > 1) != entry.is_formation:
            prefix = DayPlan.callsign_prefix(entry.callsign)
            entry.formation_size = size          # for the uniqueness check below
            changes["callsign"] = self.plan.unique_callsign(prefix, formation=size > 1)
        self.update(**changes)

    def delete(self) -> None:
        entry = self.current()
        if entry is None:
            return
        rows = self.entries()
        index = next((i for i, e in enumerate(rows) if e.entry_id == entry.entry_id), 0)
        self.plan.remove(entry.entry_id)
        rows = self.entries()
        self.selected = rows[min(index, len(rows) - 1)].entry_id if rows else None
        self._changed()
        self.flash(f"{entry.callsign} 삭제")

    def update(self, **changes) -> None:
        entry = self.current()
        if entry is None:
            return
        self.plan.update(entry.entry_id, **changes)
        self._changed()

    def nudge_takeoff(self, delta_s: float) -> None:
        entry = self.current()
        if entry is not None:
            self.update(takeoff_s=min(23.5 * 3600, max(6 * 3600, entry.takeoff_s + delta_s)))

    def nudge_mission(self, delta_s: float) -> None:
        entry = self.current()
        if entry is not None:
            self.update(mission_s=min(7200.0, max(600.0, entry.mission_s + delta_s)))

    def move_selection(self, step: int) -> None:
        rows = self.entries()
        if not rows:
            return
        ids = [e.entry_id for e in rows]
        index = ids.index(self.selected) + step if self.selected in ids else 0
        self.selected = ids[max(0, min(len(ids) - 1, index))]
        self._keep_visible(rows)

    def _keep_visible(self, rows) -> None:
        ids = [e.entry_id for e in rows]
        if self.selected in ids:
            i = ids.index(self.selected)
            visible = getattr(self, "_rows_visible", 20)
            if i < self.scroll:
                self.scroll = i
            elif i >= self.scroll + visible:
                self.scroll = i - visible + 1

    # -- input ----------------------------------------------------------

    def key(self, event) -> None:
        if self.editing_callsign:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                name = self.callsign_buffer.strip().upper()
                if name:
                    self.update(callsign=name)
                self.editing_callsign = False
            elif event.key == pygame.K_ESCAPE:
                self.editing_callsign = False
            elif event.key == pygame.K_BACKSPACE:
                self.callsign_buffer = self.callsign_buffer[:-1]
            elif event.unicode and event.unicode.isalnum() and len(self.callsign_buffer) < 10:
                self.callsign_buffer += event.unicode.upper()
            return
        if self.show_load and event.key == pygame.K_ESCAPE:
            self.show_load = False
        elif event.key == pygame.K_ESCAPE:
            self.back()
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.confirm_and_start()
        elif event.key == pygame.K_UP:
            self.move_selection(-1)
        elif event.key == pygame.K_DOWN:
            self.move_selection(1)
        elif event.key in (pygame.K_DELETE, pygame.K_BACKSPACE):
            self.delete()
        elif event.key == pygame.K_INSERT:
            self.add()

    def wheel(self, dy: int) -> None:
        self.scroll = max(0, self.scroll - dy)

    def click(self, pos) -> None:
        for rect, kind, value in self._hits:
            if not rect.collidepoint(pos):
                continue
            self.editing_callsign = False
            if kind == "base":
                self.base, self.scroll = value, 0
                rows = self.entries()
                self.selected = rows[0].entry_id if rows else None
            elif kind == "entry":
                self.selected = value
            elif kind == "issue":
                entry = self.plan.get(value)
                if entry is not None:
                    self.base, self.selected = entry.base_id, entry.entry_id
                    self._keep_visible(self.entries())
            elif kind == "callsign":
                entry = self.current()
                if entry is not None:
                    self.editing_callsign = True
                    self.callsign_buffer = entry.callsign
            return

    # -- drawing --------------------------------------------------------

    def draw(self) -> None:
        app, screen = self.app, self.app.screen
        self._hits = []
        sw, sh = screen.get_size()
        screen.fill(theme.BACKGROUND)
        box = pygame.Rect(10, 10, sw - 20, sh - 20)
        pygame.draw.rect(screen, theme.PANEL_BG, box, border_radius=6)
        pygame.draw.rect(screen, theme.PANEL_BORDER, box, 1, border_radius=6)
        ko, ko_small, mono = app.font_ko, app.font_ko_small, app.font_small
        plan = self.plan
        issues = self.issues()
        errors = [i for i in issues if i.level == "ERROR"]
        warns = [i for i in issues if i.level == "WARN"]
        scenario, config, _t, _a = self.pending
        position = config.position

        x0, y0 = box.x + 16, box.y + 12
        app._text("비행계획 편성  DAY FLIGHT PLAN", (x0, y0), theme.TEXT_BRIGHT, app.font_ko_big)
        session_end = config.start_clock_s + config.duration_s
        own_in = [
            e for e in plan.entries
            if WAO_OF_BASE.get(e.base_id) == position and config.start_clock_s <= e.takeoff_s < session_end
        ]
        status = "확정됨" if plan.confirmed else "미확정"
        summary = (
            f"{plan.date} · {plan.difficulty} · 출처 {plan.source} · 전국 {len(plan.entries)} 편조 / {plan.aircraft_count()} 쏘티"
            f" · 세션 {fmt_hhmm(config.start_clock_s)}-{fmt_hhmm(session_end)} {position} 출격 {len(own_in)} 편조 / "
            f"{sum(e.formation_size for e in own_in)} 쏘티 · {status}"
        )
        app._text(summary, (x0, y0 + 26), theme.TEXT_DIM, ko_small)
        err_color = theme.LOS if errors else theme.OWN
        app._text(f"오류 {len(errors)}  경고 {len(warns)}", (x0, y0 + 44), err_color, ko_small)

        # top buttons
        bx = box.right - 16
        for label, action, width in reversed([
            ("< SETUP", self.back, 80),
            ("AUTO GEN", self.regenerate, 90),
            ("FIX 2-MIN", self.auto_space, 90),
            ("LOAD", lambda: setattr(self, "show_load", not self.show_load), 64),
            ("SAVE", self.save, 64),
            ("CONFIRM & START", self.confirm_and_start, 150),
        ]):
            bx -= width
            app._button((bx, y0, width - 4, 26), label, action, active=label.startswith("CONFIRM") and not errors)
        if self.message:
            app._text(self.message, (box.right - 16, y0 + 34), theme.ALERT, ko_small, "topright")

        top = y0 + 68
        bottom = box.bottom - 140
        self._draw_bases(pygame.Rect(x0, top, 300, bottom - top), position, errors, warns)
        self._draw_table(pygame.Rect(x0 + 316, top, 640, bottom - top), errors, warns)
        self._draw_editor(pygame.Rect(x0 + 972, top, box.right - x0 - 988, bottom - top), errors, warns)
        self._draw_timeline(pygame.Rect(x0 + 316, bottom + 8, box.right - x0 - 332, 92), config, errors)
        app._text(
            "규칙: 같은 비행장 연속 이륙(에어본) 최소 2분(KT-1 터치앤고 포함, 하늘색) · 이륙 07:00-21:30 · 호출부호 중복 금지(편조 알파벳·단기 숫자) · MOA는 소속 WAO 현황판."
            " 키: ↑↓ 선택, Insert 추가, Delete 삭제, Enter 확정, Esc 설정으로",
            (x0, box.bottom - 22), theme.TEXT_DIM, ko_small,
        )
        if self.show_load:
            self._draw_load(box)

    def _draw_bases(self, rect, position, errors, warns) -> None:
        app = self.app
        ko, ko_small = app.font_ko, app.font_ko_small
        y = rect.y
        err_ids = {i for issue in errors for i in issue.entry_ids}
        target = (self.plan.generation or {}).get("daily", {})
        for wao in WAO_POSITIONS:
            mine = wao.identifier == position
            app._text(wao.name, (rect.x, y), theme.OWN if mine else theme.TEXT_DIM, ko_small)
            y += 18
            for base in wao.base_ids:
                row = pygame.Rect(rect.x, y, rect.width, ROW_H)
                if base == self.base:
                    pygame.draw.rect(app.screen, theme.BUTTON_ACTIVE, row, border_radius=3)
                name, icao = BASE_INFO[base]
                entries = self.plan.for_base(base)
                aircraft = sum(e.formation_size for e in entries)
                goal = f"/{target[base]:.0f}" if base in target else ""
                bad = sum(1 for e in entries if e.entry_id in err_ids)
                app._text(f"  {name} {icao}", (row.x, row.y + 2), theme.TEXT_BRIGHT if mine else theme.TEXT, ko)
                if base == SACHEON:
                    tests = sum(1 for e in entries if e.kind == "TEST")
                    returns = sum(1 for e in entries if e.kind == "KT1_RTB")
                    summary = f"52전대 {tests} · KT-1 복귀 {returns}"
                else:
                    summary = f"{len(entries)} 편조 · {aircraft}{goal} 쏘티"
                app._text(summary, (row.x + 128, row.y + 3), theme.TEXT_DIM, ko_small)
                if bad:
                    app._text(f"!{bad}", (row.right - 4, row.y + 3), theme.LOS, app.font_small, "topright")
                self._hits.append((row, "base", base))
                y += ROW_H + 1
            y += 4
        y += 6
        app._text("오류 / 경고 (클릭: 이동)", (rect.x, y), theme.TEXT_DIM, ko_small)
        y += 18
        for issue in (errors + warns):
            if y > rect.bottom - 14:
                app._text(f"... {len(errors) + len(warns)}건", (rect.x, y), theme.TEXT_DIM, ko_small)
                break
            color = theme.LOS if issue.level == "ERROR" else theme.ALERT
            line = pygame.Rect(rect.x, y, rect.width, 15)
            text = issue.message if len(issue.message) <= 40 else issue.message[:39] + "…"
            app._text(text, (line.x, line.y), color, ko_small)
            self._hits.append((line, "issue", issue.entry_ids[0]))
            y += 15

    def _draw_table(self, rect, errors, warns) -> None:
        app, screen = self.app, self.app.screen
        mono = app.font_small
        name, icao = BASE_INFO[self.base]
        entries = self.entries()
        wao = WAO_OF_BASE[self.base]
        target = (self.plan.generation or {}).get("daily", {}).get(self.base)
        if self.base == SACHEON:
            title = (f"{name} {icao} ({wao}) · 관리 대상만: 52전대 시험비행 {sum(e.kind == 'TEST' for e in entries)}"
                     f" · KT-1 VFR 복귀 {sum(e.kind == 'KT1_RTB' for e in entries)} (KT-1 26공역 비행 제외)")
        else:
            title = (f"{name} {icao} ({wao}) · {len(entries)} 편조 / {sum(e.formation_size for e in entries)} 쏘티"
                     + (f" (자동 생성 목표 {target:.0f})" if target else ""))
        app._text(title, (rect.x, rect.y), theme.TEXT_BRIGHT, app.font_ko)
        app._text("  #  CALLSIGN    TYPE xN  T/O       MOA     MIN  ENTRY  END    CHECK", (rect.x, rect.y + 24), theme.TEXT_DIM, mono)
        err_by_id: dict[int, str] = {}
        for issue in errors:
            for i in issue.entry_ids:
                err_by_id.setdefault(i, issue.code)
        warn_ids = {i for issue in warns for i in issue.entry_ids}
        y = rect.y + 42
        rows = max(1, (rect.bottom - y) // ROW_H)
        self._rows_visible = rows
        self.scroll = min(self.scroll, max(0, len(entries) - rows))
        for index, entry in enumerate(entries[self.scroll:self.scroll + rows], start=self.scroll + 1):
            row = pygame.Rect(rect.x, y, rect.width, ROW_H - 1)
            selected = entry.entry_id == self.selected
            pygame.draw.rect(screen, (40, 56, 72) if selected else (24, 32, 42), row)
            if selected:
                pygame.draw.rect(screen, theme.SELECT, row, 1)
            code = err_by_id.get(entry.entry_id)
            check = {"SPACING": "2MIN!", "WINDOW": "TIME!", "CALLSIGN": "C/S!", "MOA": "MOA!",
                     "FORMATION": "SIZE!", "MISSION": "MSN!", "KIND": "KIND!", "DEPLOY": "DEPL!"}.get(
                code, "WARN" if entry.entry_id in warn_ids else "ok")
            color = theme.LOS if code else (theme.ALERT if entry.entry_id in warn_ids else theme.TEXT)
            if entry.kind == "KT1_RTB":
                area = f"<{BASE_INFO[entry.deploy_base][1] if entry.deploy_base in BASE_INFO else '?'}"
                text = (
                    f"{index:3d}  {entry.callsign:<10}  {entry.aircraft_type:<4} x1  "
                    f"{fmt_hms(entry.takeoff_s)}  {area:<6}   -  {fmt_hhmm(entry.entry_s)}    -    {check}"
                )
            else:
                area = entry.planned_moa.replace("MOA ", "M") + ("T" if entry.kind == "TEST" else "")
                text = (
                    f"{index:3d}  {entry.callsign:<10}  {entry.aircraft_type:<4} x{entry.formation_size}  "
                    f"{fmt_hms(entry.takeoff_s)}  {area:<6} {entry.mission_s / 60:3.0f}  "
                    f"{fmt_hhmm(entry.entry_s)}  {fmt_hhmm(entry.end_s)}  {check}"
                )
            app._text(text, (row.x + 4, row.y + 3), color, mono)
            self._hits.append((row, "entry", entry.entry_id))
            y += ROW_H
        if len(entries) > rows:
            app._text(f"{self.scroll + 1}-{min(len(entries), self.scroll + rows)}/{len(entries)} (wheel)",
                      (rect.right, rect.y + 4), theme.TEXT_DIM, mono, "topright")

    def _draw_editor(self, rect, errors, warns) -> None:
        app = self.app
        ko, ko_small = app.font_ko, app.font_ko_small
        x, y = rect.x, rect.y
        app._text("편조 편집", (x, y), theme.TEXT_BRIGHT, ko)
        if self.base == SACHEON:
            app._button((rect.right - 334, y - 2, 80, 24), "+ TEST", lambda: self.add(kind="TEST"))
            app._button((rect.right - 250, y - 2, 80, 24), "+ KT-1", lambda: self.add(kind="KT1_RTB"))
        else:
            app._button((rect.right - 250, y - 2, 80, 24), "+ ADD", self.add)
        app._button((rect.right - 166, y - 2, 80, 24), "COPY", lambda: self.add(duplicate=True), enabled=self.selected is not None)
        app._button((rect.right - 82, y - 2, 80, 24), "DELETE", self.delete, enabled=self.selected is not None)
        y += 34
        entry = self.current()
        if entry is None:
            app._text("왼쪽 목록에서 편조를 선택하거나 + ADD로 추가하세요.", (x, y), theme.TEXT_DIM, ko_small)
            return
        label_w = 86

        def label(text, yy):
            app._text(text, (x, yy + 4), theme.TEXT_DIM, ko_small)

        label("호출부호", y)
        field = pygame.Rect(x + label_w, y, 170, 24)
        pygame.draw.rect(app.screen, (30, 40, 52), field, border_radius=3)
        pygame.draw.rect(app.screen, theme.ALERT if self.editing_callsign else theme.PANEL_BORDER, field, 1, border_radius=3)
        shown = (self.callsign_buffer + "_") if self.editing_callsign else entry.callsign
        app._text(shown, (field.x + 8, field.y + 4), theme.TEXT_BRIGHT, app.font)
        self._hits.append((field, "callsign", None))
        app._text("클릭해서 입력, Enter", (field.right + 8, y + 4), theme.TEXT_DIM, ko_small)
        y += 34

        label("이륙", y)
        bx = x + label_w
        for text, delta in (("-10m", -600), ("-1m", -60)):
            app._button((bx, y, 46, 24), text, lambda d=delta: self.nudge_takeoff(d))
            bx += 50
        app._text(fmt_hms(entry.takeoff_s), (bx + 46, y + 12), theme.TEXT_BRIGHT, app.font_ko_big, "center")
        bx += 96
        for text, delta in (("+1m", 60), ("+10m", 600)):
            app._button((bx, y, 46, 24), text, lambda d=delta: self.nudge_takeoff(d))
            bx += 50
        app._button((bx + 6, y, 64, 24), "2-MIN", lambda: self.update(
            takeoff_s=self.plan.free_takeoff_slot(entry.dep_base, entry.takeoff_s, ignore_id=entry.entry_id) or entry.takeoff_s))
        y += 34

        if entry.kind == "KT1_RTB":
            label("전개지", y)
            bx = x + label_w
            for deploy in KT1_DEPLOY_BASES:
                app._button((bx, y, 90, 24), BASE_INFO[deploy][1], lambda d=deploy: self.update(deploy_base=d),
                            active=entry.deploy_base == deploy)
                bx += 94
            app._text(" ".join(BASE_INFO[d][0] for d in KT1_DEPLOY_BASES), (bx + 6, y + 4), theme.TEXT_DIM, ko_small)
            y += 34
            app._text("KT-1 단기 · 전개(IFR)는 관제 대상 아님 · 위 시각에 전개지에서 터치앤고 후 VFR로 사천 복귀", (x, y), theme.TEXT_DIM, ko_small)
            y += 20
            app._text(f"사천 도착 예정 {fmt_hhmm(entry.entry_s)} (비행 {flight_s(entry.dep_base, entry.base_id) / 60:.0f}분, 200 kt)",
                      (x, y), theme.TEXT, ko_small)
            y += 22
            for issue in [i for i in errors + warns if entry.entry_id in i.entry_ids][:5]:
                app._text(issue.message, (x, y), theme.LOS if issue.level == "ERROR" else theme.ALERT, ko_small)
                y += 18
            return

        label("편대", y)
        bx = x + label_w
        for size in (1, 2, 3, 4):
            app._button((bx, y, 40, 24), f"x{size}", lambda s=size: self.set_formation(s), active=entry.formation_size == size)
            bx += 44
        app._text("편조: 알파벳 · 단기: 숫자 (자동)", (bx + 6, y + 4), theme.TEXT_DIM, ko_small)
        y += 34

        label("기종", y)
        bx = x + label_w
        for kind in FIGHTER_TYPES:
            app._button((bx, y, 60, 24), kind, lambda k=kind: self.update(aircraft_type=k), active=entry.aircraft_type == kind)
            bx += 64
        y += 34

        label("시험공역" if entry.kind == "TEST" else "계획 MOA", y)
        pool = [TEST_GROUP_AREA] if entry.kind == "TEST" else sorted(pool_of(entry.base_id), key=lambda m: transit_s(entry.base_id, m))
        per_row = max(1, (rect.width - label_w) // 76)
        for i, moa in enumerate(pool):
            col, row = i % per_row, i // per_row
            app._button((x + label_w + col * 76, y + row * 28, 72, 24), moa.replace("MOA ", "MOA"),
                        lambda m=moa: self.update(planned_moa=m), active=entry.planned_moa == moa)
        y += 28 * ((len(pool) + per_row - 1) // per_row) + 6
        note = "52전대 시험비행: 공역 진입 시 관제 종료" if entry.kind == "TEST" else f"가까운 순 · {WAO_OF_BASE[entry.base_id]} 현황판"
        app._text(note, (x + label_w, y), theme.TEXT_DIM, ko_small)
        y += 18

        label("임무 시간", y)
        app._button((x + label_w, y, 46, 24), "-5m", lambda: self.nudge_mission(-300))
        app._text(f"{entry.mission_s / 60:.0f} 분", (x + label_w + 92, y + 12), theme.TEXT_BRIGHT, app.font_ko, "center")
        app._button((x + label_w + 138, y, 46, 24), "+5m", lambda: self.nudge_mission(300))
        y += 34

        app._text(
            f"MOA 진입 예정 {fmt_hhmm(entry.entry_s)} (이륙 +{(entry.entry_s - entry.takeoff_s) / 60:.0f}분) · 임무 종료 {fmt_hhmm(entry.end_s)}",
            (x, y), theme.TEXT, ko_small,
        )
        y += 22
        mine = [i for i in errors + warns if entry.entry_id in i.entry_ids]
        for issue in mine[:5]:
            color = theme.LOS if issue.level == "ERROR" else theme.ALERT
            app._text(issue.message, (x, y), color, ko_small)
            y += 18

    def _draw_timeline(self, rect, config, errors) -> None:
        app, screen = self.app, self.app.screen
        tiny = app.font_tiny
        label_w = 80
        x0, x1 = rect.x + label_w, rect.right - 6
        span = FLYING_DAY_END_S - FLYING_DAY_START_S + 1800.0

        def tx(t: float) -> float:
            return x0 + (t - FLYING_DAY_START_S) / span * (x1 - x0)

        base_y = rect.bottom - 16
        app._text("이륙 타임라인", (rect.x, rect.y + 6), theme.TEXT_DIM, app.font_ko_small)
        name, _icao = BASE_INFO[self.base]
        app._text(name, (rect.x, rect.y + 24), theme.TEXT, app.font_ko_small)
        session = pygame.Rect(int(tx(config.start_clock_s)), rect.y, max(2, int(tx(config.start_clock_s + config.duration_s) - tx(config.start_clock_s))), base_y - rect.y)
        shade = pygame.Surface(session.size, pygame.SRCALPHA)
        shade.fill((90, 200, 120, 40))
        screen.blit(shade, session.topleft)
        for hour in range(7, 23):
            px = tx(hour * 3600.0)
            pygame.draw.line(screen, theme.PANEL_BORDER, (px, rect.y + 4), (px, base_y))
            app._text(f"{hour:02d}", (px, base_y + 2), theme.TEXT_DIM, tiny, "midtop")
        lunch = pygame.Rect(int(tx(12 * 3600)), base_y - 4, int(tx(13 * 3600) - tx(12 * 3600)), 4)
        pygame.draw.rect(screen, (60, 60, 70), lunch)
        err_ids = {i for issue in errors if issue.code == "SPACING" for i in issue.entry_ids}
        own = WAO_OF_BASE[self.base] == config.position
        shown = {e.entry_id: e for e in self.entries()}
        shown.update({e.entry_id: e for e in self.plan.departures_from(self.base)})
        for entry in shown.values():
            px = int(tx(entry.takeoff_s))
            h = 10 + entry.formation_size * 10
            color = theme.OFFERED_OUT if entry.kind == "KT1_RTB" else (theme.OWN if own else theme.TEXT)
            if entry.entry_id in err_ids:
                color = theme.LOS
            if entry.entry_id == self.selected:
                color = theme.SELECT
            pygame.draw.line(screen, color, (px, base_y), (px, base_y - h), 3 if entry.entry_id == self.selected else 2)
            hit = pygame.Rect(px - 3, base_y - h, 7, h)
            self._hits.append((hit, "entry", entry.entry_id))
        pygame.draw.line(screen, theme.TEXT_DIM, (x0, base_y), (x1, base_y))

    def _draw_load(self, box) -> None:
        app = self.app
        files = list_plan_files()
        panel = pygame.Rect(box.centerx - 300, box.y + 90, 600, 60 + 30 * max(1, len(files)))
        pygame.draw.rect(app.screen, theme.PANEL_BG, panel, border_radius=6)
        pygame.draw.rect(app.screen, theme.ALERT, panel, 1, border_radius=6)
        app._text(f"비행계획 불러오기 ({shown_path(plan_dir())}/)", (panel.x + 14, panel.y + 10), theme.TEXT_BRIGHT, app.font_ko)
        app._button((panel.right - 74, panel.y + 8, 60, 22), "CLOSE", lambda: setattr(self, "show_load", False))
        y = panel.y + 40
        if not files:
            app._text("저장된 계획이 없습니다. SAVE로 저장하세요.", (panel.x + 14, y), theme.TEXT_DIM, app.font_ko_small)
        for path in files:
            app._button((panel.x + 14, y, panel.width - 28, 26), os.path.basename(path), lambda p=path: self.load(p))
            y += 30
