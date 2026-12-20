"""
Help screen: what the console is for, its controls, where its data comes from and what it keeps.

F1 (or the HELP button) opens it; Esc, Enter, F1 or CLOSE closes it. The desktop app shows it once
at its first start (atcsimulator), over the setup screen; whether it was seen is kept in the user's
data folder (userdata) next to the display settings.
"""

from __future__ import annotations

import json
import os

import pygame

import userdata
from ui import theme

# (heading, [(keys, what they do)])
CONTROLS = [
    ("화면", [
        ("마우스 휠 / + -", "확대·축소 (10-1500 NM)"),
        ("드래그 / 화살표", "화면 이동 (빈 곳을 끌기)"),
        ("Home / W", "KADIZ 전체 / 담당 섹터 보기"),
        ("1-0, T", "지도 레이어 켜고 끄기, 이름표"),
        ("V, F3", "속도 벡터 길이, 표시 설정"),
        ("B", "비행 스트립과 MOA 시간표"),
    ]),
    ("세션", [
        ("F2", "훈련 세션 설정 (WAO 포지션, 난이도, 쏘티)"),
        ("Space / N", "일시정지·진행 / 한 단계 (일시정지 중)"),
        (", .", "느리게 / 빠르게"),
        ("I", "AI WAO 켜고 끄기"),
    ]),
    ("항적과 지시", [
        ("왼쪽 클릭", "항적·기지 선택 (F: 선택 항적으로 이동)"),
        ("오른쪽 클릭", "항적 상세와 식별(ID) 버튼"),
        ("H(C)  A  S", "지시 창: 방위 / 고도(FL) / 속도"),
        ("D  L  R", "MOA 직행 / 체공 / 항로 복귀"),
        ("O  K  M", "무장통제 인계 / 인계 수락 / MOA 재배정"),
        ("Enter / Esc", "지시 보내기 / 취소"),
    ]),
]

ABOUT = [
    "훈련용 시뮬레이터입니다. 실제 관제나 비행에 쓰지 마세요.",
    "세션 기록과 비행계획은 이 컴퓨터에만 저장되고, 개인정보는 수집하지 않습니다.",
    "지도: Natural Earth (퍼블릭 도메인) · 실시간 민항기(LIVE ADS-B 선택 시): adsb.lol (ODbL 1.0)",
]


def state_path() -> str:
    """Where the help screen remembers it was seen (the user's data folder, else ~/.atc_simulator)."""
    return userdata.location("app_state.json", os.path.join(os.path.expanduser("~"), ".atc_simulator", "app_state.json"))


def load_state(path: str | None = None) -> dict:
    try:
        with open(path or state_path(), encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict, path: str | None = None) -> bool:
    path = path or state_path()
    try:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(state, handle, ensure_ascii=False, indent=1)
    except OSError:
        return False
    return True


def version() -> str:
    try:
        from atcsimulator import __version__
    except ImportError:
        return ""
    return __version__


class HelpScreen:
    def __init__(self, app) -> None:
        self.app = app
        self.visible = False

    def open(self) -> None:
        """Open; a drag under way ends (its button release is the help screen's)."""
        self.visible = True
        self.app._dragging = False
        self.app._right = None

    def close(self) -> None:
        """Closed: remembered as seen, so the first-start help does not come again."""
        self.visible = False
        state = load_state()
        if not state.get("help_seen"):
            state["help_seen"] = True
            save_state(state)

    def open_first_time(self) -> bool:
        """Open unless it was seen before (the app's first start). Whether it opened."""
        if load_state().get("help_seen"):
            return False
        self.open()
        return True

    def key(self, event) -> None:
        if event.key in (pygame.K_ESCAPE, pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_F1):
            self.close()

    def draw(self) -> None:
        app = self.app
        screen = app.screen
        sw, sh = screen.get_size()
        shade = pygame.Surface((sw, sh), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        screen.blit(shade, (0, 0))

        width, height = min(900, sw - 20), min(560, sh - 20)
        box = pygame.Rect((sw - width) // 2, max(10, (sh - height) // 2), width, height)
        pygame.draw.rect(screen, theme.PANEL_BG, box, border_radius=6)
        pygame.draw.rect(screen, theme.PANEL_BORDER, box, 1, border_radius=6)
        ko, small = app.font_ko, app.font_ko_small
        x0, y = box.x + 20, box.y + 16
        title = "ATC Simulator  도움말"
        app._text(title, (x0, y), theme.TEXT_BRIGHT, app.font_ko_big)
        release = version()
        if release:
            app._text(f"버전 {release}", (box.right - 20, y + 4), theme.TEXT_DIM, small, "topright")
        y += 32
        app._text("MCRC 무기배정통제(WAO) 훈련: 전투기 쏘티를 MOA로 보내고, 민항기와 분리하고, 무장통제에 인계합니다.",
                  (x0, y), theme.OWN, ko)
        y += 30

        column_w = (width - 40) // 2
        columns = [(x0, CONTROLS[:2]), (x0 + column_w, CONTROLS[2:])]
        bottom = y
        for cx, groups in columns:
            cy = y
            for heading, rows in groups:
                app._text(heading, (cx, cy), theme.TEXT_BRIGHT, ko)
                cy += 22
                for keys, meaning in rows:
                    app._text(keys, (cx + 8, cy), theme.TEXT, small)
                    app._text(meaning, (cx + 150, cy), theme.TEXT_DIM, small)
                    cy += 19
                cy += 10
            bottom = max(bottom, cy)

        y = max(bottom, box.bottom - 132)
        pygame.draw.line(screen, theme.PANEL_BORDER, (x0, y), (box.right - 20, y))
        y += 10
        for line in ABOUT:
            app._text(line, (x0, y), theme.TEXT_DIM, small)
            y += 18
        app._button((box.right - 130, box.bottom - 40, 110, 26), "CLOSE (Esc)", self.close)
        app._text("F1: 도움말 다시 보기", (x0, box.bottom - 34), theme.TEXT_DIM, small)
