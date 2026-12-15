"""
Chart layers for the radar scope (published Korean airspace).

Layers can be toggled individually: routes, fixes, MOA, ACMI/AAR,
P/R/D, alert areas, TCA, CTR zones, runways, KADIZ/FIR, long-range
radar sites (operations.radar_sites), coast, grid.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

from knowledge.geodesy import destination
from knowledge.location import Location
from operations.chart import ChartData, load_chart
from ui import theme
from ui.geodata import ProjectedPolyline
from ui.labels import LabelPlacer, place_text
from ui.radar_view import RadarView

# key, label, default, keyboard digit
LAYERS = [
    ("ROUTES", "ROUTES", True, "1"),
    ("FIXES", "FIXES", False, "2"),
    ("MOA", "MOA", True, "3"),
    ("ACMI", "ACMI/AAR", True, "4"),
    ("PRD", "P/R/D", True, "5"),
    ("ALERT", "ALERT/HTA", False, "6"),
    ("TCA", "TCA", True, "7"),
    ("CTR", "CTR", False, "8"),
    ("RWY", "RUNWAY", True, "9"),
    ("ADIZ", "ADIZ/FIR", True, "0"),
    # long-range radar sites; click one for its coverage
    ("RADAR", "RADAR SITE", True, None),
    ("COAST", "COAST", True, None),
    ("GRID", "GRID", True, None),
    # names / altitude limits of airspace, routes and fixes (key T)
    ("LABELS", "T LABELS", False, None),
    # instructor overlay: the simulator's ground truth (loss of separation, own routes, score)
    ("INSTR", "INSTRUCTOR", False, None),
]


@dataclass
class Shape:
    identifier: str
    kind: str
    lines: list[ProjectedPolyline]
    label_xy: tuple[float, float]
    sublabel: str = ""
    dashed: bool = False


def _centroid(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (sum(xs) / len(xs), sum(ys) / len(ys))


class ChartLayers:
    def __init__(self, view: RadarView) -> None:
        self.view = view
        self.chart: ChartData = load_chart()
        self.enabled = {key: default for key, _label, default, _digit in LAYERS}
        self._rings: dict = {}
        self._project()

    # ------------------------------------------------------------------

    def _poly(self, latlon, closed=True) -> ProjectedPolyline:
        pts = [self.view.project(lat, lon) for lat, lon in latlon]
        if closed and pts:
            pts.append(pts[0])
        return ProjectedPolyline(pts)

    def _project(self) -> None:
        chart = self.chart
        self.areas: list[Shape] = []
        for area in chart.military_areas:
            lines = [self._poly(p) for p in area.polygons if len(p) >= 3]
            if not lines:
                continue
            kind = {"MOA": "MOA", "ACMI": "ACMI", "AAR": "ACMI"}.get(area.kind, "ALERT")
            self.areas.append(Shape(
                area.identifier, kind if area.kind != "AAR" else "AAR", lines,
                _centroid(lines[0].points[:-1]), area.limits_label(),
                dashed=area.kind == "AAR",
            ))
            self.areas[-1].layer = kind
        self.prd: list[Shape] = []
        for area in chart.prd:
            lines = [self._poly(p) for p in area.polygons if len(p) >= 3]
            if lines:
                shape = Shape(
                    area.identifier.replace("RK ", ""), area.kind, lines,
                    _centroid(lines[0].points[:-1]), area.limits_label(),
                )
                self.prd.append(shape)
        self.tca: list[Shape] = []
        for tca in chart.tcas:
            for sector in tca.sectors:
                line = self._poly(sector.polygon)
                self.tca.append(Shape(f"{tca.identifier} {sector.identifier}", "TCA", [line], _centroid(line.points[:-1])))
        self.tca_labels = []
        for tca in chart.tcas:
            pts = [p for s in tca.sectors for p in s.polygon]
            if pts:
                lat = max(p[0] for p in pts)
                lon = sum(p[1] for p in pts) / len(pts)
                self.tca_labels.append((tca.identifier, self.view.project(lat, lon)))
        self.zones: list[Shape] = []
        for zone in chart.zones:
            center = Location(*zone.center)
            pts = []
            for i in range(36):
                p = destination(center, i * 10.0, zone.radius_nm)
                pts.append((p.latitude, p.longitude))
            line = self._poly(pts)
            self.zones.append(Shape(zone.name, "CTR", [line], self.view.project(*zone.center)))
        self.routes = []
        self.fixes: dict[str, tuple[float, float]] = {}
        for route in chart.routes:
            for segment in route.segments:
                pts = [self.view.project(p.latitude, p.longitude) for p in segment]
                line = ProjectedPolyline(pts)
                mid = len(pts) // 2
                a, b = pts[max(0, mid - 1)], pts[mid]
                self.routes.append((route.identifier, line, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)))
                for p in segment:
                    self.fixes.setdefault(p.identifier, self.view.project(p.latitude, p.longitude))
        self.kadiz = self._poly(chart.kadiz) if chart.kadiz else None
        from operations.adiz import CADIZ_POLYGON, JADIZ_POLYGON_APPROX
        self.foreign_adiz = [
            ("JADIZ (approx)", self._poly(JADIZ_POLYGON_APPROX)),
            ("CADIZ", self._poly(CADIZ_POLYGON)),
        ]
        self.fir = self._poly(chart.fir) if chart.fir else None

    # ------------------------------------------------------------------

    def toggle(self, key: str) -> None:
        self.enabled[key] = not self.enabled[key]

    def key_for_digit(self, digit: str) -> str | None:
        for key, _label, _default, d in LAYERS:
            if d == digit:
                return key
        return None

    # ------------------------------------------------------------------

    def _lines(self, screen, polyline, color, width=1, dashed=False):
        to_screen = self.view.nm_to_screen
        pts = [to_screen(x, y) for x, y in polyline.points]
        if len(pts) < 2:
            return
        if not dashed:
            pygame.draw.lines(screen, color, False, pts, width)
            return
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            length = math.hypot(x2 - x1, y2 - y1)
            dashes = max(1, int(length / 8))
            for i in range(0, dashes, 2):
                a, b = i / dashes, min(1.0, (i + 1) / dashes)
                pygame.draw.line(
                    screen, color,
                    (x1 + (x2 - x1) * a, y1 + (y2 - y1) * a),
                    (x1 + (x2 - x1) * b, y1 + (y2 - y1) * b), width,
                )

    def draw_background(self, app, placer: LabelPlacer) -> None:
        """
        Everything below traffic: TCA, CTR, P/R/D, military areas,
        routes, fixes, KADIZ/FIR. Names and limits are drawn only when
        the LABELS layer is on, and never over other text.
        """

        screen = app.screen
        bounds = self.view.visible_bounds(5.0)
        r = self.view.range_nm
        font = app.font_tiny
        labels = self.enabled["LABELS"]

        def text(value, pos, color, anchor="center"):
            place_text(app, placer, value, pos, color, font, anchor)

        def visible(shape):
            return any(line.visible(bounds) for line in shape.lines)

        if self.enabled["TCA"]:
            for shape in self.tca:
                if visible(shape):
                    for line in shape.lines:
                        self._lines(screen, line, theme.TCA)
            if labels and r <= 500:
                for name, (x, y) in self.tca_labels:
                    sx, sy = self.view.nm_to_screen(x, y)
                    text(name, (sx, sy - 12), theme.TCA)

        if self.enabled["CTR"] and r <= 600:
            for shape in self.zones:
                if visible(shape):
                    for line in shape.lines:
                        self._lines(screen, line, theme.CTR, dashed=True)

        if self.enabled["PRD"]:
            colors = {"PROHIBITED": theme.PROHIBITED, "RESTRICTED": theme.RESTRICTED, "DANGER": theme.DANGER}
            for shape in self.prd:
                if not visible(shape):
                    continue
                color = colors.get(shape.kind, theme.RESTRICTED)
                for line in shape.lines:
                    self._lines(screen, line, color, 1)
                if labels and r <= 300:
                    sx, sy = self.view.nm_to_screen(*shape.label_xy)
                    text(shape.identifier, (sx, sy), color)
                    if r <= 150 and shape.sublabel:
                        text(shape.sublabel, (sx, sy + 10), color)

        for shape in self.areas:
            layer = getattr(shape, "layer", "ALERT")
            if layer == "MOA" and not self.enabled["MOA"]:
                continue
            if layer in ("ACMI", "AAR") and not self.enabled["ACMI"]:
                continue
            if layer == "ALERT" and not self.enabled["ALERT"]:
                continue
            if not visible(shape):
                continue
            color = {
                "MOA": theme.CHART_MOA, "ACMI": theme.CHART_ACMI,
                "AAR": theme.CHART_AAR, "ALERT": theme.CHART_ALERT,
            }.get(shape.kind, theme.CHART_ALERT)
            for line in shape.lines:
                self._lines(screen, line, color, 1, dashed=shape.dashed or shape.kind == "ACMI")
            if labels and r <= 700:
                sx, sy = self.view.nm_to_screen(*shape.label_xy)
                text(shape.identifier, (sx, sy - 5), color)
                if r <= 350 and shape.sublabel:
                    text(shape.sublabel, (sx, sy + 6), color)

        if self.enabled["ROUTES"]:
            for ident, line, mid in self.routes:
                if not line.visible(bounds):
                    continue
                self._lines(screen, line, theme.ROUTE)
                if labels and r <= 500:
                    sx, sy = self.view.nm_to_screen(*mid)
                    text(ident, (sx, sy), theme.ROUTE_LABEL)

        if self.enabled["FIXES"] and r <= 200:
            for ident, (x, y) in self.fixes.items():
                sx, sy = self.view.nm_to_screen(x, y)
                if not self.view.contains_screen(sx, sy):
                    continue
                pygame.draw.polygon(screen, theme.FIX_COLOR, [(sx, sy - 2), (sx - 2, sy + 2), (sx + 2, sy + 2)], 1)
                if labels and r <= 120:
                    text(ident, (sx + 4, sy - 2), theme.FIX_COLOR, "topleft")

        if self.enabled["ADIZ"]:
            if self.fir is not None and self.fir.visible(bounds):
                self._lines(screen, self.fir, theme.FIR)
            if self.kadiz is not None and self.kadiz.visible(bounds):
                self._lines(screen, self.kadiz, theme.ADIZ, dashed=True)
                if labels:
                    x, y = self.kadiz.points[0]
                    sx, sy = self.view.nm_to_screen(x, y)
                    text("KADIZ", (sx + 6, sy + 4), theme.ADIZ, "topleft")
            for name, poly in self.foreign_adiz:
                if poly is None or not poly.visible(bounds):
                    continue
                self._lines(screen, poly, theme.ADIZ_FOREIGN, dashed=True)
                if labels:
                    x, y = poly.points[0]
                    sx, sy = self.view.nm_to_screen(x, y)
                    text(name, (sx + 6, sy + 4), theme.ADIZ_FOREIGN, "topleft")

    # ------------------------------------------------------------------

    def draw_runways(self, app, placer: LabelPlacer) -> None:
        """Runways of the chart; a base's runway in use and wind from the core's AerodromeState (app.runways, 0-4d)."""
        if not self.enabled["RWY"]:
            return
        screen = app.screen
        r = self.view.range_nm
        font = app.font_tiny
        labels = self.enabled["LABELS"]
        airspace = app.airspace
        bases_by_icao = {b.icao: b for b in airspace.bases.values() if b.icao} if airspace is not None else {}
        runways = app.runways()

        for icao, aerodrome in self.chart.aerodromes.items():
            ax, ay = self.view.to_screen(aerodrome.location.latitude, aerodrome.location.longitude)
            if not self.view.contains_screen(ax, ay):
                continue
            base = bases_by_icao.get(icao)
            state = runways.get(base.identifier) if base is not None else None
            active = state.active if state is not None else None
            active_idents = set(active.idents) if active else set()

            for runway in aerodrome.runways:
                is_active = runway.le_ident in active_idents or runway.he_ident in active_idents
                color = theme.RUNWAY_ACTIVE if is_active else theme.RUNWAY
                p1 = self.view.to_screen(runway.le.latitude, runway.le.longitude)
                p2 = self.view.to_screen(runway.he.latitude, runway.he.longitude)
                length = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                if length < 10:
                    # schematic bar so the runway direction stays readable
                    heading = math.radians(runway.le_heading)
                    dx, dy = math.sin(heading) * 5, -math.cos(heading) * 5
                    p1, p2 = (ax - dx, ay - dy), (ax + dx, ay + dy)
                pygame.draw.line(screen, color, p1, p2, 2 if is_active else 1)

            if active is not None:
                # departure direction arrow + extended centreline
                heading = math.radians(active.heading_true)
                ux, uy = math.sin(heading), -math.cos(heading)
                end = active.ends[0]
                ex, ey = self.view.to_screen(end.latitude, end.longitude)
                if math.hypot(ex - ax, ey - ay) < 8:
                    ex, ey = ax + ux * 8, ay + uy * 8
                length_px = max(10.0, 3.0 * self.view.scale)
                tip = (ex + ux * length_px, ey + uy * length_px)
                self._dash(screen, (ex, ey), tip, theme.RUNWAY_ACTIVE)
                left = (tip[0] - ux * 5 - uy * 3, tip[1] - uy * 5 + ux * 3)
                right = (tip[0] - ux * 5 + uy * 3, tip[1] - uy * 5 - ux * 3)
                pygame.draw.polygon(screen, theme.RUNWAY_ACTIVE, [tip, left, right])

            if base is not None and r <= 900:
                # minimal label: ICAO + active runway (wind with LABELS)
                rwy = ""
                if state is not None and active is not None:
                    rwy = " " + active.idents[0] + ("*" if state.manual else "")
                    if labels:
                        rwy += f" {state.wind.label()}"
                mine = base.wao_position == app.position
                color = theme.RUNWAY_ACTIVE if mine else theme.BASE
                for dx, dy, anchor in ((7, -5, "midleft"), (-7, -5, "midright"), (7, 6, "midleft"), (-7, 6, "midright")):
                    if place_text(app, placer, icao + rwy, (ax + dx, ay + dy), color, font, anchor):
                        break
            elif labels and r <= 300:
                place_text(app, placer, icao, (ax + 6, ay - 6), theme.RUNWAY, font)

    # ------------------------------------------------------------------
    # Radar sites
    # ------------------------------------------------------------------

    def _ring(self, site, radius_nm: float) -> ProjectedPolyline:
        key = (site.code, site.latitude, site.longitude, round(radius_nm, 1))
        ring = self._rings.get(key)
        if ring is None:
            centre = Location(site.latitude, site.longitude)
            points = []
            for i in range(121):
                p = destination(centre, i * 3.0, radius_nm)
                points.append(self.view.project(p.latitude, p.longitude))
            ring = self._rings[key] = ProjectedPolyline(points)
        return ring

    def draw_radar_sites(self, app, placer: LabelPlacer, sites, selected=None, highlight: str | None = None) -> None:
        """
        Radar site symbols (diamond) with their codes. The selected site
        also shows its instrumented range and the radar horizon for
        targets at 10 000 ft and 3 000 ft (4/3 earth, no terrain).
        """

        screen = app.screen
        font = app.font_tiny
        area = self.view.rect.inflate(40, 40)
        if selected is not None:
            bounds = self.view.visible_bounds(5.0)
            rings = [(selected.range_nm, f"{selected.range_nm:.0f} NM", True)]
            for altitude in (10000.0, 3000.0):
                radius = min(selected.range_nm, selected.horizon_nm(altitude))
                rings.append((radius, f"{altitude / 1000:.0f}k ft {radius:.0f} NM", False))
            for radius, label, dashed in rings:
                ring = self._ring(selected, radius)
                if not ring.visible(bounds):
                    continue
                self._lines(screen, ring, theme.RADAR_COVER, 1, dashed=dashed)
                # label on the first point of the ring that is on the scope
                centre = Location(selected.latitude, selected.longitude)
                for bearing in (0.0, 180.0, 90.0, 270.0, 45.0, 135.0, 225.0, 315.0):
                    p = destination(centre, bearing, radius)
                    nx, ny = self.view.to_screen(p.latitude, p.longitude)
                    if self.view.rect.inflate(-30, -30).collidepoint(nx, ny) and place_text(
                        app, placer, label, (nx, ny - 2), theme.RADAR_COVER, font, "midbottom"
                    ):
                        break
        for site in sites:
            sx, sy = self.view.to_screen(site.latitude, site.longitude)
            if not area.collidepoint(sx, sy):
                continue
            lit = site.code == highlight or (selected is not None and site.code == selected.code)
            diamond = [(sx, sy - 5), (sx + 5, sy), (sx, sy + 5), (sx - 5, sy)]
            if lit:
                pygame.draw.polygon(screen, theme.RADAR_SITE, diamond)
                pygame.draw.circle(screen, theme.RADAR_SITE, (int(sx), int(sy)), 9, 1)
            else:
                pygame.draw.polygon(screen, theme.RADAR_SITE, diamond, 1)
                pygame.draw.circle(screen, theme.RADAR_SITE, (int(sx), int(sy)), 1)
            label = site.code
            if selected is not None and site.code == selected.code:
                label = f"{site.code} {site.name_en or site.name}  {site.rotation_s:.0f}s {site.range_nm:.0f}NM"
            for dx, dy, anchor in ((8, 0, "midleft"), (-8, 0, "midright"), (0, -8, "midbottom"), (0, 8, "midtop")):
                if place_text(app, placer, label, (sx + dx, sy + dy), theme.RADAR_SITE, font, anchor):
                    break

    def dashed_line(self, screen, color, a, b, width: int = 1, dash_px: int = 6) -> None:
        x1, y1 = a
        x2, y2 = b
        length = math.hypot(x2 - x1, y2 - y1)
        dashes = max(1, int(length / dash_px))
        for i in range(0, dashes, 2):
            s, e = i / dashes, min(1.0, (i + 1) / dashes)
            pygame.draw.line(screen, color, (x1 + (x2 - x1) * s, y1 + (y2 - y1) * s),
                             (x1 + (x2 - x1) * e, y1 + (y2 - y1) * e), width)

    def _dash(self, screen, a, b, color):
        x1, y1 = a
        x2, y2 = b
        length = math.hypot(x2 - x1, y2 - y1)
        dashes = max(1, int(length / 6))
        for i in range(0, dashes, 2):
            s, e = i / dashes, min(1.0, (i + 1) / dashes)
            pygame.draw.line(screen, color, (x1 + (x2 - x1) * s, y1 + (y2 - y1) * s),
                             (x1 + (x2 - x1) * e, y1 + (y2 - y1) * e), 1)
