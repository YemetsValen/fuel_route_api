from django.test import SimpleTestCase

from routing.services.optimizer import CandidateStation, RouteNotFeasible, plan_fuel_stops


def station(id, mile_marker, price):
    return CandidateStation(
        id=id,
        name=f"Station {id}",
        address="",
        city="Testville",
        state="TS",
        price_per_gallon=price,
        latitude=0.0,
        longitude=0.0,
        mile_marker=mile_marker,
    )


class PlanFuelStopsTests(SimpleTestCase):
    def test_no_stops_needed_when_within_range(self):
        candidates = [station(1, 100, 3.00)]
        plan = plan_fuel_stops(candidates, total_distance_miles=400, tank_range_miles=500, mpg=10)
        self.assertEqual(plan.stops, [])
        self.assertEqual(plan.total_cost, 0.0)

    def test_single_stop_fills_up_when_no_cheaper_station_ahead(self):
        candidates = [station(1, 400, 3.00)]
        plan = plan_fuel_stops(candidates, total_distance_miles=900, tank_range_miles=500, mpg=10)

        self.assertEqual(len(plan.stops), 1)
        stop = plan.stops[0]
        self.assertAlmostEqual(stop.gallons_purchased, 40.0, places=3)
        self.assertAlmostEqual(stop.cost, 120.0, places=2)

    def test_buys_minimum_when_cheaper_station_is_ahead(self):
        candidates = [station(1, 100, 2.00), station(2, 550, 1.50)]
        plan = plan_fuel_stops(candidates, total_distance_miles=1000, tank_range_miles=500, mpg=10)

        self.assertEqual(len(plan.stops), 2)
        first, second = plan.stops
        self.assertEqual(first.station.id, 1)
        self.assertAlmostEqual(first.gallons_purchased, 5.0, places=3)
        self.assertAlmostEqual(first.cost, 10.0, places=2)

        self.assertEqual(second.station.id, 2)
        # 450 miles left to the destination: buy exactly that, not a full tank.
        self.assertAlmostEqual(second.gallons_purchased, 45.0, places=3)
        self.assertAlmostEqual(second.cost, 67.5, places=2)

    def test_infeasible_when_gap_exceeds_range(self):
        candidates = [station(1, 600, 3.00)]
        with self.assertRaises(RouteNotFeasible):
            plan_fuel_stops(candidates, total_distance_miles=1000, tank_range_miles=500, mpg=10)

    def test_prefers_cheapest_reachable_station_first(self):
        candidates = [station(1, 100, 3.50), station(2, 450, 2.50)]
        plan = plan_fuel_stops(candidates, total_distance_miles=900, tank_range_miles=500, mpg=10)
        self.assertEqual(plan.stops[0].station.id, 2)

    def test_buys_only_what_is_needed_to_reach_destination(self):
        candidates = [station(1, 100, 4.00), station(2, 300, 2.00)]
        plan = plan_fuel_stops(candidates, total_distance_miles=700, tank_range_miles=500, mpg=10)
        self.assertEqual([s.station.id for s in plan.stops], [2])
        self.assertAlmostEqual(plan.total_gallons, 20.0, places=6)
        self.assertAlmostEqual(plan.total_cost, 40.0, places=6)

    def test_total_cost_is_sum_of_stop_costs(self):
        candidates = [station(1, 100, 4.00), station(2, 300, 2.00)]
        plan = plan_fuel_stops(candidates, total_distance_miles=700, tank_range_miles=500, mpg=10)
        self.assertAlmostEqual(plan.total_cost, sum(s.cost for s in plan.stops), places=6)
