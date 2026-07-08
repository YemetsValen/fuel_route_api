from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple, Union

from django.conf import settings

from routing.models import FuelStation
from routing.services import geo_utils
from routing.services.geocoding import GeocodingError, geocode_address
from routing.services.optimizer import CandidateStation, FuelPlan, RouteNotFeasible, plan_fuel_stops
from routing.services.routing_client import Route, RoutingError, get_route

LatLon = Tuple[float, float]


class RoutePlanningError(Exception):
    pass


@dataclass
class PlannedRoute:
    start: LatLon
    finish: LatLon
    route: Route
    fuel_plan: FuelPlan
    start_address: Optional[str] = None
    finish_address: Optional[str] = None


def _resolve_point(value: Union[str, LatLon], label: str) -> Tuple[LatLon, Optional[str]]:
    if isinstance(value, tuple):
        return value, None

    try:
        result = geocode_address(value)
    except GeocodingError as exc:
        raise RoutePlanningError(f"Could not resolve {label} location {value!r}: {exc}") from exc
    return (result.latitude, result.longitude), result.display_name


def plan_route(
    start: Union[str, LatLon],
    finish: Union[str, LatLon],
    tank_range_miles: Optional[float] = None,
    mpg: Optional[float] = None,
    corridor_miles: Optional[float] = None,
) -> PlannedRoute:
    tank_range_miles = tank_range_miles or settings.VEHICLE_RANGE_MILES
    mpg = mpg or settings.VEHICLE_MPG
    corridor_miles = corridor_miles or settings.FUEL_STOP_CORRIDOR_MILES

    start_point, start_display = _resolve_point(start, "start")
    finish_point, finish_display = _resolve_point(finish, "finish")

    try:
        route = get_route(start_point, finish_point)
    except RoutingError as exc:
        raise RoutePlanningError(str(exc)) from exc

    route_index = geo_utils.RouteIndex.build(route.geometry)

    min_lat, max_lat, min_lon, max_lon = route_index.bounding_box(padding_miles=corridor_miles)
    nearby_stations = FuelStation.objects.filter(
        latitude__gte=min_lat,
        latitude__lte=max_lat,
        longitude__gte=min_lon,
        longitude__lte=max_lon,
        latitude__isnull=False,
        longitude__isnull=False,
    )

    candidates: List[CandidateStation] = []
    for station in nearby_stations:
        dist, mile_marker, _ = route_index.nearest((station.latitude, station.longitude))
        if dist <= corridor_miles:
            candidates.append(
                CandidateStation(
                    id=station.id,
                    name=station.name,
                    address=station.address,
                    city=station.city,
                    state=station.state,
                    price_per_gallon=float(station.retail_price),
                    latitude=station.latitude,
                    longitude=station.longitude,
                    mile_marker=mile_marker,
                )
            )

    try:
        fuel_plan = plan_fuel_stops(
            candidates=candidates,
            total_distance_miles=route.distance_miles,
            tank_range_miles=tank_range_miles,
            mpg=mpg,
        )
    except RouteNotFeasible as exc:
        raise RoutePlanningError(str(exc)) from exc

    planned = PlannedRoute(
        start=start_point,
        finish=finish_point,
        route=route,
        fuel_plan=fuel_plan,
        start_address=start_display,
        finish_address=finish_display,
    )
    return planned
