"""
The app icon: a radar scope on the macOS icon grid (a 824 px rounded square on a 1024 px canvas).

    python -m tools.macos.make_icon                   # writes atcsimulator/resources/atcsimulator.{png,icns}

Drawn with pygame at twice the size and scaled down (smooth edges); the .icns is written with
Pillow (pip install pillow; only this script needs it).
"""

from __future__ import annotations

import argparse
import math
import os
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "atcsimulator" / "resources" / "atcsimulator"
SCALE = 2
CANVAS = 1024 * SCALE
BODY = 824 * SCALE
RADIUS = 185 * SCALE

BG_TOP = (16, 28, 40)
BG_BOTTOM = (6, 12, 18)
RING = (52, 150, 92)
GRID = (30, 70, 60)
SWEEP = (90, 230, 120)
OWN = (90, 230, 120)
CIVIL = (110, 200, 235)
MOA = (205, 90, 210)


def rounded_mask(size: int, radius: int) -> pygame.Surface:
    mask = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), (0, 0, size, size), border_radius=radius)
    return mask


def body() -> pygame.Surface:
    surface = pygame.Surface((BODY, BODY), pygame.SRCALPHA)
    for y in range(BODY):                                     # vertical gradient
        t = y / (BODY - 1)
        color = [round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)]
        pygame.draw.line(surface, color, (0, y), (BODY, y))
    cx = cy = BODY // 2
    radius = int(BODY * 0.42)
    # MOA box behind the scope (its fill on a layer of its own, blended)
    moa = [(cx + 60 * SCALE, cy - 230 * SCALE), (cx + 250 * SCALE, cy - 170 * SCALE),
           (cx + 210 * SCALE, cy + 10 * SCALE), (cx + 40 * SCALE, cy - 40 * SCALE)]
    layer = pygame.Surface((BODY, BODY), pygame.SRCALPHA)
    pygame.draw.polygon(layer, (*MOA, 55), moa)
    surface.blit(layer, (0, 0))
    pygame.draw.polygon(surface, MOA, moa, 4 * SCALE)
    # sweep: a fading wedge behind the beam
    sweep = pygame.Surface((BODY, BODY), pygame.SRCALPHA)
    beam = math.radians(-50.0)
    for step in range(60):
        a0 = beam - math.radians(step * 1.0)
        a1 = a0 - math.radians(1.2)
        alpha = int(110 * (1 - step / 60) ** 2)
        points = [(cx, cy), (cx + radius * math.cos(a0), cy + radius * math.sin(a0)),
                  (cx + radius * math.cos(a1), cy + radius * math.sin(a1))]
        pygame.draw.polygon(sweep, (*SWEEP, alpha), points)
    surface.blit(sweep, (0, 0))
    # range rings and cross
    for fraction in (1.0, 0.75, 0.5, 0.25):
        pygame.draw.circle(surface, RING if fraction == 1.0 else GRID, (cx, cy), int(radius * fraction),
                           (6 if fraction == 1.0 else 4) * SCALE)
    pygame.draw.line(surface, GRID, (cx - radius, cy), (cx + radius, cy), 3 * SCALE)
    pygame.draw.line(surface, GRID, (cx, cy - radius), (cx, cy + radius), 3 * SCALE)
    pygame.draw.line(surface, SWEEP, (cx, cy), (cx + radius * math.cos(beam), cy + radius * math.sin(beam)), 6 * SCALE)
    # tracks: an own fighter heading for the MOA, a civil flight
    def track(x, y, color, heading_deg, size):
        h = math.radians(heading_deg - 90.0)
        ahead, side = (math.cos(h), math.sin(h)), (-math.sin(h), math.cos(h))
        tip = (x + 1.2 * size * ahead[0], y + 1.2 * size * ahead[1])
        back = (x - 0.7 * size * ahead[0], y - 0.7 * size * ahead[1])
        left = (back[0] + 0.6 * size * side[0], back[1] + 0.6 * size * side[1])
        right = (back[0] - 0.6 * size * side[0], back[1] - 0.6 * size * side[1])
        pygame.draw.polygon(surface, color, [tip, left, right])
        vector = (x + 4.0 * size * ahead[0], y + 4.0 * size * ahead[1])
        pygame.draw.line(surface, color, tip, vector, 5 * SCALE)

    track(cx - 120 * SCALE, cy + 90 * SCALE, OWN, 40.0, 34 * SCALE)
    track(cx - 40 * SCALE, cy + 200 * SCALE, OWN, 30.0, 26 * SCALE)
    pygame.draw.rect(surface, CIVIL, (cx - 230 * SCALE, cy - 150 * SCALE, 30 * SCALE, 30 * SCALE), 6 * SCALE)
    pygame.draw.line(surface, CIVIL, (cx - 200 * SCALE, cy - 135 * SCALE), (cx - 110 * SCALE, cy - 120 * SCALE), 5 * SCALE)
    # rounded corners
    masked = pygame.Surface((BODY, BODY), pygame.SRCALPHA)
    masked.blit(surface, (0, 0))
    masked.blit(rounded_mask(BODY, RADIUS), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return masked


def icon() -> pygame.Surface:
    canvas = pygame.Surface((CANVAS, CANVAS), pygame.SRCALPHA)
    offset = (CANVAS - BODY) // 2
    shadow = pygame.Surface((CANVAS, CANVAS), pygame.SRCALPHA)
    for spread in range(24, 0, -2):                          # soft drop shadow
        pygame.draw.rect(shadow, (0, 0, 0, 6), (offset - spread, offset - spread + 12 * SCALE,
                                                BODY + 2 * spread, BODY + 2 * spread), border_radius=RADIUS + spread)
    canvas.blit(shadow, (0, 0))
    canvas.blit(body(), (offset, offset))
    return pygame.transform.smoothscale(canvas, (1024, 1024))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", default=str(OUT), help="output path without extension")
    args = parser.parse_args(argv)
    pygame.init()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    png = out.with_suffix(".png")
    pygame.image.save(icon(), str(png))
    from PIL import Image

    Image.open(png).save(out.with_suffix(".icns"), sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256),
                                                         (512, 512), (1024, 1024)])
    print(f"{png}\n{out.with_suffix('.icns')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
