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

        dists, miles = index.nearest_many([(40.0, -89.0), (40.05, -87.0)])
        self.assertLess(dists[0], 0.5)
        self.assertAlmostEqual(miles[0], index.cumulative_miles[1], places=6)
        self.assertAlmostEqual(dists[1], 3.45, delta=0.1)  # 0.05 deg of latitude off the last vertex
        self.assertAlmostEqual(miles[1], index.total_miles, places=6)

    def test_nearest_many_handles_no_points(self):
        index = geo_utils.RouteIndex.build([(40.0, -90.0), (40.0, -89.0)])
        dists, miles = index.nearest_many([])
        self.assertEqual(len(dists), 0)
        self.assertEqual(len(miles), 0)

    def test_bounding_box_contains_all_points(self):
        points = [(30.0, -100.0), (35.0, -95.0), (40.0, -90.0)]
        index = geo_utils.RouteIndex.build(points)
        min_lat, max_lat, min_lon, max_lon = index.bounding_box(padding_miles=10)
        for lat, lon in points:
            self.assertTrue(min_lat <= lat <= max_lat)
            self.assertTrue(min_lon <= lon <= max_lon)


class SimplifyTests(SimpleTestCase):
    def test_keeps_ends_and_corner_drops_straight_runs(self):
        east = [(40.0, -90.0 + i / 100) for i in range(101)]
        north = [(40.0 + i / 100, -89.0) for i in range(1, 101)]
        line = east + north

        self.assertEqual(geo_utils.simplify(line, tolerance_miles=0.03), [line[0], line[100], line[-1]])

    def test_keeps_a_bend_larger_than_tolerance(self):
        line = [(40.0, -90.0), (40.01, -89.5), (40.0, -89.0)]  # 0.01 deg of latitude is ~0.7 miles

        self.assertEqual(geo_utils.simplify(line, tolerance_miles=0.03), line)
        self.assertEqual(geo_utils.simplify(line, tolerance_miles=1.0), [line[0], line[-1]])
