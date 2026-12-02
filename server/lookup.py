"""
lookup.py — spatial query logic against haunts.db.

All distance thresholds are defined here as named constants.
"""

import json
import math
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Optional

# ---------------------------------------------------------------------------
# Distance thresholds (metres)
# ---------------------------------------------------------------------------

DIST_UST_M       = 457    # 1,500 ft — LUST releases
DIST_NPL_M       = 1_609  # 1 mile  — Superfund NPL points (also polygon containment)
DIST_FUDS_M      = 1_609  # 1 mile  — FUDS property points (also MRS polygon)
DIST_WELLS_M     = 1_000  # 1 km    — orphaned wells
DIST_CEMETERY_M  = 200    # 200 m   — cemeteries (non-hazard)

# Nearest-record search radius for the "nearest" block (empty-state context)
DIST_NEAREST_M   = 25_000  # 25 km

# Max records returned per layer in the API response
MAX_RECORDS_PER_LAYER = 50


# ---------------------------------------------------------------------------
# Haversine
# ---------------------------------------------------------------------------

EARTH_RADIUS_M = 6_371_000


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return the great-circle distance in metres between two WGS-84 points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


# ---------------------------------------------------------------------------
# Bounding-box derivation
# ---------------------------------------------------------------------------

def bbox_for_radius(lat: float, lon: float, radius_m: float) -> tuple:
    """
    Return (minLon, maxLon, minLat, maxLat) for a bounding box that fully
    contains a circle of radius_m metres centred at (lat, lon).
    """
    dlat = radius_m / 111_320
    cos_lat = math.cos(math.radians(lat))
    dlon = radius_m / (111_320 * cos_lat) if abs(cos_lat) > 1e-9 else 180.0
    return lon - dlon, lon + dlon, lat - dlat, lat + dlat


# ---------------------------------------------------------------------------
# Point-in-polygon (ray-casting)
# ---------------------------------------------------------------------------

def point_in_rings(lon: float, lat: float, rings: list) -> bool:
    """
    Ray-casting point-in-polygon.
    rings[0] is outer ring; rings[1:] are holes.
    """
    def ray_cast(px, py, ring):
        inside = False
        n = len(ring)
        j = n - 1
        for i in range(n):
            xi, yi = ring[i][0], ring[i][1]
            xj, yj = ring[j][0], ring[j][1]
            if ((yi > py) != (yj > py)) and (
                px < (xj - xi) * (py - yi) / (yj - yi + 1e-15) + xi
            ):
                inside = not inside
            j = i
        return inside

    if not rings:
        return False
    if not ray_cast(lon, lat, rings[0]):
        return False
    for hole in rings[1:]:
        if ray_cast(lon, lat, hole):
            return False
    return True


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class Record:
    name: Optional[str]
    distance_m: float        # 0 for polygon hits
    reported: Optional[str]
    status: Optional[str]
    substance: Optional[str]
    source_url: Optional[str]
    dataset_date: Optional[str]
    open: bool = False       # True iff status == "Open" (UST records)
    place_doubt: Optional[str] = None   # UST: the agency's town, when the point sits among records from other towns
    shared_point: int = 0    # UST: other facility names the agency mapped to exactly this point (0 = none)


@dataclass
class HauntLayer:
    layer: str               # e.g. "ust", "superfund"
    is_hazard: bool
    records: list = field(default_factory=list)   # list[Record]


@dataclass
class HauntResult:
    lat: float
    lon: float
    address_used: str
    haunts: list = field(default_factory=list)    # list[HauntLayer]
    flood: dict = field(default_factory=dict)
    nearest: dict = field(default_factory=dict)   # layer -> {name, distance_m}
    empty: bool = False


# ---------------------------------------------------------------------------
# Generic point-layer query
# ---------------------------------------------------------------------------

def _query_point_layer(conn, table, idx_table, lat, lon, radius_m):
    """
    R*Tree range query then exact haversine filter.
    Returns list of (id, name, distance_m, reported, status, substance, source_url, dataset_date)
    sorted by distance, capped at MAX_RECORDS_PER_LAYER.
    """
    minLon, maxLon, minLat, maxLat = bbox_for_radius(lat, lon, radius_m)
    sql = f"""
        SELECT t.id, t.name, t.lat, t.lon, t.reported, t.status, t.substance,
               t.source_url, t.dataset_date
        FROM {table} t
        JOIN {idx_table} i ON i.id = t.id
        WHERE i.minLon >= ? AND i.maxLon <= ?
          AND i.minLat >= ? AND i.maxLat <= ?
    """
    # R*Tree query: candidates whose bbox overlaps the search bbox
    sql = f"""
        SELECT t.id, t.name, t.lat, t.lon, t.reported, t.status, t.substance,
               t.source_url, t.dataset_date
        FROM {idx_table} i
        JOIN {table} t ON t.id = i.id
        WHERE i.minLon <= ? AND i.maxLon >= ?
          AND i.minLat <= ? AND i.maxLat >= ?
    """
    rows = conn.execute(sql, (maxLon, minLon, maxLat, minLat)).fetchall()
    results = []
    for row in rows:
        _, name, rlat, rlon, reported, status, substance, source_url, dataset_date = row
        dist = haversine_m(lat, lon, rlat, rlon)
        if dist <= radius_m:
            results.append(Record(
                name=name,
                distance_m=dist,
                reported=reported,
                status=status,
                substance=substance,
                source_url=source_url,
                dataset_date=dataset_date,
            ))
    results.sort(key=lambda r: r.distance_m)
    return results[:MAX_RECORDS_PER_LAYER]


# ---------------------------------------------------------------------------
# Layer-specific queries
# ---------------------------------------------------------------------------

_JUNK_FACILITY = {"unknown", "no location aid", "property", "commercial property", "n a", "none", "in dot row"}


def _facility_key(name) -> str:
    """Facility name without case numbers or punctuation, first two words: "Loaf 'N Jug 729 #429" and
    "Loaf 'N Jug 729 #5267" are one operator; "D.C. Public Library" and "The Westchester Corporation." are not."""
    s = re.sub(r"#\s*\w+", " ", str(name or "").lower())
    s = re.sub(r"[^a-z ]+", " ", s.replace("'", ""))
    s = " ".join(w for w in s.split() if w != "the")
    if s in _JUNK_FACILITY:
        return ""
    return " ".join(s.split()[:2])


def query_ust(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """Return UST release records within 457 m. Open cases come first, then closed, both sorted by distance."""
    recs = _query_point_layer(conn, "ust", "ust_idx", lat, lon, DIST_UST_M)
    has_doubt = any(c[1] == "place_doubt" for c in conn.execute("PRAGMA table_info(ust)"))
    for r in recs:
        r.open = (r.status == "Open")
        if has_doubt and r.source_url:
            row = conn.execute("SELECT place_doubt FROM ust WHERE source_url = ? LIMIT 1", (r.source_url,)).fetchone()
            r.place_doubt = row[0] if row else None
    # Several differently named facilities on one exact point usually means the agency placed them all at a
    # shared or default coordinate, so each one's real place may be elsewhere (US-32).
    seen = {}
    for r in recs:
        if not r.source_url:
            continue
        pt = conn.execute("SELECT lat, lon, name FROM ust WHERE source_url = ? LIMIT 1", (r.source_url,)).fetchone()
        if not pt:
            continue
        key = (pt[0], pt[1])
        if key not in seen:
            names = conn.execute(
                "SELECT DISTINCT lower(trim(t.name)) FROM ust_idx i JOIN ust t ON t.id = i.id "
                "WHERE i.minLon <= ? AND i.maxLon >= ? AND i.minLat <= ? AND i.maxLat >= ? AND t.lat = ? AND t.lon = ?",
                (pt[1], pt[1], pt[0], pt[0], pt[0], pt[1]),
            ).fetchall()
            seen[key] = {_facility_key(n[0]) for n in names} - {""}
        others = seen[key] - {_facility_key(pt[2])}
        r.shared_point = len(others)
    # Open cases first, then closed; within each, records whose point is in doubt go last, then by distance
    recs.sort(key=lambda r: (not r.open, r.place_doubt is not None, r.distance_m))
    return recs


def query_npl(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """
    Return Superfund NPL records if:
    - query point is inside a site boundary polygon, OR
    - site point is within 1,609 m.
    Returns list[Record] with distance_m=0 for polygon hits.
    """
    hits = []
    hit_names = set()

    # 1. Polygon containment check
    sql_poly = """
        SELECT id, npl_site_name, bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat,
               rings_json, source_url, dataset_date
        FROM npl_polygons
        WHERE bbox_minLon <= ? AND bbox_maxLon >= ?
          AND bbox_minLat <= ? AND bbox_maxLat >= ?
    """
    for row in conn.execute(sql_poly, (lon, lon, lat, lat)).fetchall():
        pid, name, _, _, _, _, rings_json, source_url, dataset_date = row
        rings = json.loads(rings_json)
        if point_in_rings(lon, lat, rings):
            # A site can have several boundary features (site box, operable units): one row per site.
            if name and name in hit_names:
                continue
            # Listing date and status come from the site's NPL point (same site profile URL), when there is one.
            pt = conn.execute(
                "SELECT reported, status FROM npl WHERE source_url = ? LIMIT 1", (source_url,)
            ).fetchone() if source_url else None
            hits.append(Record(
                name=name, distance_m=0,
                reported=pt[0] if pt else None, status=pt[1] if pt else None, substance=None,
                source_url=source_url, dataset_date=dataset_date,
            ))
            if name:
                hit_names.add(name)

    # 2. Point buffer
    point_records = _query_point_layer(conn, "npl", "npl_idx", lat, lon, DIST_NPL_M)
    for rec in point_records:
        if rec.name not in hit_names:
            hits.append(rec)
            hit_names.add(rec.name)

    hits.sort(key=lambda r: r.distance_m)
    return hits[:MAX_RECORDS_PER_LAYER]


SHARED_FUDS_MIN = 3   # this many differently named properties on one exact point = a shared default point


def fuds_point_names(conn: sqlite3.Connection, lat: float, lon: float) -> int:
    """How many differently named FUDS properties the Corps mapped to exactly this point."""
    return conn.execute(
        "SELECT count(DISTINCT lower(trim(t.name))) FROM fuds_idx i JOIN fuds t ON t.id = i.id "
        "WHERE i.minLon <= ? AND i.maxLon >= ? AND i.minLat <= ? AND i.maxLat >= ? AND t.lat = ? AND t.lon = ?",
        (lon, lon, lat, lat, lat, lon),
    ).fetchone()[0]


def query_fuds(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """
    Return FUDS records if:
    - query point is inside a MRS polygon, OR
    - property point is within 1,609 m.
    """
    hits = []
    hit_names = set()

    sql_poly = """
        SELECT id, fuds_name, bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat,
               rings_json, source_url, dataset_date
        FROM fuds_mrs_polygons
        WHERE bbox_minLon <= ? AND bbox_maxLon >= ?
          AND bbox_minLat <= ? AND bbox_maxLat >= ?
    """
    for row in conn.execute(sql_poly, (lon, lon, lat, lat)).fetchall():
        _, name, _, _, _, _, rings_json, source_url, dataset_date = row
        rings = json.loads(rings_json)
        if point_in_rings(lon, lat, rings):
            hits.append(Record(
                name=name, distance_m=0,
                reported=None, status=None, substance=None,
                source_url=source_url, dataset_date=dataset_date,
            ))
            if name:
                hit_names.add(name)

    # Property points. The Corps put some properties on a shared default point (42 Seattle properties sit on one
    # downtown coordinate, 15 sit at 0,0). Like tank records on a shared default point, properties whose point
    # is shared with SHARED_FUDS_MIN - 1 or more other properties are left out: their real place is unknown (US-33).
    minLon, maxLon, minLat, maxLat = bbox_for_radius(lat, lon, DIST_FUDS_M)
    rows = conn.execute(
        "SELECT t.name, t.lat, t.lon, t.reported, t.status, t.substance, t.source_url, t.dataset_date "
        "FROM fuds_idx i JOIN fuds t ON t.id = i.id "
        "WHERE i.minLon <= ? AND i.maxLon >= ? AND i.minLat <= ? AND i.maxLat >= ?",
        (maxLon, minLon, maxLat, minLat),
    ).fetchall()
    shared = {}
    point_records = []
    for name, rlat, rlon, reported, status, substance, source_url, dataset_date in rows:
        d = haversine_m(lat, lon, rlat, rlon)
        if d > DIST_FUDS_M:
            continue
        if (rlat, rlon) not in shared:
            shared[(rlat, rlon)] = fuds_point_names(conn, rlat, rlon)
        if shared[(rlat, rlon)] >= SHARED_FUDS_MIN:
            continue
        point_records.append(Record(name=name, distance_m=d, reported=reported, status=status,
                                    substance=substance, source_url=source_url, dataset_date=dataset_date))
    point_records.sort(key=lambda r: r.distance_m)
    for rec in point_records:
        if rec.name not in hit_names:
            hits.append(rec)
            hit_names.add(rec.name)

    hits.sort(key=lambda r: r.distance_m)
    return hits[:MAX_RECORDS_PER_LAYER]


def query_wells(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """Return orphaned wells within 1,000 m, sorted by distance."""
    return _query_point_layer(conn, "wells", "wells_idx", lat, lon, DIST_WELLS_M)


RADON_REPORT_URL = "https://pubs.usgs.gov/publication/ofr93292"


def query_radon(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """
    Return radon polygon records where the query point falls inside a GRP==1 (high) polygon.
    Returns list[Record] with distance_m=0.
    """
    sql = """
        SELECT id, area_name, description, grp,
               bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat,
               rings_json, source_url, dataset_date
        FROM radon_polygons
        WHERE grp = 1
          AND bbox_minLon <= ? AND bbox_maxLon >= ?
          AND bbox_minLat <= ? AND bbox_maxLat >= ?
    """
    hits = []
    for row in conn.execute(sql, (lon, lon, lat, lat)).fetchall():
        _, name, desc, grp, _, _, _, _, rings_json, source_url, dataset_date = row
        rings = json.loads(rings_json)
        if point_in_rings(lon, lat, rings):
            hits.append(Record(
                name=name or desc, distance_m=0,
                reported=None, status=None, substance=None,
                # The ArcGIS layer URL is not readable by a person; link the USGS report the map comes from.
                source_url=RADON_REPORT_URL, dataset_date=dataset_date,
            ))
    return hits[:MAX_RECORDS_PER_LAYER]


def query_cemeteries(conn: sqlite3.Connection, lat: float, lon: float) -> list:
    """Return cemetery records within 200 m, sorted by distance."""
    return _query_point_layer(conn, "cemeteries", "cemeteries_idx", lat, lon, DIST_CEMETERY_M)


# ---------------------------------------------------------------------------
# Nearest-record helper (for empty-state context)
# ---------------------------------------------------------------------------

def _nearest_in_layer(conn, table, idx_table, lat, lon):
    """Return the nearest record within DIST_NEAREST_M, or None."""
    results = _query_point_layer(conn, table, idx_table, lat, lon, DIST_NEAREST_M)
    if results:
        r = results[0]
        return {"name": r.name, "distance_m": round(r.distance_m)}
    return None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def find_haunts(lat: float, lon: float, conn: sqlite3.Connection,
                address_used: str = "") -> HauntResult:
    """
    Run all hazard queries and return a HauntResult.
    FEMA flood is not queried here; the caller is responsible for adding it.
    """
    result = HauntResult(lat=lat, lon=lon, address_used=address_used)

    ust_recs = query_ust(conn, lat, lon)
    if ust_recs:
        result.haunts.append(HauntLayer(layer="ust", is_hazard=True, records=ust_recs))

    npl_recs = query_npl(conn, lat, lon)
    if npl_recs:
        result.haunts.append(HauntLayer(layer="superfund", is_hazard=True, records=npl_recs))

    fuds_recs = query_fuds(conn, lat, lon)
    if fuds_recs:
        result.haunts.append(HauntLayer(layer="fuds", is_hazard=True, records=fuds_recs))

    wells_recs = query_wells(conn, lat, lon)
    if wells_recs:
        result.haunts.append(HauntLayer(layer="wells", is_hazard=True, records=wells_recs))

    radon_recs = query_radon(conn, lat, lon)
    if radon_recs:
        result.haunts.append(HauntLayer(layer="radon", is_hazard=True, records=radon_recs))

    cem_recs = query_cemeteries(conn, lat, lon)
    if cem_recs:
        result.haunts.append(HauntLayer(layer="cemetery", is_hazard=False, records=cem_recs))

    # Nearest records for every point layer (for empty-state context)
    # Note: "cemetery" is NOT included per US-8, AC 34
    result.nearest = {
        "ust":       _nearest_in_layer(conn, "ust",   "ust_idx",   lat, lon),
        "superfund": _nearest_in_layer(conn, "npl",   "npl_idx",   lat, lon),
        "fuds":      _nearest_in_layer(conn, "fuds",  "fuds_idx",  lat, lon),
        "wells":     _nearest_in_layer(conn, "wells", "wells_idx", lat, lon),
    }

    result.empty = len(result.haunts) == 0

    return result
