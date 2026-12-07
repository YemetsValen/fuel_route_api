from __future__ import annotations

import functools
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from typing import Optional

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

_last_request_lock = threading.Lock()
_last_request_time = 0.0
_MIN_INTERVAL_SECONDS = 1.0
_DEFAULT_USER_AGENT = "FuelRouteAPI/1.0 (local development)"
_CITY_STATE_RE = re.compile(r"^\s*(.+?)\s*,\s*([A-Za-z]{2})\s*$")


@dataclass
class GeocodeResult:
    latitude: float
    longitude: float
    display_name: str


class GeocodingError(Exception):
    pass


def _nominatim_user_agent() -> str:
    user_agent = (settings.NOMINATIM_USER_AGENT or "").strip()
    if not user_agent or "example.com" in user_agent.lower():
        return _DEFAULT_USER_AGENT
    return user_agent


def _nominatim_headers() -> dict[str, str]:
    return {
        "User-Agent": _nominatim_user_agent(),
        "Accept": "application/json",
    }


def _throttle():
    global _last_request_time
    with _last_request_lock:
        elapsed = time.monotonic() - _last_request_time
        if elapsed < _MIN_INTERVAL_SECONDS:
            time.sleep(_MIN_INTERVAL_SECONDS - elapsed)
        _last_request_time = time.monotonic()


def load_geocode_cache() -> dict:
    path = settings.GEOCODE_CACHE_PATH
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    return {}


def save_geocode_cache(cache: dict) -> None:
    path = settings.GEOCODE_CACHE_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, indent=2, sort_keys=True)


_load_cache = load_geocode_cache
_save_cache = save_geocode_cache


def _parse_city_state(address: str) -> Optional[tuple[str, str]]:
    match = _CITY_STATE_RE.match(address.strip())
    if not match:
        return None
    return match.group(1).strip(), match.group(2).strip().upper()


def _search_nominatim(params: dict) -> list:
    _throttle()
    resp = requests.get(
        f"{settings.NOMINATIM_BASE_URL}/search",
        params=params,
        headers=_nominatim_headers(),
        timeout=settings.HTTP_TIMEOUT_SECONDS,
    )
    resp.raise_for_status()
    return resp.json()


def geocode_city_state(city: str, state: str, cache: Optional[dict] = None) -> Optional[GeocodeResult]:
    key = f"{city.strip().upper()}|{state.strip().upper()}"
    owns_cache = cache is None
    if cache is None:
        cache = _load_cache()

    if key in cache:
        entry = cache[key]
        if entry is None:
            return None
        return GeocodeResult(**entry)

    try:
        results = _search_nominatim(
            {
                "city": city,
                "state": state,
                "country": "USA",
                "format": "jsonv2",
                "limit": 1,
            }
        )
    except requests.RequestException as exc:
        # Not cached: a network blip must not mark the city as "not found" forever.
        logger.warning("Geocoding failed for %s, %s: %s", city, state, exc)
        return None

    if not results:
        cache[key] = None
        result = None
    else:
        top = results[0]
        result = GeocodeResult(
            latitude=float(top["lat"]),
            longitude=float(top["lon"]),
            display_name=top.get("display_name", f"{city}, {state}"),
        )
        cache[key] = {
            "latitude": result.latitude,
            "longitude": result.longitude,
            "display_name": result.display_name,
        }

    if owns_cache:
        _save_cache(cache)

    return result


@functools.lru_cache(maxsize=1024)  # Nominatim allows 1 request/s; repeated start/finish addresses cost nothing.
def geocode_address(free_text_address: str) -> GeocodeResult:
    parsed = _parse_city_state(free_text_address)
    if parsed:
        city, state = parsed
        result = geocode_city_state(city, state, cache=_load_cache())
        if result is not None:
            return result

    try:
        results = _search_nominatim(
            {
                "q": free_text_address,
                "countrycodes": "us",
                "format": "jsonv2",
                "limit": 1,
            }
        )
    except requests.RequestException as exc:
        raise GeocodingError(f"Geocoding service unavailable: {exc}") from exc

    if not results:
        raise GeocodingError(f"Could not geocode address: {free_text_address!r}")

    top = results[0]
    return GeocodeResult(
        latitude=float(top["lat"]),
        longitude=float(top["lon"]),
        display_name=top.get("display_name", free_text_address),
    )
