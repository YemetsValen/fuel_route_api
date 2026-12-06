from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import requests
from django.conf import settings


class RoutingError(Exception):
    pass


@dataclass
class Route:
    geometry: List[Tuple[float, float]]
    distance_miles: float
    duration_seconds: float


METERS_PER_MILE = 1609.344


def get_route(start: Tuple[float, float], finish: Tuple[float, float]) -> Route:
    (start_lat, start_lon), (finish_lat, finish_lon) = start, finish

    coords = f"{start_lon},{start_lat};{finish_lon},{finish_lat}"
    url = f"{settings.OSRM_BASE_URL}/route/v1/driving/{coords}"

    try:
        resp = requests.get(
            url,
            params={
                "overview": "full",
                "geometries": "geojson",
                "steps": "false",
                "alternatives": "false",
            },
            timeout=settings.HTTP_TIMEOUT_SECONDS,
        )
        # OSRM answers "no route" with HTTP 400 and a JSON body, so read the body instead of raise_for_status().
        data = resp.json()
    except (requests.RequestException, ValueError) as exc:
        raise RoutingError(f"Routing service unavailable: {exc}") from exc

    if data.get("code") != "Ok" or not data.get("routes"):
        raise RoutingError(f"No route found between {start} and {finish}: {data.get('message', data.get('code'))}")

    route = data["routes"][0]
    coordinates = route["geometry"]["coordinates"]
    geometry = [(lat, lon) for lon, lat in coordinates]

    return Route(
        geometry=geometry,
        distance_miles=route["distance"] / METERS_PER_MILE,
        duration_seconds=route["duration"],
    )
