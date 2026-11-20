from __future__ import annotations

import json
import os

from ui.radar_view import RadarView

_DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
COASTLINE_FILE = os.path.join(_DATA_DIR, "coastline_ne10m.json")


class ProjectedPolyline:
    """
    Polyline pre-projected to scope NM coordinates with a bounding
    box for fast culling.
    """

    __slots__ = ("points", "bbox")

    def __init__(self, points: list[tuple[float, float]]) -> None:
        self.points = points
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        self.bbox = (min(xs), min(ys), max(xs), max(ys))

    def visible(self, bounds) -> bool:
        x0, y0, x1, y1 = bounds
        bx0, by0, bx1, by1 = self.bbox
        return not (bx1 < x0 or bx0 > x1 or by1 < y0 or by0 > y1)


def load_coastline(view: RadarView) -> list[ProjectedPolyline]:
    """
    Natural Earth 1:10m coastline (public domain), clipped to the
    region around the Korean peninsula.
    """

    if not os.path.exists(COASTLINE_FILE):
        return []

    with open(COASTLINE_FILE, encoding="utf-8") as handle:
        lines = json.load(handle)

    # Long coastlines are split into short chunks: better culling and
    # no huge off-screen coordinates passed to the renderer.
    polylines = []
    chunk = 120
    for line in lines:
        points = [view.project(lat, lon) for lat, lon in line]
        for start in range(0, len(points) - 1, chunk):
            part = points[start:start + chunk + 1]
            if len(part) >= 2:
                polylines.append(ProjectedPolyline(part))
    return polylines


def project_polygon(view: RadarView, polygon) -> ProjectedPolyline:
    points = [view.project(lat, lon) for lat, lon in polygon]
    points.append(points[0])
    return ProjectedPolyline(points)
