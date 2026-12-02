"""Geocoder fallback: Census first, OpenStreetMap when Census has nothing. Offline (urlopen mocked)."""
import io
import json
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import geocode as g  # noqa: E402

CENSUS_HIT = {"result": {"addressMatches": [{"matchedAddress": "1 HUDSON PL, HOBOKEN, NJ, 07030", "coordinates": {"x": -74.0276, "y": 40.7354}}]}}
CENSUS_NONE = {"result": {"addressMatches": []}}
OSM_HOUSE = [{"lat": "40.7388", "lon": "-74.0292", "place_rank": 30, "address": {"house_number": "221", "road": "Hudson Street", "city": "Hoboken", "state": "New Jersey", "postcode": "07030"}}]
OSM_CITY = [{"lat": "40.74", "lon": "-74.03", "place_rank": 16, "address": {"city": "Hoboken", "state": "New Jersey"}}]


def fake(census, osm):
    def urlopen(req, timeout=None):
        url = req if isinstance(req, str) else req.full_url
        body = census if "census.gov" in url else osm
        if isinstance(body, Exception):
            raise body
        return io.BytesIO(json.dumps(body).encode())
    return urlopen


class GeocodeFallback(unittest.TestCase):
    def setUp(self):
        g._osm_last[0] = 0.0
        g._geo_cache.clear()  # answers are cached for 24 h; each test starts cold

    def run_with(self, census, osm, addr="221 Hudson St, Hoboken, NJ"):
        with mock.patch.object(g.urllib.request, "urlopen", side_effect=fake(census, osm)), mock.patch.object(g.time, "sleep"):
            return g.geocode(addr)

    def test_census_hit_wins(self):
        r = self.run_with(CENSUS_HIT, OSM_HOUSE, addr="1 Hudson Pl, Hoboken, NJ")
        self.assertEqual(r.matched_address, "1 HUDSON PL, HOBOKEN, NJ, 07030")
        self.assertEqual(r.source, "census")

    def test_osm_used_when_census_has_no_match(self):
        r = self.run_with(CENSUS_NONE, OSM_HOUSE)
        self.assertAlmostEqual(r.lat, 40.7388)
        # The heading is the typed address, tidied, not OSM's own label (AC 63)
        self.assertEqual(r.matched_address, "221 Hudson St, Hoboken, NJ")
        self.assertEqual(r.source, "osm")

    def test_city_level_osm_result_is_not_an_address(self):
        with self.assertRaises(g.AddressNotFound):
            self.run_with(CENSUS_NONE, OSM_CITY)

    def test_both_missing_is_not_found(self):
        with self.assertRaises(g.AddressNotFound):
            self.run_with(CENSUS_NONE, [])

    def test_census_down_osm_up(self):
        r = self.run_with(urllib.error.URLError("down"), OSM_HOUSE)
        self.assertEqual(r.matched_address, "221 Hudson St, Hoboken, NJ")
        self.assertEqual(r.source, "osm")

    def test_both_down_is_unavailable(self):
        with self.assertRaises(g.GeocoderUnavailable):
            self.run_with(urllib.error.URLError("down"), urllib.error.URLError("down"))


if __name__ == "__main__":
    unittest.main()
