from django.test import SimpleTestCase

from routing.services import geo_utils


class HaversineTests(SimpleTestCase):
    def test_zero_distance_for_same_point(self):
        p = (41.8781, -87.6298)
        self.assertAlmostEqual(geo_utils.haversine_miles(p, p), 0.0, places=6)

    def test_known_distance_chicago_to_denver(self):
        chicago = (41.8781, -87.6298)
        denver = (39.7392, -104.9903)
        dist = geo_utils.haversine_miles(chicago, denver)
        self.assertTrue(880 < dist < 960, f"unexpected distance: {dist}")


class RouteIndexTests(SimpleTestCase):
    def test_cumulative_and_nearest(self):
        points = [(40.0, -90.0), (40.0, -89.0), (40.0, -88.0), (40.0, -87.0)]
        index = geo_utils.RouteIndex.build(points)

        self.assertAlmostEqual(index.cumulative_miles[0], 0.0, places=3)
        self.assertGreater(index.total_miles, 0)

        dist, mile_marker, idx = index.nearest((40.0, -89.0))
        self.assertLess(dist, 0.5)
        self.assertEqual(idx, 1)

    def test_bounding_box_contains_all_points(self):
        points = [(30.0, -100.0), (35.0, -95.0), (40.0, -90.0)]
        index = geo_utils.RouteIndex.build(points)
        min_lat, max_lat, min_lon, max_lon = index.bounding_box(padding_miles=10)
        for lat, lon in points:
            self.assertTrue(min_lat <= lat <= max_lat)
            self.assertTrue(min_lon <= lon <= max_lon)
