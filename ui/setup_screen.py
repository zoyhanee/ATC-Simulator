"""
Session setup screen: WAO position, difficulty, per-base daily
sorties (spread over the day by the time-of-day profile), start
time, duration, civil traffic.

Shown at start-up and with the SETUP button (F2). The simulation
is paused while it is open. Enter starts, Esc closes.
"""

from __future__ import annotations

from dataclasses import replace

import pygame

from operations.data.korea_mcrc import (
    BASE_AIRCRAFT,
    WAO_MOA_POOLS,
    WAO_POSITIONS,
    _BASES,
)
from scenario.sortie_plan import (
    DAILY_SORTIES,
    DIFFICULTIES,
    DIFFICULTY_ORDER,
    FLYING_DAY_END_S,
    FLYING_DAY_START_S,
    HOURLY_PROFILE,
    MEAN_FORMATION,
    base_rate,
    default_daily,
    national_allocation,
    national_equivalent,
    fmt_clock,
    sorties_between,
)
from ui import theme

WAO_IDS = [p.identifier for p in WAO_POSITIONS]
OTHER_SCENARIOS = [("WAO1-SCRIPT", "WAO1 SCRIPTED"), ("DRILL-TRANSIT", "TRANSIT DRILL"), ("DRILL-CONFLICT", "CONFLICT DRILL")]
DURATIONS_MIN = [30, 60, 90, 120, 180, 240]
BASE_INFO = {b[0]: (b[1], b[2]) for b in _BASES}
DAILY_STEP = 5.0
DAILY_MAX = 300.0


def expected_in_session(daily_sorties: float, start_clock_s: float, duration_s: float) -> float:
    """
    Expected sorties a base launches in the session (time-of-day
    profile; no take-offs in the last 10 min).
    """

    end = start_clock_s + max(0.0, duration_s - 600.0)
    return sorties_between(daily_sorties, start_clock_s, end)


def peak_rate(daily_sorties: float, start_clock_s: float, duration_s: float) -> float:
    rates = [
        base_rate(daily_sorties, start_clock_s + t)
        for t in range(0, int(max(60.0, duration_s - 600.0)), 300)
    ]
    return max(rates or [0.0])


class SetupScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.visible = False
        self.scenario = app.scenario_name
        self.config = replace(app.session)
        self.traffic_mode = app.traffic_mode
        self.ai = app.ai_enabled
        self._ensure_daily()

    # ------------------------------------------------------------------

    @property
    def generated(self) -> bool:
        return self.scenario in WAO_IDS

    def open(self) -> None:
        self.scenario = self.app.scenario_name
        self.config = replace(self.app.session, daily_sorties=dict(self.app.session.daily_sorties or {}))
        self.traffic_mode = self.app.traffic_mode if self.app.traffic_mode != "REPLAY" else "SIM"
        self.ai = self.app.ai_enabled
        self._ensure_daily()
        self.visible = True

    def close(self) -> None:
        self.visible = False

    def _bases(self) -> list[str]:
        """Wings of the position counted in the daily sorties (not Sacheon)."""
        for p in WAO_POSITIONS:
            if p.identifier == self.config.position:
                return [b for b in p.base_ids if b != "SACHEON"]
        return []

    def _ensure_daily(self) -> None:
        bases = self._bases()
        daily = dict(self.config.daily_sorties or {})
        if set(daily) != set(bases):
            daily = default_daily(bases, self.config.difficulty)
        self.config.daily_sorties = daily

    def set_scenario(self, name: str) -> None:
        self.scenario = name
        if name in WAO_IDS:
            self.config.position = name
            self.config.daily_sorties = None
            self._ensure_daily()

    def set_difficulty(self, key: str) -> None:
        self.config.difficulty = key
        self.config.daily_sorties = default_daily(self._bases(), key)

    def nudge_daily(self, base: str, delta: float) -> None:
        value = self.config.daily_sorties.get(base, 0.0) + delta
        self.config.daily_sorties[base] = min(DAILY_MAX, max(0.0, round(value / DAILY_STEP) * DAILY_STEP))

    def nudge_start(self, delta_s: float) -> None:
        value = self.config.start_clock_s + delta_s
        self.config.start_clock_s = min(FLYING_DAY_END_S - 1800.0, max(FLYING_DAY_START_S, value))

    def start(self) -> None:
        """
        WAO sessions: on to the day flight-plan editor (the plan is
        confirmed there, then the simulation starts). Other
        scenarios start at once.
        """

        self.visible = False
        if self.generated:
            self.app.plan_editor.open(self.scenario, replace(self.config), self.traffic_mode, self.ai)
        else:
            self.app.apply_setup(self.scenario, replace(self.config), self.traffic_mode, self.ai)

    def _draw_profile(self, x0: int, y: int, width: int, daily_total: float) -> int:
        """
        Hourly sorties of this WAO (bars) with the session window.
        """

        app, screen, cfg = self.app, self.app.screen, self.config
        small = app.font_ko_small
        hours = list(range(7, 22))
        chart_h = 70
        label_w = 70
        bar_w = (width - label_w) / len(hours)
        scale = daily_total / DAILY_SORTIES
        peak = max(HOURLY_PROFILE.values()) * scale or 1.0
        top = y + 4
        base_y = top + chart_h
        app._text("시간대별", (x0, top + 18), theme.TEXT_DIM, small)
        app._text(f"쏘티/h", (x0, top + 34), theme.TEXT_DIM, small)
        session = pygame.Rect(0, 0, 0, 0)
        start_x = x0 + label_w + (cfg.start_clock_s / 3600.0 - 7) * bar_w
        end_x = start_x + cfg.duration_s / 3600.0 * bar_w
        session = pygame.Rect(int(start_x), top - 2, max(2, int(end_x - start_x)), chart_h + 4)
        shade = pygame.Surface(session.size, pygame.SRCALPHA)
        shade.fill((90, 200, 120, 45))
        screen.blit(shade, session.topleft)
        for i, hour in enumerate(hours):
            value = HOURLY_PROFILE.get(hour, 0.0) * scale
            frac = 0.5 if hour == 21 else 1.0
            h = int((chart_h - 14) * value / peak)
            bx = int(x0 + label_w + i * bar_w + 2)
            bw = int(bar_w * frac) - 4
            inside = session.left <= bx + bw / 2 <= session.right
            color = theme.OWN if inside else theme.TEXT_DIM
            pygame.draw.rect(screen, color, (bx, base_y - h, bw, h))
            app._text(f"{value:.0f}", (bx + bw // 2, base_y - h - 1), color, app.font_tiny, "midbottom")
            app._text(f"{hour:02d}", (int(x0 + label_w + i * bar_w), base_y + 2), theme.TEXT_DIM, app.font_tiny)
        pygame.draw.line(screen, theme.PANEL_BORDER, (x0 + label_w, base_y), (x0 + width, base_y))
        return base_y + 22

    def key(self, event) -> None:
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.start()
        elif event.key == pygame.K_ESCAPE:
            self.close()

    # ------------------------------------------------------------------

    def draw(self) -> None:
        app = self.app
        screen = app.screen
        sw, sh = screen.get_size()
        shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        screen.blit(shade, (0, 0))

        width, height = 940, 720
        box = pygame.Rect((sw - width) // 2, max(10, (sh - height) // 2), width, height)
        pygame.draw.rect(screen, theme.PANEL_BG, box, border_radius=6)
        pygame.draw.rect(screen, theme.PANEL_BORDER, box, 1, border_radius=6)
        ko, small = app.font_ko, app.font_ko_small
        text = lambda t, pos, color=theme.TEXT, font=None, anchor="topleft": app._text(t, pos, color, font or ko, anchor)  # noqa: E731
        x0, y = box.x + 20, box.y + 16
        text("훈련 세션 설정  SESSION SETUP", (x0, y), theme.TEXT_BRIGHT, app.font_ko_big)
        y += 36

        # -- position ---------------------------------------------------
        text("WAO 포지션", (x0, y + 3), theme.TEXT_DIM, small)
        x = x0 + 110
        for wao in WAO_IDS:
            app._button((x, y, 72, 24), wao, lambda w=wao: self.set_scenario(w), active=self.scenario == wao)
            x += 76
        x += 16
        for key, label in OTHER_SCENARIOS:
            app._button((x, y, 104, 24), label, lambda k=key: self.set_scenario(k), active=self.scenario == key)
            x += 108
        y += 32

        if self.generated:
            position = next(p for p in WAO_POSITIONS if p.identifier == self.config.position)
            bases = ", ".join(f"{BASE_INFO[b][0]}({BASE_INFO[b][1]})" for b in position.base_ids)
            text(f"{position.name}  ·  기지 {bases}", (x0 + 110, y), theme.OWN)
            y += 20
            pool = WAO_MOA_POOLS[self.config.position]
            text("MOA 보드: " + "  ".join(pool), (x0 + 110, y), theme.TEXT_DIM, small)
            y += 26
        else:
            notes = {
                "WAO1-SCRIPT": "고정 시나리오 (WAO1, 6편조, 지연/재배정 상황 포함) - 난이도/쏘티 설정 미적용",
                "DRILL-TRANSIT": "짧은 연습 (WAO1, 1편조): 인수, MOA까지 이동, 무기통제 인계 - 난이도/쏘티 설정 미적용",
                "DRILL-CONFLICT": "짧은 연습 (WAO1, 1편조 + 조우 민항기): 분리 지시 - 난이도/쏘티 설정 미적용",
            }
            text(notes.get(self.scenario, ""), (x0 + 110, y), theme.TEXT_DIM)
            y += 46

        # -- difficulty -------------------------------------------------
        enabled = self.generated
        text("난이도", (x0, y + 3), theme.TEXT_DIM, small)
        x = x0 + 110
        for key in DIFFICULTY_ORDER:
            d = DIFFICULTIES[key]
            app._button((x, y, 128, 24), f"{d.name_en}", lambda k=key: self.set_difficulty(k),
                        enabled=enabled, active=enabled and self.config.difficulty == key)
            text(d.name_ko, (x + 64, y + 36), theme.TEXT_DIM if enabled else theme.BUTTON_DISABLED, small, "center")
            x += 134
        d = DIFFICULTIES[self.config.difficulty]
        if enabled:
            text(
                f"전국 일 {d.national_daily:.0f} 쏘티 (대구·서산·중원 {national_allocation(self.config.difficulty)['DAEGU']:.0f}, 그 외 {national_allocation(self.config.difficulty)['SUWON']:.0f}) · 임무 연장(재배정/대기 유발) {d.overrun_probability:.0%}"
                f" · 생성 민항기 {d.civil_per_hour:g}/h",
                (x0 + 110, y + 54), theme.TEXT_DIM, small,
            )
        y += 78

        # -- per-base daily sorties -----------------------------------
        cfg = self.config
        text("기지별 쏘티 (항공기 대수 기준, 시간대별 비행 프로파일로 분배)", (x0, y), theme.TEXT_BRIGHT)
        y += 24
        cols = [x0, x0 + 150, x0 + 250, x0 + 410, x0 + 520, x0 + 630]
        for label, cx in zip(["기지", "기종(가정)", "일 쏘티", "시작 시각 /h", "세션 피크 /h", "세션 예상"], cols):
            text(label, (cx, y), theme.TEXT_DIM, small)
        y += 20
        if self.generated:
            totals = [0.0, 0.0, 0.0, 0.0]
            for base in self._bases():
                daily = cfg.daily_sorties.get(base, 0.0)
                now_rate = base_rate(daily, cfg.start_clock_s)
                peak = peak_rate(daily, cfg.start_clock_s, cfg.duration_s)
                expected = expected_in_session(daily, cfg.start_clock_s, cfg.duration_s)
                for i, v in enumerate((daily, now_rate, peak, expected)):
                    totals[i] += v
                name, icao = BASE_INFO[base]
                text(f"{name} {icao}", (cols[0], y + 3))
                text("/".join(BASE_AIRCRAFT.get(base, ["-"])), (cols[1], y + 3), theme.TEXT_DIM)
                app._button((cols[2], y, 24, 22), "-", lambda b=base: self.nudge_daily(b, -DAILY_STEP))
                text(f"{daily:3.0f}", (cols[2] + 62, y + 11), theme.TEXT_BRIGHT, None, "center")
                app._button((cols[2] + 100, y, 24, 22), "+", lambda b=base: self.nudge_daily(b, DAILY_STEP))
                text(f"{now_rate:4.1f}", (cols[3], y + 3))
                text(f"{peak:4.1f}", (cols[4], y + 3))
                text(f"{expected:5.1f} 쏘티", (cols[5], y + 3))
                y += 27
            text(f"{cfg.position} 합계", (cols[0], y + 2), theme.OWN)
            text(f"{totals[0]:3.0f}", (cols[2] + 62, y + 11), theme.OWN, None, "center")
            text(f"{totals[1]:4.1f}", (cols[3], y + 2), theme.OWN)
            text(f"{totals[2]:4.1f}", (cols[4], y + 2), theme.OWN)
            text(f"{totals[3]:5.1f} 쏘티 ≈ {totals[3] / MEAN_FORMATION:.0f} 편조", (cols[5], y + 2), theme.OWN)
            national = national_equivalent(cfg.daily_sorties)
            color = theme.ALERT if national > DAILY_SORTIES else theme.TEXT_DIM
            note = " > 720 드묾" if national > DAILY_SORTIES else ""
            text(f"전국 환산 일 {national:.0f}{note}", (cols[1], y + 4), color, small)
            y += 28
            if cfg.position == "WAO6":
                text("사천 RKPS: KT-1(26공역)은 일 쏘티·관제 대상 제외 · 52전대 시험비행 0~3 (시험공역 MOA 26H) · "
                     "KT-1 VFR 복귀 약 10 (중원·예천·광주 전개 후 단기)", (cols[0], y - 4), theme.TEXT_DIM, small)
                y += 18
            elif cfg.position in ("WAO3", "WAO5"):
                text("KT-1 VFR 복귀(사천행, 단기): 광주/중원 전개 후 터치앤고 → 받아서 WAO6에 이양",
                     (cols[0], y - 4), theme.TEXT_DIM, small)
                y += 18
            y = self._draw_profile(x0, y, width - 40, sum(cfg.daily_sorties.values()))
        else:
            y += 26
        text(
            f"기준: 평시 전국 일 450-500 쏘티(보통 475), 최대 720. {fmt_clock(FLYING_DAY_START_S)}-{fmt_clock(FLYING_DAY_END_S)} 비행,"
            f" 점심·저녁 거의 없음, 720일 때 피크 전국 {max(HOURLY_PROFILE.values()):.0f}/h. 10개 비행단 분담(주력 1.4배, 사천 제외), 편조 평균 {MEAN_FORMATION:.1f}대.",
            (x0, y), theme.TEXT_DIM, small,
        )
        y += 30

        # -- time / duration / seed / traffic ---------------------------
        text("시작 시각", (x0, y + 3), theme.TEXT_DIM, small)
        app._button((x0 + 110, y, 44, 24), "-30m", lambda: self.nudge_start(-1800.0))
        text(fmt_clock(self.config.start_clock_s) + " L", (x0 + 196, y + 12), theme.TEXT_BRIGHT, app.font_ko_big, "center")
        app._button((x0 + 238, y, 44, 24), "+30m", lambda: self.nudge_start(1800.0))
        text("세션 길이", (x0 + 320, y + 3), theme.TEXT_DIM, small)
        x = x0 + 400
        for minutes in DURATIONS_MIN:
            app._button((x, y, 52, 24), f"{minutes}m", lambda m=minutes: setattr(self.config, "duration_s", m * 60.0),
                        enabled=enabled, active=enabled and abs(self.config.duration_s - minutes * 60.0) < 1)
            x += 56
        y += 36
        text("SEED", (x0, y + 3), theme.TEXT_DIM, small)
        app._button((x0 + 110, y, 24, 24), "-", lambda: setattr(self.config, "seed", max(0, self.config.seed - 1)))
        text(str(self.config.seed), (x0 + 164, y + 12), theme.TEXT_BRIGHT, None, "center")
        app._button((x0 + 194, y, 24, 24), "+", lambda: setattr(self.config, "seed", self.config.seed + 1))
        text("민항기", (x0 + 320, y + 3), theme.TEXT_DIM, small)
        wao_like = self.generated or self.scenario in ("WAO1-SCRIPT", "DRILL-TRANSIT", "DRILL-CONFLICT")
        app._button((x0 + 400, y, 80, 24), "SIM", lambda: setattr(self, "traffic_mode", "SIM"),
                    enabled=wao_like, active=self.traffic_mode == "SIM")
        app._button((x0 + 484, y, 110, 24), "LIVE ADS-B", lambda: setattr(self, "traffic_mode", "LIVE"),
                    enabled=wao_like, active=wao_like and self.traffic_mode == "LIVE")
        text("AI WAO", (x0 + 620, y + 3), theme.TEXT_DIM, small)
        app._button((x0 + 690, y, 56, 24), "OFF", lambda: setattr(self, "ai", False), active=not self.ai)
        app._button((x0 + 750, y, 56, 24), "ON", lambda: setattr(self, "ai", True), active=self.ai)
        y += 34
        if self.traffic_mode == "LIVE" and wao_like:
            text("LIVE: 실시간 진행(x1 고정), 시작 시각은 표시용입니다.", (x0 + 400, y - 4), theme.ALERT, small)
            y += 14
        text("관측(레이더)", (x0, y + 3), theme.TEXT_DIM, small)
        for bx, bw, kind, label in ((110, 96, "RADAR_NET", "RADAR NET"), (210, 84, "RADAR", "RADAR 4s"),
                                     (298, 64, "IDEAL", "IDEAL")):
            app._button((x0 + bx, y, bw, 24), label, lambda k=kind: setattr(self.config, "observation", k),
                        enabled=self.generated, active=self.generated and self.config.observation == kind)
        text("RADAR NET: 장거리 레이더 사이트(12초 회전·250 NM·전파수평선) 탐지 융합 · RADAR 4s: 이전 단일 레이더 · IDEAL: 실제값",
             (x0 + 372, y + 4), theme.TEXT_DIM, small)
        y += 34

        # -- actions ----------------------------------------------------
        by = box.bottom - 44
        label = "NEXT: FLIGHT PLAN" if self.generated else "START (Enter)"
        app._button((box.right - 290, by, 150, 30), label, self.start)
        plan = getattr(app, "day_plan", None)
        if self.generated:
            if plan is None or plan.source == "AUTO":
                state = "다음 화면에서 위 설정으로 전 비행단 하루 계획을 자동 생성한 뒤 입력·수정·삭제하고 확정합니다."
            else:
                state = f"편집된 비행계획 사용 ({plan.source}, {len(plan.entries)} 편조) - 다음 화면에서 AUTO GEN으로 다시 생성 가능"
            text(state, (x0, by - 22), theme.OWN, small)
        app._button((box.right - 132, by, 112, 30), "CLOSE (Esc)", self.close)
        text("ADIZ 자동 식별: KADIZ 내 민항기 F · JADIZ J · CADIZ C (팝업 AUTO로 복귀)", (x0, by + 8), theme.TEXT_DIM, small)
