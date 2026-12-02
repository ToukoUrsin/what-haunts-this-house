"""US-32 (AC 85 to 89): night for what is live, the page at night, the guide ghost, merged facility rows, shared map points."""
import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))

from lookup import _facility_key, query_ust  # noqa: E402


class TestFacilityKey(unittest.TestCase):
    def test_case_numbers_are_one_operator(self):
        self.assertEqual(_facility_key("Loaf 'N Jug 729 #429"), _facility_key("Loaf 'N Jug 729 #5267"))

    def test_different_facilities_differ(self):
        self.assertNotEqual(_facility_key("D.C. Public Library"), _facility_key("The Westchester Corporation."))

    def test_junk_names_do_not_count(self):
        self.assertEqual(_facility_key("Unknown"), "")
        self.assertEqual(_facility_key(None), "")


class TestSharedPoint(unittest.TestCase):
    def test_shared_point_counts_other_facilities(self):
        conn = sqlite3.connect(":memory:")
        conn.executescript("""
            CREATE TABLE ust (id INTEGER PRIMARY KEY, lon REAL, lat REAL, name TEXT, reported TEXT, status TEXT,
                              substance TEXT, source_url TEXT, dataset_date TEXT, place_doubt TEXT);
            CREATE VIRTUAL TABLE ust_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
        """)
        rows = [(1, -77.0, 38.9, "D.C. Public Library", "a"), (2, -77.0, 38.9, "The Westchester Corporation.", "b"),
                (3, -77.0, 38.9, "Unknown", "c"), (4, -77.001, 38.9, "Gas Station #1", "d"), (5, -77.001, 38.9, "Gas Station #2", "e")]
        for i, lon, lat, name, url in rows:
            conn.execute("INSERT INTO ust VALUES (?,?,?,?,NULL,'No Further Action',NULL,?,NULL,NULL)", (i, lon, lat, name, url))
            conn.execute("INSERT INTO ust_idx VALUES (?,?,?,?,?)", (i, lon, lon, lat, lat))
        by = {r.name: r.shared_point for r in query_ust(conn, 38.9, -77.0)}
        self.assertEqual(by["D.C. Public Library"], 1)
        self.assertEqual(by["The Westchester Corporation."], 1)
        self.assertEqual(by["Gas Station #1"], 0)


class TestPage(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / "static" / "app.js").read_text()
        self.css = (ROOT / "static" / "style.css").read_text()
        self.html = (ROOT / "static" / "index.html").read_text()

    def test_night_counts_live_kinds(self):
        self.assertIn("if (lit && !quietCase) live++;", self.app)
        self.assertIn("setScene(state, live, i);", self.app)
        self.assertIn('setPage(live > 0 ? "night" : lit > 0 ? "dusk" : "")', self.app)

    def test_page_night_keeps_house_colours(self):
        self.assertIn("body.night {", self.css)
        self.assertIn("--ink: #1c1a17; --paper: #fdfcf9;", self.css)

    def test_guide(self):
        self.assertIn('id="guide"', self.html)
        for s in ("function guideFor", "beckon", "Start with the open case", "Only old ghosts here"):
            self.assertIn(s, self.app)

    def test_raw_row_labels_and_copy(self):
        self.assertIn("EPA's raw data row", self.app)
        self.assertIn("No house answers at that address.", self.app)
        self.assertIn("shared_point", self.app)


if __name__ == "__main__":
    unittest.main()
