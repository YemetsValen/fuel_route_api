from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Sequence


class RouteNotFeasible(Exception):
    pass


@dataclass
class CandidateStation:
    id: int
    name: str
    address: str
    city: str
    state: str
    price_per_gallon: float
    latitude: float
    longitude: float
    mile_marker: float


@dataclass
class FuelStop:
    station: CandidateStation
    mile_marker: float
    gallons_purchased: float
    cost: float


@dataclass
class FuelPlan:
    stops: List[FuelStop] = field(default_factory=list)
    total_distance_miles: float = 0.0
    total_gallons: float = 0.0
    total_cost: float = 0.0


def plan_fuel_stops(
    candidates: Sequence[CandidateStation],
    total_distance_miles: float,
    tank_range_miles: float,
    mpg: float,
) -> FuelPlan:
    stations = sorted(
        (s for s in candidates if 0 <= s.mile_marker <= total_distance_miles),
        key=lambda s: s.mile_marker,
    )

    plan = FuelPlan(total_distance_miles=total_distance_miles)

    position = 0.0
    fuel_range_remaining = tank_range_miles
    visited_ids = set()

    while True:
        distance_to_destination = total_distance_miles - position
        if fuel_range_remaining >= distance_to_destination - 1e-9:
            break

        reach_limit = position + fuel_range_remaining
        reachable = [
            s for s in stations
            if s.id not in visited_ids and position + 1e-9 < s.mile_marker <= reach_limit + 1e-9
        ]
        if not reachable:
            raise RouteNotFeasible(
                f"No fuel station within {tank_range_miles} miles of mile "
                f"{position:.1f} -- cannot safely continue toward the destination "
                f"({distance_to_destination:.1f} miles remaining)."
            )

        target = min(reachable, key=lambda s: s.price_per_gallon)
        travel_distance = target.mile_marker - position
        fuel_range_remaining -= travel_distance
        position = target.mile_marker
        visited_ids.add(target.id)

        lookahead_limit = position + tank_range_miles
        cheaper_ahead = [
            s for s in stations
            if s.id not in visited_ids
            and position < s.mile_marker <= lookahead_limit
            and s.price_per_gallon < target.price_per_gallon
        ]

        if cheaper_ahead:
            nearest_cheaper = min(cheaper_ahead, key=lambda s: s.mile_marker)
            needed_range = nearest_cheaper.mile_marker - position
            buy_range = max(0.0, needed_range - fuel_range_remaining)
        else:
            needed_range = min(tank_range_miles, total_distance_miles - position)
            buy_range = max(0.0, needed_range - fuel_range_remaining)

        gallons = buy_range / mpg
        cost = gallons * target.price_per_gallon

        fuel_range_remaining += buy_range
        plan.total_gallons += gallons
        plan.total_cost += cost
        plan.stops.append(
            FuelStop(station=target, mile_marker=position, gallons_purchased=gallons, cost=cost)
        )

    return plan
