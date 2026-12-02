"""US-33 (AC 90 to 94): shared default points for old military land, every row reachable, history, copy."""
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from lookup import SHARED_FUDS_MIN, fuds_point_names, query_fuds  # noqa: E402


def fuds_db(rows):
    conn = sqlite3.connect(":memory:")
    conn.executescript("""
        CREATE TABLE fuds (id INTEGER PRIMARY KEY, lon REAL, lat REAL, name TEXT, reported TEXT, status TEXT,
                           substance TEXT, source_url TEXT, dataset_date TEXT);
        CREATE VIRTUAL TABLE fuds_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
        CREATE TABLE fuds_mrs_polygons (id INTEGER PRIMARY KEY, fuds_name TEXT, bbox_minLon REAL, bbox_maxLon REAL,
                           bbox_minLat REAL, bbox_maxLat REAL, rings_json TEXT, source_url TEXT, dataset_date TEXT);
    """)
    for i, (lon, lat, name) in enumerate(rows, 1):
        conn.execute("INSERT INTO fuds VALUES (?,?,?,?,NULL,'Properties with projects',NULL,'u',NULL)", (i, lon, lat, name))
        conn.execute("INSERT INTO fuds_idx VALUES (?,?,?,?,?)", (i, lon, lon, lat, lat))
    return conn


class TestSharedFudsPoint(unittest.TestCase):
    def test_shared_default_point_is_left_out(self):
        default = [(-122.33833, 47.61222, f"Seattle property {i}") for i in range(SHARED_FUDS_MIN)]
        conn = fuds_db(default + [(-122.34, 47.615, "Pier 66")])
        self.assertEqual(fuds_point_names(conn, 47.61222, -122.33833), SHARED_FUDS_MIN)
        names = [r.name for r in query_fuds(conn, 47.613, -122.339)]
        self.assertEqual(names, ["Pier 66"])

    def test_two_names_on_one_point_stay(self):
        conn = fuds_db([(-77.0, 38.9, "Camp A"), (-77.0, 38.9, "Camp B")])
        self.assertEqual(sorted(r.name for r in query_fuds(conn, 38.9, -77.0)), ["Camp A", "Camp B"])


class TestPage(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text()
        self.css = (ROOT / "static" / "style.css").read_text()
        self.html = (ROOT / "static" / "index.html").read_text()

    def test_every_row_reachable(self):
        self.assertIn('details class="more"', self.app)
        self.assertNotIn("more within the same distance.</p>", self.app)

    def test_history_only_after_a_found_house(self):
        self.assertEqual(self.app.count("history.pushState"), 1)
        self.assertLess(self.app.index("history.pushState"), self.app.index("render(data, params.label"))

    def test_examples_and_copy(self):
        self.assertIn('placeholder="350 5th Ave, New York, NY"', self.html)
        self.assertNotIn("Springfield, IL", self.html)
        self.assertNotIn("sleepless", self.app)
        self.assertIn("often at a gas station", self.app)
        self.assertNotIn('"date unknown"', self.app)

    def test_no_moon_at_dusk(self):
        self.assertNotIn(".house.dusk .moon", self.css)


if __name__ == "__main__":
    unittest.main()
