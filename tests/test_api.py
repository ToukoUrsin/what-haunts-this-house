"""
tests/test_api.py — HTTP contract tests for server.py.

Spins up a real ThreadingHTTPServer on a free port with a temp in-memory DB,
mocks the geocoder and FEMA query so tests are offline.
"""

import http.client
import json
import os
import sys
import sqlite3
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "server"))

# Patch the DB path before importing server
import lookup
import server as srv


# ---------------------------------------------------------------------------
# Build a minimal temp DB
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE ust (id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT);
CREATE VIRTUAL TABLE ust_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
CREATE TABLE npl (id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT);
CREATE VIRTUAL TABLE npl_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
CREATE TABLE npl_polygons (id INTEGER PRIMARY KEY, npl_site_name TEXT,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT);
CREATE INDEX npl_polygons_bbox ON npl_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);
CREATE TABLE fuds (id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT);
CREATE VIRTUAL TABLE fuds_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
CREATE TABLE fuds_mrs_polygons (id INTEGER PRIMARY KEY, fuds_name TEXT,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT);
CREATE INDEX fuds_mrs_bbox ON fuds_mrs_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);
CREATE TABLE wells (id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT);
CREATE VIRTUAL TABLE wells_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
CREATE TABLE radon_polygons (id INTEGER PRIMARY KEY, area_name TEXT,
    description TEXT, grp INTEGER,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT);
CREATE INDEX radon_polygons_bbox ON radon_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);
CREATE TABLE cemeteries (id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT);
CREATE VIRTUAL TABLE cemeteries_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
"""


def build_temp_db() -> str:
    """Build a temp DB file (not :memory: so server threads can share it)."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL)
    # Insert one UST record near SF City Hall
    conn.execute(
        "INSERT INTO ust (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (-122.419, 37.775, "Test Gas Station", "2010-01-01", "Open", "Gasoline",
         "https://example.com", "2024-01-01"),
    )
    conn.execute(
        "INSERT INTO ust_idx VALUES (1,-122.419,-122.419,37.775,37.775)"
    )
    conn.commit()
    conn.close()
    return path


# ---------------------------------------------------------------------------
# Test server fixture
# ---------------------------------------------------------------------------

class TestServer(unittest.TestCase):
    """Base class: starts a test server on a free port and tears it down."""

    _server = None
    _db_path = None
    _port = None
    _server_thread = None

    @classmethod
    def setUpClass(cls):
        cls._db_path = build_temp_db()

        # Patch the DB path in server module
        srv._DB_PATH = Path(cls._db_path)
        # Clear any thread-local connections
        srv._local.__dict__.clear()

        # Find a free port
        import socket
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            cls._port = s.getsockname()[1]

        cls._server = srv.ThreadingHTTPServer(("127.0.0.1", cls._port), srv.Handler)
        cls._server_thread = threading.Thread(target=cls._server.serve_forever, daemon=True)
        cls._server_thread.start()
        # Brief pause to ensure server is accepting
        time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls._server.shutdown()
        if cls._db_path:
            os.unlink(cls._db_path)

    def _get(self, path: str) -> tuple[int, dict]:
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
        conn.request("GET", path)
        resp = conn.getresponse()
        body = json.loads(resp.read().decode("utf-8"))
        conn.close()
        return resp.status, body


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestHealthz(TestServer):
    def test_healthz_returns_200(self):
        status, body = self._get("/healthz")
        self.assertEqual(status, 200)
        self.assertTrue(body.get("ok"))


class TestHauntsErrors(TestServer):
    def test_built_page_serves(self):
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
        conn.request("GET", "/built")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertIn("How it was built", body)
        self.assertIn("Honesty gate", body)

    def test_static_path_traversal_is_404(self):
        for path in ("/static/../server/server.py", "/static/%2e%2e/server/server.py", "/static/..%2fdata/numbers.json"):
            conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
            self.assertEqual(resp.status, 404, path)
            self.assertNotIn(b"ThreadingHTTPServer", body)

    def test_400_on_empty_input(self):
        status, body = self._get("/api/haunts")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "address or lat+lon required")

    def test_400_on_lat_without_lon(self):
        status, body = self._get("/api/haunts?lat=37.7")
        self.assertEqual(status, 400)

    def test_400_on_out_of_range_coords(self):
        # Lat/lon clearly outside US
        status, body = self._get("/api/haunts?lat=51.5&lon=0.1")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"], "coordinates outside supported range")

    def test_400_on_nonsense_lat(self):
        status, body = self._get("/api/haunts?lat=abc&lon=-122.0")
        self.assertEqual(status, 400)

    def test_404_geocoder_no_match(self):
        # server.py does `from geocode import ... geocode`, so patch the name
        # as it appears in server's namespace.
        with unittest.mock.patch(
            "server.geocode",
            side_effect=__import__("geocode").AddressNotFound("no match"),
        ):
            status, body = self._get("/api/haunts?address=1+ZZZNOMATCH+St%2C+Nowhere")
            self.assertEqual(status, 404)
            self.assertEqual(body["error"], "address_not_found")

    def test_502_geocoder_unavailable(self):
        with unittest.mock.patch(
            "server.geocode",
            side_effect=__import__("geocode").GeocoderUnavailable("timeout"),
        ):
            status, body = self._get("/api/haunts?address=1+Main+St%2C+Anytown")
            self.assertEqual(status, 502)
            self.assertEqual(body["error"], "geocoder_unavailable")

    def test_400_address_incomplete(self):
        """No house number, no city or ZIP, or over 200 characters: 400 before any geocoder call (AC 7)."""
        with unittest.mock.patch("server.geocode") as g:
            for q in ("a", "Main+St%2C+Columbus", "1+Main+St", "%3Cscript%3Ealert(1)%3C%2Fscript%3E", "1+" + "x" * 3000 + "%2C+y"):
                status, body = self._get("/api/haunts?address=" + q)
                self.assertEqual(status, 400, q[:30])
                self.assertEqual(body["error"], "address_incomplete")
            g.assert_not_called()

    def test_markup_is_stripped_before_geocoding(self):
        """Characters no street address uses never reach the geocoder."""
        seen = []
        def fake(addr):
            seen.append(addr)
            raise __import__("geocode").AddressNotFound("no match")
        with unittest.mock.patch("server.geocode", side_effect=fake):
            status, body = self._get("/api/haunts?address=1+%3Cscript%3Ealert(1)%3C%2Fscript%3E%2C+x")
        self.assertEqual(status, 404)
        self.assertEqual(seen, ["1 script alert 1 /script , x"])

    def test_unexpected_geocoder_error_is_502_not_500(self):
        with unittest.mock.patch("server.geocode", side_effect=ValueError("html page")):
            status, body = self._get("/api/haunts?address=1+Main+St%2C+Anytown")
        self.assertEqual(status, 502)
        self.assertEqual(body["error"], "geocoder_unavailable")


class TestHauntsSuccess(TestServer):
    """Tests using lat/lon directly (no geocoder) with mocked FEMA."""

    # server.py does `from fema import query_flood` so the name lives in server's namespace
    _FEMA_PATCH = "server.query_flood"

    def _flood_mock(self, lat, lon, **kw):
        from fema import FloodResult
        return FloodResult(status="outside_sfha", zone="X", source_url="https://example.com")

    def test_200_shape_for_lat_lon(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            # SF City Hall — has a UST record 20 m away in the test DB
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            self.assertEqual(status, 200)
            # Required top-level keys
            self.assertIn("query", body)
            self.assertIn("haunts", body)
            self.assertIn("flood", body)
            self.assertIn("nearest", body)
            self.assertIn("empty", body)

    def test_query_echoes_coords(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            self.assertEqual(status, 200)
            q = body["query"]
            self.assertAlmostEqual(q["lat"], 37.775, places=2)
            self.assertAlmostEqual(q["lon"], -122.419, places=2)

    def test_haunts_is_list(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            self.assertIsInstance(body["haunts"], list)

    def test_flood_field_always_present(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            self.assertIn("status", body["flood"])

    def test_flood_timeout_status(self):
        from fema import FloodResult
        with unittest.mock.patch(
            self._FEMA_PATCH,
            return_value=FloodResult(status="timeout", zone=None, source_url=""),
        ):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            self.assertEqual(body["flood"]["status"], "timeout")

    def test_haunt_records_sorted_by_distance(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            for layer in body["haunts"]:
                dists = [r["distance_m"] for r in layer["records"]]
                self.assertEqual(dists, sorted(dists))

    def test_flood_later_skips_fema(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=AssertionError("FEMA must not be called")):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419&flood=later")
            self.assertEqual(status, 200)
            self.assertEqual(body["flood"]["status"], "pending")
            self.assertIsInstance(body["haunts"], list)

    def test_flood_endpoint(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/flood?lat=37.775&lon=-122.419")
            self.assertEqual(status, 200)
            self.assertEqual(body["status"], "outside_sfha")
            status, body = self._get("/api/flood?lat=nope&lon=1")
            self.assertEqual(status, 400)

    def test_nearest_has_all_layers(self):
        with unittest.mock.patch(self._FEMA_PATCH, side_effect=self._flood_mock):
            status, body = self._get("/api/haunts?lat=37.775&lon=-122.419")
            nearest = body["nearest"]
            for key in ("ust", "superfund", "fuds", "wells"):
                self.assertIn(key, nearest)
            # "cemetery" must NOT appear (US-8, AC 34)
            self.assertNotIn("cemetery", nearest)

    def test_numbers_endpoint_missing(self):
        """When numbers.json doesn't exist, should return 503."""
        numbers_path = ROOT / "data" / "numbers.json"
        existed = numbers_path.exists()
        backup = None
        if existed:
            backup = numbers_path.read_bytes()
            numbers_path.unlink()
        try:
            conn2 = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
            conn2.request("GET", "/api/numbers")
            resp2 = conn2.getresponse()
            conn2.close()
            self.assertEqual(resp2.status, 503)
        finally:
            if backup is not None:
                numbers_path.write_bytes(backup)


class TestStaticRoutes(TestServer):
    def test_root_returns_html(self):
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
        conn.request("GET", "/")
        resp = conn.getresponse()
        body = resp.read()
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertIn(b"html", body[:100].lower())

    def test_unknown_route_404(self):
        conn = http.client.HTTPConnection("127.0.0.1", self._port, timeout=10)
        conn.request("GET", "/no/such/path")
        resp = conn.getresponse()
        resp.read()
        conn.close()
        self.assertEqual(resp.status, 404)


if __name__ == "__main__":
    unittest.main()
