"""
Label placement without overlaps.

Every piece of text drawn on the scope reserves its rectangle; a
label that would overlap an already reserved rectangle is moved to
another candidate position or not drawn at all. Higher priority
labels (tracks) are placed first.
"""

from __future__ import annotations

import pygame


class LabelPlacer:
    def __init__(self, bounds: pygame.Rect) -> None:
        self.bounds = bounds
        self.rects: list[pygame.Rect] = []

    def overlap(self, rect: pygame.Rect) -> int:
        total = 0
        for other in self.rects:
            if rect.colliderect(other):
                clip = rect.clip(other)
                total += clip.width * clip.height
        return total

    def free(self, rect: pygame.Rect) -> bool:
        return self.bounds.contains(rect) and rect.collidelist(self.rects) == -1

    def reserve(self, rect: pygame.Rect) -> None:
        self.rects.append(pygame.Rect(rect))

    def try_place(self, rect: pygame.Rect) -> bool:
        if self.free(rect):
            self.reserve(rect)
            return True
        return False

    def first_free(self, candidates: list[pygame.Rect]) -> int | None:
        for index, rect in enumerate(candidates):
            if self.free(rect):
                return index
        return None


def place_text(app, placer: LabelPlacer, text: str, pos, color, font, anchor="topleft", pad=1) -> bool:
    """
    Draw text only if its rectangle is free (then reserve it).
    """

    surface = font.render(str(text), True, color)
    rect = surface.get_rect(**{anchor: (int(pos[0]), int(pos[1]))})
    if not placer.try_place(rect.inflate(pad * 2, pad * 2)):
        return False
    app.screen.blit(surface, rect)
    return True
