"""
tests/test_lookup.py — Hypothesis property-based tests for lookup.py.

Tests run against a tiny in-memory SQLite DB built by the same schema code.
"""

import json
import math
import sqlite3
import sys
from pathlib import Path

import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

# Add server/ to path
ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "server"))

from lookup import (
    DIST_CEMETERY_M,
    DIST_FUDS_M,
    DIST_NPL_M,
    DIST_UST_M,
    DIST_WELLS_M,
    EARTH_RADIUS_M,
    bbox_for_radius,
    find_haunts,
    haversine_m,
    point_in_rings,
    query_cemeteries,
    query_fuds,
    query_npl,
    query_radon,
    query_ust,
    query_wells,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

# US-ish lat/lon
us_lat = st.floats(min_value=24.0, max_value=50.0, allow_nan=False, allow_infinity=False)
us_lon = st.floats(min_value=-125.0, max_value=-66.0, allow_nan=False, allow_infinity=False)
any_lat = st.floats(min_value=-89.9, max_value=89.9, allow_nan=False, allow_infinity=False)
any_lon = st.floats(min_value=-179.9, max_value=179.9, allow_nan=False, allow_infinity=False)

# Small positive offset in metres (0 to 500)
small_dist_m = st.floats(min_value=0.0, max_value=500.0, allow_nan=False, allow_infinity=False)
# Metres in [1, 500 000]
dist_m_strat = st.floats(min_value=1.0, max_value=500_000.0, allow_nan=False, allow_infinity=False)


# ---------------------------------------------------------------------------
# DB fixture helpers
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
CREATE TABLE ust (
    id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT
);
CREATE VIRTUAL TABLE ust_idx USING rtree(id, minLon, maxLon, minLat, maxLat);

CREATE TABLE npl (
    id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT
);
CREATE VIRTUAL TABLE npl_idx USING rtree(id, minLon, maxLon, minLat, maxLat);

CREATE TABLE npl_polygons (
    id INTEGER PRIMARY KEY, npl_site_name TEXT,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT
);
CREATE INDEX npl_polygons_bbox ON npl_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

CREATE TABLE fuds (
    id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT
);
CREATE VIRTUAL TABLE fuds_idx USING rtree(id, minLon, maxLon, minLat, maxLat);

CREATE TABLE fuds_mrs_polygons (
    id INTEGER PRIMARY KEY, fuds_name TEXT,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT
);
CREATE INDEX fuds_mrs_bbox ON fuds_mrs_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

CREATE TABLE wells (
    id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT
);
CREATE VIRTUAL TABLE wells_idx USING rtree(id, minLon, maxLon, minLat, maxLat);

CREATE TABLE radon_polygons (
    id INTEGER PRIMARY KEY, area_name TEXT, description TEXT, grp INTEGER,
    bbox_minLon REAL, bbox_maxLon REAL, bbox_minLat REAL, bbox_maxLat REAL,
    rings_json TEXT, source_url TEXT, dataset_date TEXT
);
CREATE INDEX radon_polygons_bbox ON radon_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

CREATE TABLE cemeteries (
    id INTEGER PRIMARY KEY, lon REAL, lat REAL,
    name TEXT, reported TEXT, status TEXT, substance TEXT,
    source_url TEXT, dataset_date TEXT
);
CREATE VIRTUAL TABLE cemeteries_idx USING rtree(id, minLon, maxLon, minLat, maxLat);
"""


def make_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA_SQL)
    return conn


def insert_point(conn, table, idx, lat, lon, name="Test"):
    conn.execute(
        f"INSERT INTO {table} (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,NULL,NULL,NULL,NULL,NULL)",
        (lon, lat, name),
    )
    rowid = conn.execute(f"SELECT max(id) FROM {table}").fetchone()[0]
    conn.execute(
        f"INSERT INTO {idx} VALUES (?,?,?,?,?)",
        (rowid, lon, lon, lat, lat),
    )
    conn.commit()
    return rowid


def insert_polygon(conn, table, name, rings, source_url=None):
    """Insert a polygon row with auto-computed bbox."""
    lons = [c[0] for ring in rings for c in ring]
    lats = [c[1] for ring in rings for c in ring]
    bbox = (min(lons), max(lons), min(lats), max(lats))
    rings_json = json.dumps(rings)
    if table == "npl_polygons":
        conn.execute(
            "INSERT INTO npl_polygons (npl_site_name,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
            "VALUES (?,?,?,?,?,?,?,NULL)",
            (name, *bbox, rings_json, source_url),
        )
    elif table == "fuds_mrs_polygons":
        conn.execute(
            "INSERT INTO fuds_mrs_polygons (fuds_name,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
            "VALUES (?,?,?,?,?,?,?,NULL)",
            (name, *bbox, rings_json, source_url),
        )
    elif table == "radon_polygons":
        conn.execute(
            "INSERT INTO radon_polygons (area_name,description,grp,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
            "VALUES (?,NULL,1,?,?,?,?,?,NULL,NULL)",
            (name, *bbox, rings_json),
        )
    conn.commit()


def offset_point(lat, lon, dist_m, bearing_deg=0):
    """Return a point (lat2, lon2) at dist_m metres from (lat, lon) in given bearing."""
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    d_over_r = dist_m / EARTH_RADIUS_M
    lat2 = math.asin(
        math.sin(lat1) * math.cos(d_over_r)
        + math.cos(lat1) * math.sin(d_over_r) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(d_over_r) * math.cos(lat1),
        math.cos(d_over_r) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


# ---------------------------------------------------------------------------
# Haversine properties
# ---------------------------------------------------------------------------

class TestHaversine:
    @given(any_lat, any_lon, any_lat, any_lon)
    def test_symmetry(self, lat1, lon1, lat2, lon2):
        """haversine_m(a,b) == haversine_m(b,a)"""
        assert abs(haversine_m(lat1, lon1, lat2, lon2) - haversine_m(lat2, lon2, lat1, lon1)) < 1e-6

    @given(any_lat, any_lon)
    def test_zero_distance(self, lat, lon):
        """Distance from a point to itself is 0."""
        assert haversine_m(lat, lon, lat, lon) == pytest.approx(0.0, abs=1e-9)

    @given(any_lat, any_lon, any_lat, any_lon, any_lat, any_lon)
    @settings(max_examples=50)
    def test_triangle_inequality(self, la, loa, lb, lob, lc, loc):
        """d(A,C) <= d(A,B) + d(B,C)"""
        dab = haversine_m(la, loa, lb, lob)
        dbc = haversine_m(lb, lob, lc, loc)
        dac = haversine_m(la, loa, lc, loc)
        # Allow small floating-point slack
        assert dac <= dab + dbc + 1e-3


# ---------------------------------------------------------------------------
# Bounding-box property
# ---------------------------------------------------------------------------

class TestBbox:
    @given(us_lat, us_lon, dist_m_strat)
    def test_bbox_contains_circle(self, lat, lon, radius_m):
        """The bounding box returned by bbox_for_radius must contain any point
        within radius_m of (lat, lon), tested at the 4 compass bearings."""
        minLon, maxLon, minLat, maxLat = bbox_for_radius(lat, lon, radius_m)

        for bearing in [0, 90, 180, 270]:
            pt_lat, pt_lon = offset_point(lat, lon, radius_m * 0.99, bearing)
            assert minLon <= pt_lon <= maxLon, (
                f"lon {pt_lon} not in [{minLon}, {maxLon}] "
                f"at bearing {bearing}, radius {radius_m}"
            )
            assert minLat <= pt_lat <= maxLat, (
                f"lat {pt_lat} not in [{minLat}, {maxLat}] "
                f"at bearing {bearing}, radius {radius_m}"
            )


# ---------------------------------------------------------------------------
# Point-in-polygon
# ---------------------------------------------------------------------------

class TestPointInPolygon:
    def _square(self, cx, cy, half):
        """Return a square ring."""
        return [
            [cx - half, cy - half],
            [cx + half, cy - half],
            [cx + half, cy + half],
            [cx - half, cy + half],
            [cx - half, cy - half],
        ]

    @given(
        st.floats(min_value=-100.0, max_value=100.0),
        st.floats(min_value=-60.0, max_value=60.0),
        st.floats(min_value=0.001, max_value=5.0),
    )
    def test_centre_is_inside(self, cx, cy, half):
        ring = self._square(cx, cy, half)
        assert point_in_rings(cx, cy, [ring])

    @given(
        st.floats(min_value=-100.0, max_value=100.0),
        st.floats(min_value=-60.0, max_value=60.0),
        st.floats(min_value=0.001, max_value=5.0),
    )
    def test_far_outside_is_not_inside(self, cx, cy, half):
        ring = self._square(cx, cy, half)
        # Point 3× half away — always outside
        outside_lon = cx + 3 * half
        outside_lat = cy + 3 * half
        # Clamp to valid range to avoid degenerate geo
        if abs(outside_lon) < 180 and abs(outside_lat) < 90:
            assert not point_in_rings(outside_lon, outside_lat, [ring])

    def test_hole_exclusion(self):
        """A point inside the outer ring but inside a hole should return False."""
        outer = [[-2, -2], [2, -2], [2, 2], [-2, 2], [-2, -2]]
        hole  = [[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]]
        # Centre is in the hole
        assert not point_in_rings(0, 0, [outer, hole])
        # Point between outer and hole is inside
        assert point_in_rings(1.5, 0, [outer, hole])


# ---------------------------------------------------------------------------
# Query result ordering and threshold enforcement
# ---------------------------------------------------------------------------

class TestQueryProperties:
    @given(us_lat, us_lon)
    def test_ust_sorted_by_distance(self, lat, lon):
        """Results must be sorted by ascending distance."""
        conn = make_db()
        # Insert 3 records at different distances
        for dist, bearing in [(100, 0), (200, 90), (300, 180)]:
            rlat, rlon = offset_point(lat, lon, dist, bearing)
            insert_point(conn, "ust", "ust_idx", rlat, rlon)
        results = query_ust(conn, lat, lon)
        dists = [r.distance_m for r in results]
        assert dists == sorted(dists)

    @given(us_lat, us_lon)
    def test_ust_no_record_beyond_threshold(self, lat, lon):
        """query_ust must not return a record > DIST_UST_M away."""
        conn = make_db()
        # Place record just outside threshold
        far_lat, far_lon = offset_point(lat, lon, DIST_UST_M + 100, 0)
        insert_point(conn, "ust", "ust_idx", far_lat, far_lon)
        results = query_ust(conn, lat, lon)
        assert results == []

    @given(us_lat, us_lon)
    def test_ust_record_within_threshold_returned(self, lat, lon):
        """query_ust must return a record placed within DIST_UST_M."""
        conn = make_db()
        near_lat, near_lon = offset_point(lat, lon, DIST_UST_M * 0.5, 45)
        insert_point(conn, "ust", "ust_idx", near_lat, near_lon)
        results = query_ust(conn, lat, lon)
        assert len(results) == 1
        assert results[0].distance_m <= DIST_UST_M

    @given(us_lat, us_lon)
    def test_wells_threshold(self, lat, lon):
        conn = make_db()
        far_lat, far_lon = offset_point(lat, lon, DIST_WELLS_M + 100, 0)
        insert_point(conn, "wells", "wells_idx", far_lat, far_lon)
        assert query_wells(conn, lat, lon) == []

    @given(us_lat, us_lon)
    def test_cemetery_threshold(self, lat, lon):
        conn = make_db()
        far_lat, far_lon = offset_point(lat, lon, DIST_CEMETERY_M + 100, 0)
        insert_point(conn, "cemeteries", "cemeteries_idx", far_lat, far_lon)
        assert query_cemeteries(conn, lat, lon) == []

    @given(us_lat, us_lon)
    def test_distance_m_matches_haversine(self, lat, lon):
        """The distance_m in a result must match haversine_m to within 1 m."""
        conn = make_db()
        near_lat, near_lon = offset_point(lat, lon, 100.0, 90)
        insert_point(conn, "ust", "ust_idx", near_lat, near_lon)
        results = query_ust(conn, lat, lon)
        assert len(results) == 1
        expected = haversine_m(lat, lon, near_lat, near_lon)
        assert abs(results[0].distance_m - expected) < 1.0


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------

class TestIdempotency:
    @given(us_lat, us_lon)
    def test_find_haunts_idempotent(self, lat, lon):
        """Calling find_haunts twice returns the same result."""
        conn = make_db()
        near_lat, near_lon = offset_point(lat, lon, 200, 0)
        insert_point(conn, "ust", "ust_idx", near_lat, near_lon, "TestFacility")
        r1 = find_haunts(lat, lon, conn)
        r2 = find_haunts(lat, lon, conn)
        assert r1.empty == r2.empty
        assert len(r1.haunts) == len(r2.haunts)
        for h1, h2 in zip(r1.haunts, r2.haunts):
            assert h1.layer == h2.layer
            assert len(h1.records) == len(h2.records)


# ---------------------------------------------------------------------------
# Radon polygon check
# ---------------------------------------------------------------------------

class TestRadon:
    def test_inside_radon_polygon(self):
        conn = make_db()
        rings = [[[-80, 35], [-79, 35], [-79, 36], [-80, 36], [-80, 35]]]
        insert_polygon(conn, "radon_polygons", "Test Zone", rings)
        result = query_radon(conn, 35.5, -79.5)
        assert len(result) == 1
        assert result[0].distance_m == 0

    def test_outside_radon_polygon(self):
        conn = make_db()
        rings = [[[-80, 35], [-79, 35], [-79, 36], [-80, 36], [-80, 35]]]
        insert_polygon(conn, "radon_polygons", "Test Zone", rings)
        result = query_radon(conn, 40.0, -100.0)
        assert result == []


# ---------------------------------------------------------------------------
# NPL polygon containment
# ---------------------------------------------------------------------------

class TestNPLPolygon:
    def test_inside_npl_polygon(self):
        conn = make_db()
        rings = [[[-122, 37], [-121, 37], [-121, 38], [-122, 38], [-122, 37]]]
        insert_polygon(conn, "npl_polygons", "Test NPL Site", rings)
        result = query_npl(conn, 37.5, -121.5)
        assert len(result) == 1
        assert result[0].distance_m == 0

    def test_several_boundaries_of_one_site_give_one_row_with_its_status(self):
        # EPA publishes a site box and operable units as separate features (Bunker Hill, Idaho).
        # Added by Claude with the switch to EPA's FAC boundary layer.
        conn = make_db()
        url = "https://cumulis.epa.gov/supercpad/cursites/csitinfo.cfm?id=1"
        box = [[[-122, 37], [-121, 37], [-121, 38], [-122, 38], [-122, 37]]]
        ou = [[[-121.6, 37.4], [-121.4, 37.4], [-121.4, 37.6], [-121.6, 37.6], [-121.6, 37.4]]]
        insert_polygon(conn, "npl_polygons", "Big Site", box, source_url=url)
        insert_polygon(conn, "npl_polygons", "Big Site", ou, source_url=url)
        conn.execute(
            "INSERT INTO npl (lon,lat,name,reported,status,substance,source_url,dataset_date) "
            "VALUES (-121.9,37.9,'Big Site','1983-09-08','NPL Site',NULL,?,NULL)", (url,))
        conn.execute("INSERT INTO npl_idx VALUES (1,-121.9,-121.9,37.9,37.9)")
        result = query_npl(conn, 37.5, -121.5)
        assert len(result) == 1
        assert result[0].distance_m == 0
        assert result[0].status == "NPL Site"
        assert result[0].reported == "1983-09-08"

    def test_outside_npl_polygon_and_beyond_buffer(self):
        conn = make_db()
        rings = [[[-122, 37], [-121, 37], [-121, 38], [-122, 38], [-122, 37]]]
        insert_polygon(conn, "npl_polygons", "Test NPL Site", rings)
        # Point far away (> 1,609 m from polygon and no NPL point in DB)
        result = query_npl(conn, 44.0, -100.0)
        assert result == []
