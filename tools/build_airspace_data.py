"""
Build operations/data/kr_airspace.json from the Korean eAIP.

Input : operations/data/source/eaip_kr_<date>_enr.json
        (raw HTML of ENR 2.1, 3.1, 3.3, 5.1, 5.2 ... collected from
        https://aim.koca.go.kr/eaipPub/ with the built-in browser)
Output: operations/data/kr_airspace.json

    pip install beautifulsoup4 lxml
    python -m tools.build_airspace_data

Amended text marked as deleted (class AmdtDeleted) is removed.
Arcs are interpolated around their centre; areas described as
"outlines of circles" are approximated by their convex hull.
Everything else that cannot be parsed is reported, not guessed.
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
import sys
import warnings

from knowledge.geodesy import destination, distance_nm, initial_bearing_deg
from knowledge.location import Location

SOURCE_GLOB = os.path.join("operations", "data", "source", "eaip_kr_*_enr.json")
OUTPUT = os.path.join("operations", "data", "kr_airspace.json")

COORD = r"(\d{4,6}(?:\.\d+)?)\s*([NS])\s*(\d{5,7}(?:\.\d+)?)\s*([EW])"
COORD_RE = re.compile(COORD)
CIRCLE_RE = re.compile(
    r"(?:circle|semicircle)[^0-9]{0,40}?(?:radius(?: of)?\s*([\d.]+)\s*(?:NM|miles?|nm)|([\d.]+)\s*NM\s*in diameter|([\d.]+)\s*NM radius)"
    r"[^0-9]{0,40}?" + COORD,
    re.IGNORECASE,
)
ARC_RE = re.compile(
    r"(clockwise|counter[- ]?clockwise|anti[- ]?clockwise)?[^0-9]{0,20}([\d.]+)\s*NM\s*arc"
    r"(?:\s*(North|South|East|West)\s*of\s*([A-Za-z]+)[A-Za-z ]*?(?=-|$))?"
    r"(?:[^0-9]{0,30}?centered (?:on|at)\s*" + COORD + r")?",
    re.IGNORECASE,
)

# Aerodrome reference points used by arcs written as "... Arc South of Gimpo Airport"
ARC_CENTERS = {
    "GIMPO": (37.5583, 126.791),
    "INCHEON": (37.4691, 126.4510),
    "GIMHAE": (35.1795, 128.9380),
    "JEJU": (33.5121, 126.4925),
    "DAEGU": (35.8944, 128.6570),
    "CHEONGJU": (36.7156, 127.5003),
    "GWANGJU": (35.1232, 126.8054),
    "OSAN": (37.0915, 127.0294),
}


def dms(value: str, hemi: str) -> float:
    is_lat = hemi in "NS"
    head = 2 if is_lat else 3
    whole, _, frac = value.partition(".")
    degrees = int(whole[:head])
    rest = whole[head:]
    minutes = int(rest[:2]) if len(rest) >= 2 else 0
    seconds = float(rest[2:] + ("." + frac if frac else "")) if len(rest) > 2 else 0.0
    if len(rest) == 2 and frac:
        minutes += float("0." + frac)
    result = degrees + minutes / 60.0 + seconds / 3600.0
    return -result if hemi in "SW" else result


def coord(match_groups) -> tuple[float, float]:
    lat_v, lat_h, lon_v, lon_h = match_groups
    return (round(dms(lat_v, lat_h), 6), round(dms(lon_v, lon_h), 6))


def circle(center, radius_nm, n=36):
    c = Location(*center)
    pts = []
    for i in range(n):
        p = destination(c, 360.0 * i / n, radius_nm)
        pts.append((round(p.latitude, 5), round(p.longitude, 5)))
    return pts


def arc(start, end, center, clockwise: bool | None, side: str | None, step_deg=5.0):
    c = Location(*center)
    r = (distance_nm(c, Location(*start)) + distance_nm(c, Location(*end))) / 2.0
    a0 = initial_bearing_deg(c, Location(*start))
    a1 = initial_bearing_deg(c, Location(*end))
    cw = (a1 - a0) % 360.0
    ccw = (a0 - a1) % 360.0
    if clockwise is None:
        if side:
            target = {"NORTH": 0.0, "EAST": 90.0, "SOUTH": 180.0, "WEST": 270.0}[side.upper()]
            mid_cw = (a0 + cw / 2.0) % 360.0
            diff = abs((mid_cw - target + 180.0) % 360.0 - 180.0)
            clockwise = diff <= 90.0
        else:
            clockwise = cw <= ccw
    sweep = cw if clockwise else -ccw
    steps = max(2, int(abs(sweep) / step_deg))
    pts = []
    for i in range(1, steps):
        b = a0 + sweep * i / steps
        p = destination(c, b % 360.0, r)
        pts.append((round(p.latitude, 5), round(p.longitude, 5)))
    return pts


def convex_hull(points):
    pts = sorted(set(points))
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower, upper = [], []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def corridor(a, b, half_width_nm):
    la, lb = Location(*a), Location(*b)
    brg = initial_bearing_deg(la, lb)
    pts = []
    for p, side in ((la, 90.0), (lb, 90.0), (lb, -90.0), (la, -90.0)):
        q = destination(p, (brg + side) % 360.0, half_width_nm)
        pts.append((round(q.latitude, 5), round(q.longitude, 5)))
    return pts


def parse_lateral(text: str, warnings_out: list, name: str):
    """
    Return a list of polygons [(lat, lon), ...] and a flag 'approx'.
    """

    text = text.replace("–", "-")
    approx = False

    m = re.search(r"([\d.]+)\s*NM either side of (?:the )?center ?line", text, re.IGNORECASE)
    if m:
        pts = [coord(g.groups()) for g in COORD_RE.finditer(text)]
        if len(pts) >= 2:
            return [corridor(pts[0], pts[1], float(m.group(1)))], False

    circles = list(CIRCLE_RE.finditer(text))
    centers = re.findall(r"[Cc]enter\s*\d\s*:\s*" + COORD, text)
    if centers:
        rad = re.search(r"radius\s*of\s*([\d.]+)\s*(?:NM|miles?)", text, re.IGNORECASE)
        radius = float(rad.group(1)) if rad else 2.0
        pts = []
        for c in centers:
            pts += circle(coord(c), radius)
        return [convex_hull(pts)], True

    if circles and not re.search(r"semicircle", text, re.IGNORECASE):
        polys = []
        for m in circles:
            radius = m.group(1) or m.group(3)
            if radius is None and m.group(2):
                radius = float(m.group(2)) / 2.0
            polys.append(circle(coord(m.groups()[3:7]), float(radius)))
        return polys, False

    # Sequential parse: coordinates, arcs, "to the beginning"
    tokens = []
    pos = 0
    pattern = re.compile(
        "(?P<arc>" + ARC_RE.pattern + ")|(?P<coord>" + COORD + ")|(?P<close>to the beginning)",
        re.IGNORECASE,
    )
    for m in pattern.finditer(text):
        if m.group("coord") and not m.group("arc"):
            tokens.append(("pt", coord(COORD_RE.match(m.group("coord")).groups())))
        elif m.group("arc"):
            am = ARC_RE.match(m.group("arc"))
            direction = am.group(1)
            clockwise = None
            if direction:
                clockwise = not re.match(r"(counter|anti)", direction, re.IGNORECASE)
            center = None
            if am.group(5):
                center = coord(am.groups()[4:8])
            elif am.group(4):
                center = ARC_CENTERS.get(am.group(4).upper())
            if center is None:
                approx = True
                warnings_out.append(f"{name}: arc without centre -> straight line")
                continue
            tokens.append(("arc", (center, clockwise, am.group(3))))
        elif m.group("close"):
            tokens.append(("close", None))

    polys, current = [], []
    pending_arc = None
    for kind, value in tokens:
        if kind == "pt":
            if pending_arc is not None and current:
                center, clockwise, side = pending_arc
                current.extend(arc(current[-1], value, center, clockwise, side))
                pending_arc = None
            if current and len(current) > 2 and value == current[0]:
                polys.append(current)
                current = []
                continue
            current.append(value)
        elif kind == "arc":
            pending_arc = value
        elif kind == "close":
            if pending_arc is not None and current:
                center, clockwise, side = pending_arc
                current.extend(arc(current[-1], current[0], center, clockwise, side))
                pending_arc = None
            if len(current) >= 3:
                polys.append(current)
            current = []
    if len(current) >= 3:
        polys.append(current)
    elif current:
        warnings_out.append(f"{name}: dangling points {current}")
    if re.search(r"along the|semicircle|following the", text, re.IGNORECASE):
        approx = True
    return polys, approx


def parse_altitude(text: str):
    """
    'FL 400 / 10 000 ft AMSL' -> (40000, 10000). Returns (None, None)
    if not parseable (e.g. 'By NOTAM').
    """

    def one(part):
        part = part.strip().upper()
        if not part:
            return None
        if "UNL" in part:
            return 99900.0
        if re.match(r"^(GND|SFC)", part):
            return 0.0
        fl = re.search(r"FL\s*(\d{2,3})", part)
        if fl:
            return float(fl.group(1)) * 100.0
        num = re.search(r"(\d[\d ]*\d|\d)", part)
        if num:
            return float(num.group(1).replace(" ", ""))
        return None

    m = re.search(r"([^/]{1,40})/([^/]{1,40})", text)
    if not m:
        return (None, None)
    return (one(m.group(1)), one(m.group(2)))


def soup(html):
    from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
    s = BeautifulSoup(html, "lxml")
    for el in s.find_all(class_=re.compile("AmdtDeleted")):
        el.decompose()
    return s


def cells(tr):
    return [
        re.sub(r"\s+", " ", td.get_text(" ", strip=True))
        for td in tr.find_all(["td", "th"], recursive=False)
    ]


# ----------------------------------------------------------------------


def classify_52(name: str, remarks: str) -> str:
    upper = name.upper()
    if upper.startswith("MOA"):
        return "MOA"
    if upper.startswith("ACMI"):
        return "ACMI"
    if upper.startswith("HTA"):
        return "HTA"
    if upper.startswith("RK A"):
        return "ALERT"
    if "REFUEL" in remarks.upper():
        return "AAR"
    return "OTHER"


def parse_enr52(html, warn):
    areas = []
    kadiz = None
    last = None
    for tr in soup(html).find_all("tr"):
        c = cells(tr)
        if len(c) < 2 or not COORD_RE.search(" ".join(c)):
            continue
        first = c[0]
        if first.upper().startswith("KOREA ADIZ"):
            polys, _ = parse_lateral(first + " to the beginning", warn, "KADIZ")
            kadiz = polys[0] if polys else None
            continue
        has_name = not COORD_RE.match(first) and not re.match(r"^A circle", first)
        if has_name and COORD_RE.search(first):
            idx = COORD_RE.search(first).start()
            cm = CIRCLE_RE.search(first)
            if cm and cm.start() < idx:
                idx = cm.start()
            ca = re.search(r"\d+(?:\.\d+)?\s*NM either side|A circle|Area connecting", first, re.IGNORECASE)
            if ca and ca.start() < idx:
                idx = ca.start()
            name, lateral = first[:idx].strip(), first[idx:]
            rest = c[1:]
        elif has_name and len(c) >= 3:
            name, lateral, rest = first, c[1], c[2:]
        else:
            name, lateral, rest = None, first, c[1:]
        polys, approx = parse_lateral(lateral, warn, name or (last or {}).get("name", "?"))
        layers = []
        remarks = ""
        for part in rest:
            alt = parse_altitude(part)
            if alt != (None, None) and re.search(r"FL|ft|GND|SFC|AMSL|AGL|\d{3}", part, re.IGNORECASE) and len(part) < 80:
                layers.append(alt)
            else:
                remarks = (remarks + " " + part).strip()
        if name is None and last is not None:
            last["polygons"] += polys
            for layer in layers:
                if layer not in last["layers"]:
                    last["layers"].append(layer)
            continue
        if not polys:
            warn.append(f"ENR5.2 {name}: no geometry")
            continue
        id_match = re.match(r"^(MOA \S+|ACMI \S+|HTA \S+|RK A\S+)\s*(.*)$", name)
        identifier, long_name = (id_match.group(1), id_match.group(2)) if id_match else (name, "")
        area = {
            "id": identifier,
            "name": long_name,
            "kind": classify_52(name, remarks),
            "polygons": polys,
            "layers": layers,
            "remarks": remarks[:200],
            "approx": approx,
        }
        areas.append(area)
        last = area
    return kadiz, areas


def parse_enr51(html, warn):
    areas = []
    for tr in soup(html).find_all("tr"):
        c = cells(tr)
        if len(c) < 2:
            continue
        first = c[0]
        m = re.match(r"^RK\s*([PRD])\s*(\d+[A-Z]?)\s*(.*)$", first)
        if not m:
            continue
        kind, number, body = m.groups()
        idx = len(body)
        for pat in (COORD_RE, re.compile(r"(A |An )?(semi)?circle|Area connecting|The area", re.IGNORECASE)):
            mm = pat.search(body)
            if mm:
                idx = min(idx, mm.start())
        name = body[:idx].strip()
        lateral = body[idx:]
        polys, approx = parse_lateral(lateral, warn, f"RK {kind}{number}")
        if not polys:
            warn.append(f"ENR5.1 RK {kind}{number}: no geometry")
            continue
        areas.append({
            "id": f"RK {kind}{number}",
            "name": name,
            "kind": {"P": "PROHIBITED", "R": "RESTRICTED", "D": "DANGER"}[kind],
            "polygons": polys,
            "layers": [parse_altitude(c[1])],
            "remarks": (c[2] if len(c) > 2 else "")[:200],
            "approx": approx,
        })
    return areas


def parse_enr21(html, warn):
    fir = None
    tcas = []
    zones = {}
    current = None
    for tr in soup(html).find_all("tr"):
        c = cells(tr)
        if not c:
            continue
        joined = " ".join(c)
        if c[0].startswith("Incheon FIR") and fir is None:
            polys, _ = parse_lateral(c[0].split("UNL")[0] + " to the beginning", warn, "FIR")
            fir = polys[0] if polys else None
            continue
        m = re.match(r"^(.*?Terminal Control Area)\s*(.*)$", c[0])
        body = c[0]
        if m:
            current = {"id": m.group(1).replace(" Terminal Control Area", " TCA").strip(), "sectors": []}
            tcas.append(current)
            body = m.group(2)
        sm = re.match(r"^(T\s*\d+)\s+(.*)$", body)
        if current is not None and sm:
            sector, text = sm.groups()
            last_coord = list(COORD_RE.finditer(text))
            tail = text[last_coord[-1].end():] if last_coord else ""
            polys, approx = parse_lateral(text, warn, f"{current['id']} {sector}")
            for poly in polys:
                current["sectors"].append({
                    "id": sector.replace(" ", ""),
                    "polygon": poly,
                    "layers": [parse_altitude(tail)],
                    "approx": approx,
                })
        for zm in re.finditer(
            r"([A-Z][A-Za-z]+(?: [A-Z][a-z]+)?)\s+(\d+(?:\.\d+)?)\s*NM(?:\([^)]*\))?\s*radius of\s*" + COORD,
            joined,
        ):
            zname = zm.group(1).split()[-1]
            radius = float(zm.group(2))
            key = (zname, radius)
            if key not in zones:
                zones[key] = {
                    "id": f"{zname} {radius:g}NM",
                    "name": zname,
                    "radius_nm": radius,
                    "center": coord(zm.groups()[2:6]),
                }
    return fir, tcas, list(zones.values())


def parse_routes(html, warn, source):
    routes = []
    current = None
    for tr in soup(html).find_all("tr"):
        c = cells(tr)
        if not c:
            continue
        m = re.match(r"^([A-Z]{1,2}\d{1,4}[A-Z]?)\b", c[0])
        if m and (len(c) <= 3) and ("Route availability" in " ".join(c) or "RNAV" in c[0] or len(c) == 2):
            current = {"id": m.group(1), "source": source, "points": []}
            routes.append(current)
            continue
        if current is None:
            continue
        for i, cell in enumerate(c):
            cm = COORD_RE.fullmatch(cell.strip())
            if cm and i > 0:
                name = re.sub(r"\(FIR BDRY\)", "", c[i - 1]).strip()
                nm = re.search(r"\(([A-Z]{2,3})\)", name)
                ident = nm.group(1) if nm else name.split()[0] if name else "?"
                point = {"id": ident, "lat": coord(cm.groups())[0], "lon": coord(cm.groups())[1]}
                if not current["points"] or current["points"][-1]["id"] != ident:
                    current["points"].append(point)
                break
    merged = {}
    for route in routes:
        if len(route["points"]) < 2:
            continue
        merged.setdefault(route["id"], []).append([
            [p["id"], round(p["lat"], 5), round(p["lon"], 5)] for p in route["points"]
        ])
    return [{"id": k, "source": source, "segments": v} for k, v in sorted(merged.items())]


def main() -> None:
    files = sorted(glob.glob(SOURCE_GLOB))
    if not files:
        sys.exit(f"no source file matching {SOURCE_GLOB}")
    source = json.load(open(files[-1], encoding="utf-8"))
    pages = source["pages"]
    warn: list[str] = []

    fir, tcas, zones = parse_enr21(pages["KR-ENR-2.1-en-GB.html"], warn)
    kadiz, mil_areas = parse_enr52(pages["KR-ENR-5.2-en-GB.html"], warn)
    prd = parse_enr51(pages["KR-ENR-5.1-en-GB.html"], warn)
    routes = parse_routes(pages["KR-ENR-3.1-en-GB.html"], warn, "ENR 3.1")
    routes += parse_routes(pages["KR-ENR-3.3-en-GB.html"], warn, "ENR 3.3")

    data = {
        "source": source.get("source"),
        "notes": [
            "Parsed from the public Korean eAIP; deleted amendment text removed.",
            "Arcs interpolated; areas built from several circles are convex hulls (approx=true).",
            "Not for operational use.",
        ],
        "fir": fir,
        "kadiz": kadiz,
        "tcas": tcas,
        "zones": zones,
        "military_areas": mil_areas,
        "prd": prd,
        "routes": routes,
        "warnings": warn,
    }
    with open(OUTPUT, "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))

    print(f"FIR {len(fir or [])} pts, KADIZ {len(kadiz or [])} pts")
    print(f"TCA {len(tcas)} ({sum(len(t['sectors']) for t in tcas)} sectors), zones {len(zones)}")
    kinds = {}
    for a in mil_areas:
        kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
    print(f"ENR5.2 areas {len(mil_areas)} {kinds}")
    print(f"ENR5.1 P/R/D {len(prd)}")
    print(f"routes {len(routes)}")
    print(f"warnings {len(warn)}")
    for w in warn[:40]:
        print("  ", w)
    print(f"-> {OUTPUT} ({os.path.getsize(OUTPUT) // 1024} KB)")


if __name__ == "__main__":
    main()
