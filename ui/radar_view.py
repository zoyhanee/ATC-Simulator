from __future__ import annotations

import math

from knowledge.geodesy import AzimuthalEquidistantProjection
from knowledge.location import Location

# Projection centre: middle of the Korean ADIZ.
PROJECTION_CENTER = Location(latitude=36.0, longitude=127.5)


class RadarView:
    """
    Radar scope viewport.

    The scope uses a fixed azimuthal equidistant projection (NM),
    and a view defined by its centre (NM) and its horizontal range
    (NM across the viewport), from 10 NM to 1 500 NM.
    """

    MIN_RANGE_NM = 10.0
    MAX_RANGE_NM = 1500.0

    def __init__(
        self,
        rect,
        range_nm: float = 420.0,
        center: Location | None = None,
    ) -> None:
        self.rect = rect
        self.projection = AzimuthalEquidistantProjection(PROJECTION_CENTER)
        self.range_nm = range_nm
        self.cx = 0.0
        self.cy = 0.0
        if center is not None:
            self.center_on(center.latitude, center.longitude)

    # ------------------------------------------------------------------

    @property
    def scale(self) -> float:
        """
        Pixels per NM.
        """

        return self.rect.width / self.range_nm

    def project(self, latitude: float, longitude: float) -> tuple[float, float]:
        return self.projection.to_xy(latitude, longitude)

    def nm_to_screen(self, x: float, y: float) -> tuple[float, float]:
        s = self.scale
        return (
            self.rect.x + self.rect.width / 2.0 + (x - self.cx) * s,
            self.rect.y + self.rect.height / 2.0 - (y - self.cy) * s,
        )

    def screen_to_nm(self, px: float, py: float) -> tuple[float, float]:
        s = self.scale
        return (
            self.cx + (px - self.rect.x - self.rect.width / 2.0) / s,
            self.cy - (py - self.rect.y - self.rect.height / 2.0) / s,
        )

    def to_screen(self, latitude: float, longitude: float) -> tuple[float, float]:
        x, y = self.project(latitude, longitude)
        return self.nm_to_screen(x, y)

    def screen_to_latlon(self, px: float, py: float) -> tuple[float, float]:
        x, y = self.screen_to_nm(px, py)
        return self.projection.to_latlon(x, y)

    # ------------------------------------------------------------------

    def set_range(self, range_nm: float) -> None:
        self.range_nm = max(self.MIN_RANGE_NM, min(self.MAX_RANGE_NM, range_nm))

    def zoom_at(self, px: float, py: float, factor: float) -> None:
        """
        Zoom by `factor` (>1 zooms in) keeping the point under the
        cursor fixed.
        """

        before = self.screen_to_nm(px, py)
        self.set_range(self.range_nm / factor)
        after = self.screen_to_nm(px, py)
        self.cx += before[0] - after[0]
        self.cy += before[1] - after[1]

    def pan_pixels(self, dx: float, dy: float) -> None:
        s = self.scale
        self.cx -= dx / s
        self.cy += dy / s

    def center_on(self, latitude: float, longitude: float) -> None:
        self.cx, self.cy = self.project(latitude, longitude)

    def visible_bounds(self, margin_nm: float = 0.0) -> tuple[float, float, float, float]:
        half_w = self.range_nm / 2.0 + margin_nm
        half_h = self.rect.height / self.scale / 2.0 + margin_nm
        return (self.cx - half_w, self.cy - half_h, self.cx + half_w, self.cy + half_h)

    def contains_screen(self, px: float, py: float) -> bool:
        return self.rect.collidepoint(int(px), int(py))

    def nice_scale_step(self, target_px: float = 120.0) -> float:
        raw = target_px / self.scale
        exponent = math.floor(math.log10(raw))
        base = raw / 10 ** exponent
        for nice in (1.0, 2.0, 5.0, 10.0):
            if base <= nice:
                return nice * 10 ** exponent
        return 10.0 * 10 ** exponent
