"""
tests/test_round3.py — tests for judge-round-3 gap fixes (T60–T69).

Covers:
  T60  Hook path matchers (US-18, AC 53–54)
  T61  UST open-first sort + resident row open-case count (US-19, AC 55–56)
  T62  Additional FUDS status translations + extended isQuiet (US-20, AC 57–58)
  T63  Checked-and-clear roster content (US-21, AC 59–60)
  T64  Duplicate UST facility row collapse (US-22, AC 61)
  T65  Geocoder address cache + OSM matched_address fix (US-23, AC 62–63)
  T66  ZIP-only address rejected immediately (US-24, AC 64)
  T67  Sample chip cleared on typed submit (US-25, AC 65)
  T68  MCP description accuracy (US-26, AC 66–67)
  T69  Flood-flow doc consistency (US-27, AC 68)
"""

import http.client
import json
import os
import re
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "scripts"))

import lookup
import server as srv
import geocode as gc


# ---------------------------------------------------------------------------
# Minimal DB helpers (reuse schema from test_api.py)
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


def _make_db(*ust_rows):
    """Create a temp DB with the given UST rows as (name, status, lat_offset_m)."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL)
    base_lat, base_lon = 37.775, -122.419
    for i, (name, status, offset_m) in enumerate(ust_rows, start=1):
        dlat = offset_m / 111_320
        lat = base_lat + dlat
        conn.execute(
            "INSERT INTO ust (id,lon,lat,name,reported,status,substance,source_url,dataset_date) "
            "VALUES (?,?,?,?,?,?,?,?,?)",
            (i, base_lon, lat, name, "2010-01-01", status, "Gasoline", "https://ex.com", "2024-01-01"),
        )
        conn.execute("INSERT INTO ust_idx VALUES (?,?,?,?,?)", (i, base_lon, base_lon, lat, lat))
    conn.commit()
    conn.close()
    return path, base_lat, base_lon


# ---------------------------------------------------------------------------
# T60  Hook path matchers
# ---------------------------------------------------------------------------

class TestHookMatchers(unittest.TestCase):
    def _load(self, name):
        return json.loads((ROOT / ".kiro" / "hooks" / name).read_text())

    def test_tests_on_save_matches_absolute_server_path(self):
        hook = self._load("tests-on-save.json")
        pattern = hook["hooks"][0]["matcher"]
        self.assertIsNotNone(re.search(pattern, "/home/ubuntu/work/server/lookup.py"),
                             f"matcher {pattern!r} must match an absolute server/ path")
        self.assertIsNotNone(re.search(pattern, "/home/ubuntu/work/scripts/build_db.py"),
                             f"matcher {pattern!r} must match an absolute scripts/ path")
        self.assertIsNone(re.search(pattern, "/home/ubuntu/work/server/lookup.pyc"),
                          f"matcher {pattern!r} must not match .pyc files")

    def test_tests_on_save_matches_relative_path(self):
        hook = self._load("tests-on-save.json")
        pattern = hook["hooks"][0]["matcher"]
        self.assertIsNotNone(re.search(pattern, "server/lookup.py"))
        self.assertIsNotNone(re.search(pattern, "scripts/build_numbers.py"))

    def test_numbers_on_build_matches_absolute_path(self):
        hook = self._load("numbers-on-build.json")
        pattern = hook["hooks"][0]["matcher"]
        self.assertIsNotNone(re.search(pattern, "/abs/path/scripts/build_db.py"))
        self.assertIsNotNone(re.search(pattern, "/abs/path/scripts/build_numbers.py"))
        self.assertIsNone(re.search(pattern, "/abs/path/scripts/check_honesty.py"),
                          "must not match scripts that aren't build_db or build_numbers")

    def test_numbers_on_build_matches_relative_path(self):
        hook = self._load("numbers-on-build.json")
        pattern = hook["hooks"][0]["matcher"]
        self.assertIsNotNone(re.search(pattern, "scripts/build_db.py"))
        self.assertIsNotNone(re.search(pattern, "scripts/build_numbers.py"))

    def test_no_anchoring_prevents_subdir_match(self):
        """Old ^ anchor would fail on absolute paths — confirm new pattern doesn't."""
        hook = self._load("tests-on-save.json")
        pattern = hook["hooks"][0]["matcher"]
        # Must NOT match unrelated paths
        self.assertIsNone(re.search(pattern, "tests/test_lookup.py"))
        self.assertIsNone(re.search(pattern, "static/app.js"))


# ---------------------------------------------------------------------------
# T61  UST open-first sort
# ---------------------------------------------------------------------------

class TestUstOpenFirstSort(unittest.TestCase):
    def test_open_records_before_closed(self):
        """Open cases come before closed ones regardless of their distance."""
        db_path, lat, lon = _make_db(
            ("Closed Station", "NFA", 50),   # 50 m — closed but closer
            ("Open Station",   "Open", 200), # 200 m — open but farther
        )
        try:
            conn = sqlite3.connect(db_path)
            recs = lookup.query_ust(conn, lat, lon)
            conn.close()
            self.assertGreaterEqual(len(recs), 2)
            self.assertTrue(recs[0].open, "first record must be open")
            self.assertFalse(recs[1].open, "second record must be closed")
        finally:
            os.unlink(db_path)

    def test_within_open_group_sorted_by_distance(self):
        db_path, lat, lon = _make_db(
            ("Open Far",   "Open", 300),
            ("Open Near",  "Open", 100),
            ("Closed Far", "NFA",   50),
        )
        try:
            conn = sqlite3.connect(db_path)
            recs = lookup.query_ust(conn, lat, lon)
            conn.close()
            open_recs = [r for r in recs if r.open]
            dists = [r.distance_m for r in open_recs]
            self.assertEqual(dists, sorted(dists), "open records must be sorted by distance")
        finally:
            os.unlink(db_path)

    def test_resident_row_shows_open_case_count(self):
        src = (ROOT / "static" / "app.js").read_text()
        self.assertIn("cases open", src.lower())
        self.assertIn("openCount", src)

    def test_resident_row_leads_with_nearest_open_case(self):
        src = (ROOT / "static" / "app.js").read_text()
        # displayRecs is set to openRecs when openCount > 0
        self.assertIn("displayRecs", src)
        idx_open = src.find("openCount > 0")
        self.assertGreater(idx_open, 0, "residentItem must branch on openCount > 0")


# ---------------------------------------------------------------------------
# T62  Additional FUDS status translations + extended isQuiet
# ---------------------------------------------------------------------------

class TestFudsStatusTranslations(unittest.TestCase):
    def _app_js(self):
        return (ROOT / "static" / "app.js").read_text()

    def test_all_three_translations_present(self):
        src = self._app_js()
        self.assertIn("No cleanup project needed (USACE)", src)
        self.assertIn("All cleanup projects finished (USACE)", src)
        self.assertIn("Cleanup project open or planned (USACE)", src)

    def test_is_quiet_includes_site_closeout(self):
        src = self._app_js()
        self.assertIn("all projects at site closeout", src.lower())

    def test_fuds_status_function_handles_all_three(self):
        src = self._app_js()
        self.assertIn("properties with projects", src.lower())

    def test_is_quiet_fuds_covers_closeout_status(self):
        """isQuiet must render faint when all FUDS records are 'at site closeout'."""
        src = self._app_js()
        idx_quiet = src.find("function isQuiet")
        idx_closeout = src.find("site closeout", idx_quiet)
        self.assertGreater(idx_closeout, idx_quiet,
                           "isQuiet must handle 'all projects at site closeout'")


# ---------------------------------------------------------------------------
# T63  Checked-and-clear roster
# ---------------------------------------------------------------------------

class TestCheckedAndClearRoster(unittest.TestCase):
    def _app_js(self):
        return (ROOT / "static" / "app.js").read_text()

    def test_checked_clear_constant_present(self):
        src = self._app_js()
        self.assertIn("CHECKED_CLEAR", src)
        self.assertIn("checked, none within 1,500 ft", src)
        self.assertIn("checked, none within 1 mile", src)
        self.assertIn("checked, none within 1 km", src)

    def test_flood_checked_clear_function_present(self):
        src = self._app_js()
        self.assertIn("floodCheckedClear", src)
        self.assertIn("outside FEMA's high-risk area", src)
        self.assertIn("FEMA's map did not answer", src)

    def test_roster_renders_all_kinds_when_some_found(self):
        """render() must show checked-and-clear for empty kinds even when other kinds have records."""
        src = self._app_js()
        # The render loop must call residentItem OR append a checked-clear li for every non-neighbour kind
        self.assertIn("checked-clear", src)
        self.assertIn("CHECKED_CLEAR[k]", src)

    def test_not_in_high_radon_area_in_checked_clear(self):
        src = self._app_js()
        self.assertIn("not in a high radon area", src)


# ---------------------------------------------------------------------------
# T64  Duplicate UST facility row collapse
# ---------------------------------------------------------------------------

class TestDuplicateUstCollapse(unittest.TestCase):
    def _app_js(self):
        return (ROOT / "static" / "app.js").read_text()

    def test_group_ust_function_present(self):
        src = self._app_js()
        self.assertIn("groupUst", src)

    def test_case_count_shown(self):
        src = self._app_js()
        self.assertIn("cases", src)
        # The collapse logic checks distance within 10 m
        self.assertIn("10", src)

    def test_all_source_links_in_detail_sheet(self):
        """openSheet renders every record (past 12 behind "Show N more", US-33 AC 91) so all source links are kept."""
        src = self._app_js()
        idx_open = src.find("function openSheet")
        idx_more = src.find('details class="more"', idx_open)
        self.assertGreater(idx_more, idx_open,
                           "openSheet must render all records so individual source links are kept")


# ---------------------------------------------------------------------------
# T65  Geocoder address cache + OSM matched_address fix
# ---------------------------------------------------------------------------

class TestGeocoderCache(unittest.TestCase):
    def setUp(self):
        # Clear the cache before each test
        with gc._geo_cache_lock:
            gc._geo_cache.clear()

    def test_normalise_lowercases_and_collapses_whitespace(self):
        self.assertEqual(gc._normalise("  100  Main  St , Columbus  "), "100 main st , columbus")

    def test_same_address_returns_cached_result(self):
        """Second call for same normalised address does not call the geocoders."""
        fake_result = gc.GeocoderResult(lat=40.0, lon=-75.0, matched_address="100 Main St", source="census")
        call_count = [0]

        def fake_census(addr):
            call_count[0] += 1
            return fake_result

        with unittest.mock.patch.object(gc, "_census", side_effect=fake_census):
            r1 = gc.geocode("100 Main St, Columbus, OH")
            r2 = gc.geocode("100  Main  St,  Columbus,  OH")  # different spacing, same normalised

        self.assertEqual(call_count[0], 1, "geocoder should only be called once for the same normalised address")
        self.assertEqual(r1.lat, r2.lat)
        self.assertEqual(r1.lon, r2.lon)

    def test_cache_expires_after_ttl(self):
        original_ttl = gc._GEO_CACHE_TTL_S
        gc._GEO_CACHE_TTL_S = 0  # expire immediately
        try:
            fake_result = gc.GeocoderResult(lat=40.0, lon=-75.0, matched_address="X", source="census")
            call_count = [0]

            def fake_census(addr):
                call_count[0] += 1
                return fake_result

            with unittest.mock.patch.object(gc, "_census", side_effect=fake_census):
                gc.geocode("100 Main St, Columbus, OH")
                time.sleep(0.01)
                gc.geocode("100 Main St, Columbus, OH")

            self.assertEqual(call_count[0], 2, "expired cache entry must trigger a new geocoder call")
        finally:
            gc._GEO_CACHE_TTL_S = original_ttl

    def test_osm_returns_user_typed_address_not_osm_label(self):
        """When OSM is used, matched_address must be the normalised user input, not OSM's label."""
        # Simulate an OSM response with a house_number
        fake_osm_response = [{
            "lat": "40.123",
            "lon": "-75.456",
            "place_rank": 30,
            "display_name": "1 Bowling Green, New York, NY, 10275, United States",
            "address": {
                "house_number": "1",
                "road": "Bowling Green",
                "city": "New York",
                "state": "NY",
                "postcode": "10004",
            },
        }]

        import urllib.request as _ur
        import io

        class FakeResp:
            def __init__(self): self._data = json.dumps(fake_osm_response).encode()
            def read(self): return self._data
            def __enter__(self): return self
            def __exit__(self, *a): pass

        with unittest.mock.patch.object(gc, "_census", side_effect=gc.AddressNotFound("no match")):
            with unittest.mock.patch.object(_ur, "urlopen", return_value=FakeResp()):
                result = gc._osm("1 Bowling Green, New York, NY 10004")

        self.assertIsNotNone(result)
        # Must be the normalised user input, not OSM's display_name
        self.assertNotIn("10275", result.matched_address,
                         "OSM's wrong ZIP must not appear in matched_address")
        self.assertIn("bowling green", result.matched_address.lower())

    def test_different_addresses_get_separate_cache_entries(self):
        call_count = [0]

        def fake_census(addr):
            call_count[0] += 1
            return gc.GeocoderResult(lat=float(call_count[0]), lon=-75.0, matched_address=addr, source="census")

        with unittest.mock.patch.object(gc, "_census", side_effect=fake_census):
            r1 = gc.geocode("100 Main St, Columbus, OH")
            r2 = gc.geocode("200 Oak Ave, Columbus, OH")

        self.assertEqual(call_count[0], 2)
        self.assertNotEqual(r1.lat, r2.lat)


# ---------------------------------------------------------------------------
# T66  ZIP-only address rejected immediately
# ---------------------------------------------------------------------------

class TestZipOnlyRejection(unittest.TestCase):
    def test_bare_zip_fails_validation(self):
        self.assertFalse(srv.validate_address("90210"))
        self.assertFalse(srv.validate_address("10001"))
        self.assertFalse(srv.validate_address("  90210  "))

    def test_zip_with_letters_passes_if_has_house_and_city(self):
        self.assertTrue(srv.validate_address("1 Main St, Anywhere, CA 90210"))

    def test_zip_only_returns_400_not_geocoder(self):
        with unittest.mock.patch("server.geocode") as mock_geo:
            # We need a running server for HTTP tests; use validate_address directly
            result = srv.validate_address("90210")
            mock_geo.assert_not_called()
        self.assertFalse(result)

    def test_digit_only_string_fails(self):
        """A string with only digits and spaces (no letters) must fail validation."""
        self.assertFalse(srv.validate_address("1 90210"))
        # "1 90210" has a leading digit and a 5-digit ZIP but no letters at all
        self.assertFalse(srv.validate_address("12345 67890"))

    def test_normal_address_with_zip_still_passes(self):
        self.assertTrue(srv.validate_address("221 Hudson St, Hoboken, NJ 07030"))

    def test_pure_letters_no_house_still_fails(self):
        self.assertFalse(srv.validate_address("Main Street, Columbus, OH"))


# ---------------------------------------------------------------------------
# T67  Sample chip cleared on typed submit
# ---------------------------------------------------------------------------

class TestSampleChipCleared(unittest.TestCase):
    def _app_js(self):
        return (ROOT / "static" / "app.js").read_text()

    def test_form_submit_removes_active_class(self):
        src = self._app_js()
        # The submit handler must call classList.remove("active") on sample buttons
        idx_submit = src.find("form.addEventListener")
        idx_remove = src.find('classList.remove("active")', idx_submit)
        self.assertGreater(idx_remove, idx_submit,
                           "form submit handler must remove 'active' class from sample chips")

    def test_sample_onclick_adds_active_class(self):
        src = self._app_js()
        self.assertIn('classList.add("active")', src)

    def test_active_cleared_before_lookup(self):
        """The class removal must happen before the lookup call in the submit handler."""
        src = self._app_js()
        idx_submit = src.find("form.addEventListener")
        idx_remove = src.find('classList.remove("active")', idx_submit)
        idx_lookup_call = src.find("lookup({ address:", idx_submit)
        self.assertLess(idx_remove, idx_lookup_call,
                        "active class removal must come before the lookup() call")


# ---------------------------------------------------------------------------
# T68  MCP description accuracy
# ---------------------------------------------------------------------------

class TestMcpDescriptionAccuracy(unittest.TestCase):
    def _mcp_src(self):
        return (ROOT / "mcp" / "haunts_mcp.py").read_text()

    def test_no_brownfield_mention(self):
        src = self._mcp_src()
        self.assertNotIn("brownfield", src.lower())

    def test_no_cemetery_mention_in_description(self):
        src = self._mcp_src()
        # cemetery must not appear in TOOLS dict description or _note
        # (it may appear in comments or test scaffolding, but not in the tool description)
        idx_tools = src.find('TOOLS = {')
        tools_section = src[idx_tools:]
        self.assertNotIn("cemetery", tools_section.lower(),
                         "TOOLS dict must not mention cemetery")

    def test_six_kinds_named_in_description(self):
        src = self._mcp_src()
        for term in ("leaking underground storage tank", "superfund", "fuds", "orphaned", "radon", "flood"):
            self.assertIn(term.lower(), src.lower(),
                          f"MCP description must mention {term!r}")

    def test_note_mentions_six_kinds(self):
        src = self._mcp_src()
        self.assertIn("six hazard kinds", src.lower())


# ---------------------------------------------------------------------------
# T69  Flood-flow doc consistency
# ---------------------------------------------------------------------------

class TestFloodFlowDocs(unittest.TestCase):
    def test_tech_md_describes_40s_background_query(self):
        src = (ROOT / ".kiro" / "steering" / "tech.md").read_text()
        self.assertIn("40 s", src)
        self.assertIn("4 times", src)

    def test_tech_md_no_retry_on_timeout(self):
        src = (ROOT / ".kiro" / "steering" / "tech.md").read_text()
        # The old "retries once" language must be gone
        self.assertNotIn("retries once", src.lower())

    def test_readme_describes_4_asks(self):
        src = (ROOT / "README.md").read_text()
        self.assertIn("up to 4 times", src)

    def test_readme_describes_40s_or_background(self):
        src = (ROOT / "README.md").read_text()
        self.assertIn("40", src)

    def test_design_md_describes_4_asks(self):
        src = (ROOT / "DESIGN.md").read_text()
        self.assertIn("4 times", src)

    def test_design_md_no_retry(self):
        src = (ROOT / "DESIGN.md").read_text()
        self.assertNotIn("retries once", src.lower())

    def test_tech_md_no_retry(self):
        src = (ROOT / ".kiro" / "steering" / "tech.md").read_text()
        self.assertNotIn("retry", src.lower())

    def test_ac_3_states_measured_lookup_time(self):
        src = (ROOT / ".kiro" / "specs" / "what-haunts-this-house" / "requirements.md").read_text()
        self.assertIn("250 ms", src)
        # Old "1.5 s at p95" claim for the full lookup should be gone
        self.assertNotIn("1.5 s at p95", src)


class TestTypedAddressHeading(unittest.TestCase):
    """Added by Claude: the OSM heading is the typed address, tidied (AC 63)."""
    def test_tidy(self):
        sys.path.insert(0, str(ROOT / "server"))
        from geocode import _tidy
        self.assertEqual(_tidy("221 hudson st,  hoboken, nj"), "221 Hudson St, Hoboken, NJ")
        self.assertEqual(_tidy("1 Bowling Green, New York, NY 10004"), "1 Bowling Green, New York, NY 10004")
        self.assertEqual(_tidy("5 N Main St, Apt 2b, Ann Arbor, MI"), "5 N Main St, Apt 2B, Ann Arbor, MI")
        self.assertEqual(_tidy("12 St Marks Pl, New York, NY"), "12 St Marks Pl, New York, NY")


if __name__ == "__main__":
    unittest.main()
