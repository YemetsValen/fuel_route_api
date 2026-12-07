from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Sequence, Tuple

import numpy as np
from scipy.spatial import cKDTree

EARTH_RADIUS_MILES = 3958.8


def haversine_miles(p1: Tuple[float, float], p2: Tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, p1)
    lat2, lon2 = map(math.radians, p2)
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_MILES * math.asin(math.sqrt(a))


def cumulative_distances_miles(points: Sequence[Tuple[float, float]]) -> List[float]:
    distances = [0.0]
    for prev, curr in zip(points, points[1:]):
        distances.append(distances[-1] + haversine_miles(prev, curr))
    return distances


@dataclass
class RouteIndex:
    points: Sequence[Tuple[float, float]]
    cumulative_miles: List[float]
    _tree: cKDTree
    _mean_lat_rad: float

    @classmethod
    def build(cls, points: Sequence[Tuple[float, float]]) -> "RouteIndex":
        if len(points) < 2:
            raise ValueError("A route needs at least two points")

        mean_lat_rad = math.radians(sum(p[0] for p in points) / len(points))
        cos_lat = math.cos(mean_lat_rad)

        projected = [
            (lat * (math.pi / 180) * EARTH_RADIUS_MILES, lon * (math.pi / 180) * EARTH_RADIUS_MILES * cos_lat)
            for lat, lon in points
        ]
        tree = cKDTree(projected)
        cumulative = cumulative_distances_miles(points)
        return cls(points=points, cumulative_miles=cumulative, _tree=tree, _mean_lat_rad=mean_lat_rad)

    def nearest_many(self, points: Sequence[Tuple[float, float]]) -> Tuple[np.ndarray, np.ndarray]:
        """For each (lat, lon): miles to the closest route vertex and that vertex's mile marker, in one tree query."""
        projected = np.radians(np.asarray(points, dtype=float).reshape(-1, 2)) * EARTH_RADIUS_MILES
        projected[:, 1] *= math.cos(self._mean_lat_rad)
        dists, idx = self._tree.query(projected)
        return dists, np.asarray(self.cumulative_miles)[idx]

    @property
    def total_miles(self) -> float:
        return self.cumulative_miles[-1]

    def bounding_box(self, padding_miles: float) -> Tuple[float, float, float, float]:
        lats = [p[0] for p in self.points]
        lons = [p[1] for p in self.points]
        lat_pad = padding_miles / 69.0
        mean_lat = sum(lats) / len(lats)
        lon_pad = padding_miles / (69.0 * max(math.cos(math.radians(mean_lat)), 0.1))
        return (min(lats) - lat_pad, max(lats) + lat_pad, min(lons) - lon_pad, max(lons) + lon_pad)


def simplify(points: Sequence[Tuple[float, float]], tolerance_miles: float) -> List[Tuple[float, float]]:
    """Douglas-Peucker: keep only the vertices that move the line by more than tolerance_miles. Ends are kept."""
    if len(points) < 3:
        return list(points)
    latlon = np.asarray(points, dtype=float)
    xy = np.radians(latlon) * EARTH_RADIUS_MILES
    xy[:, 1] *= math.cos(math.radians(latlon[:, 0].mean()))
    keep = np.zeros(len(xy), dtype=bool)
    keep[[0, -1]] = True
    stack = [(0, len(xy) - 1)]
    while stack:
        a, b = stack.pop()
        if b - a < 2:
            continue
        seg = xy[b] - xy[a]
        rel = xy[a + 1 : b] - xy[a]
        length = math.hypot(seg[0], seg[1])
        if length == 0:
            dists = np.hypot(rel[:, 0], rel[:, 1])
        else:
            dists = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / length
        i = int(np.argmax(dists))
        if dists[i] > tolerance_miles:
            mid = a + 1 + i
            keep[mid] = True
            stack += [(a, mid), (mid, b)]
    return [p for p, k in zip(points, keep) if k]
