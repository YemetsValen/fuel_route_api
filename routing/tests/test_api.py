from unittest.mock import patch

from django.test import TestCase
from rest_framework.test import APIClient

from routing.models import FuelStation
from routing.services.routing_client import Route


def fake_straight_route(start, finish):
    n = 101
    points = [(40.0, -100.0 + i * (10.0 / (n - 1))) for i in range(n)]
    # 10 degrees of longitude at 40N is about 530 road miles.
    return Route(geometry=points, distance_miles=530.0, duration_seconds=3600 * 8)


class RoutePlanAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        FuelStation.objects.create(
            opis_id=1, name="Cheap Stop", address="", city="Midtown", state="XX",
            retail_price="2.500", latitude=40.0, longitude=-95.5,
        )
        FuelStation.objects.create(
            opis_id=2, name="Pricey Stop", address="", city="Startville", state="XX",
            retail_price="4.000", latitude=40.0, longitude=-99.9,
        )
        FuelStation.objects.create(
            opis_id=3, name="Off Route", address="", city="Nowhere", state="XX",
            retail_price="1.000", latitude=55.0, longitude=-95.5,
        )

    @patch("routing.services.route_planner.get_route", side_effect=fake_straight_route)
    def test_route_plan_with_explicit_coordinates_skips_geocoding(self, mock_get_route):
        with patch("routing.services.route_planner.geocode_address") as mock_geocode:
            response = self.client.post(
                "/api/route-plan/",
                {
                    "start_lat": 40.0, "start_lng": -100.0,
                    "finish_lat": 40.0, "finish_lng": -90.0,
                },
                format="json",
            )
            mock_geocode.assert_not_called()

        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()

        self.assertEqual(data["total_distance_miles"], 530.0)
        self.assertEqual(data["vehicle_mpg"], 10)
        self.assertEqual(data["tank_range_miles"], 500)

        # Full 500-mile tank at the start, so only the last 30 miles are bought, at the cheaper station.
        self.assertEqual([s["name"] for s in data["fuel_stops"]], ["Cheap Stop"])
        self.assertAlmostEqual(data["total_gallons"], 3.0, places=2)
        self.assertAlmostEqual(data["total_fuel_cost_usd"], 7.5, places=2)
        self.assertGreater(len(data["route_geometry"]), 0)

    @patch("routing.services.route_planner.get_route", side_effect=fake_straight_route)
    def test_map_view_renders_route_and_stops(self, mock_get_route):
        response = self.client.get(
            "/api/route-plan/map/",
            {"start_lat": 40.0, "start_lng": -100.0, "finish_lat": 40.0, "finish_lng": -90.0},
        )
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("leaflet", html)
        self.assertIn("Cheap Stop", html)
        mock_get_route.assert_called_once()

    def test_missing_start_and_finish_returns_400(self):
        response = self.client.post("/api/route-plan/", {}, format="json")
        self.assertEqual(response.status_code, 400)

    @patch(
        "routing.services.route_planner.get_route",
        return_value=Route(geometry=[(40.0, -95.5), (40.0, -95.5)], distance_miles=0.0, duration_seconds=0.0),
    )
    def test_same_start_and_finish_returns_empty_plan(self, _mock_get_route):
        response = self.client.post(
            "/api/route-plan/",
            {"start_lat": 40.0, "start_lng": -95.5, "finish_lat": 40.0, "finish_lng": -95.5},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["fuel_stops"], [])
