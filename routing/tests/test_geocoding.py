from unittest.mock import patch

import requests
from django.test import SimpleTestCase, override_settings

from routing.services.geocoding import GeocodingError, _nominatim_user_agent, geocode_address, geocode_city_state


class GeocodingTests(SimpleTestCase):
    def test_rejects_example_com_user_agent(self):
        with override_settings(NOMINATIM_USER_AGENT="fuel-route-api-assessment (contact@example.com)"):
            self.assertEqual(_nominatim_user_agent(), "FuelRouteAPI/1.0 (local development)")

    @patch("routing.services.geocoding._load_cache", return_value={})
    @patch("routing.services.geocoding._search_nominatim")
    def test_city_state_address_uses_structured_lookup(self, mock_search, _mock_cache):
        mock_search.return_value = [
            {
                "lat": "41.8781",
                "lon": "-87.6298",
                "display_name": "Chicago, Cook County, Illinois, United States",
            }
        ]

        geocode_address.cache_clear()
        result = geocode_address("Chicago,IL")

        self.assertEqual(result.latitude, 41.8781)
        self.assertEqual(result.longitude, -87.6298)
        mock_search.assert_called_once_with(
            {
                "city": "Chicago",
                "state": "IL",
                "country": "USA",
                "format": "jsonv2",
                "limit": 1,
            }
        )

    @patch("routing.services.geocoding._search_nominatim", side_effect=requests.RequestException("boom"))
    def test_free_text_lookup_raises_when_service_fails(self, mock_search):
        with self.assertRaises(GeocodingError):
            geocode_address("350 5th Ave, New York, NY")

    @patch("routing.services.geocoding._search_nominatim", side_effect=requests.RequestException("boom"))
    def test_network_failure_is_not_cached(self, _mock_search):
        cache = {}
        self.assertIsNone(geocode_city_state("Austin", "TX", cache=cache))
        self.assertEqual(cache, {})
