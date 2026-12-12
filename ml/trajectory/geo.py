"""
Vectorised geodesy matching knowledge.geodesy (haversine, initial
bearing, azimuthal equidistant projection; NM, degrees true).
"""

from __future__ import annotations

import math

import numpy as np

from knowledge.geodesy import EARTH_RADIUS_NM


def haversine_nm(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat, dlon = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return EARTH_RADIUS_NM * 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def aeq_xy(lat0: float, lon0: float, lat, lon) -> tuple[np.ndarray, np.ndarray]:
    """
    (x east, y north) in NM of points (lat, lon) in the azimuthal
    equidistant projection centred on (lat0, lon0).
    """

    p1 = math.radians(lat0)
    p2 = np.radians(np.asarray(lat, dtype=float))
    dlon = np.radians(np.asarray(lon, dtype=float) - lon0)
    dlat = p2 - p1
    a = np.sin(dlat / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dlon / 2) ** 2
    rng = EARTH_RADIUS_NM * 2.0 * np.arctan2(np.sqrt(a), np.sqrt(np.clip(1.0 - a, 0.0, None)))
    brg = np.arctan2(np.sin(dlon) * np.cos(p2), math.cos(p1) * np.sin(p2) - math.sin(p1) * np.cos(p2) * np.cos(dlon))
    return rng * np.sin(brg), rng * np.cos(brg)


def wrap_deg(angle):
    """Signed angle difference in (-180, 180]."""
    return (np.asarray(angle, dtype=float) + 180.0) % 360.0 - 180.0
