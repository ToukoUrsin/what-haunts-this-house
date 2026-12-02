#!/usr/bin/env python3
"""
build_db.py — build data/haunts.db from data/raw/*.jsonl.

Idempotent: builds to a temp file then atomically renames it.
Prints row counts per layer.
Writes data/sources.json with per-layer metadata.

Usage:
    python3 scripts/build_db.py [--db PATH]
"""

import argparse
import difflib
import json
import math
import os
import re
import sqlite3
import sys
import tempfile
import zipfile

# USGS GRP classes: 1 = high (Radon Index 12+), 2 = moderate, 3 = low.
HIGH_RADON_GRP = 1
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
RAW = ROOT / "data" / "raw"
DATA = ROOT / "data"


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def rings_bbox(rings: list) -> tuple:
    """Return (minLon, maxLon, minLat, maxLat) for a list-of-rings."""
    lons, lats = [], []
    for ring in rings:
        for coord in ring:
            lons.append(coord[0])
            lats.append(coord[1])
    return min(lons), max(lons), min(lats), max(lats)


def point_in_rings(lon: float, lat: float, rings: list) -> bool:
    """
    Ray-casting point-in-polygon test.
    rings[0] is the outer ring; rings[1:] are holes (subtracted).
    Returns True if the point is inside the outer ring and outside all holes.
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
# Schema
# ---------------------------------------------------------------------------

SCHEMA = """
-- LUST (leaking underground storage tanks)
CREATE TABLE IF NOT EXISTS ust (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,
    reported    TEXT,
    status      TEXT,
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT,
    place_doubt TEXT
);
CREATE INDEX IF NOT EXISTS ust_source ON ust(source_url);
CREATE VIRTUAL TABLE IF NOT EXISTS ust_idx USING rtree(
    id, minLon, maxLon, minLat, maxLat
);

-- NPL Superfund points
CREATE TABLE IF NOT EXISTS npl (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,
    reported    TEXT,
    status      TEXT,
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS npl_idx USING rtree(
    id, minLon, maxLon, minLat, maxLat
);

-- NPL Superfund boundary polygons
CREATE TABLE IF NOT EXISTS npl_polygons (
    id          INTEGER PRIMARY KEY,
    npl_site_name TEXT,
    bbox_minLon REAL, bbox_maxLon REAL,
    bbox_minLat REAL, bbox_maxLat REAL,
    rings_json  TEXT NOT NULL,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE INDEX IF NOT EXISTS npl_polygons_bbox
    ON npl_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

-- FUDS property points
CREATE TABLE IF NOT EXISTS fuds (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,
    reported    TEXT,
    status      TEXT,
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS fuds_idx USING rtree(
    id, minLon, maxLon, minLat, maxLat
);

-- FUDS MRS polygons
CREATE TABLE IF NOT EXISTS fuds_mrs_polygons (
    id          INTEGER PRIMARY KEY,
    fuds_name   TEXT,
    bbox_minLon REAL, bbox_maxLon REAL,
    bbox_minLat REAL, bbox_maxLat REAL,
    rings_json  TEXT NOT NULL,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE INDEX IF NOT EXISTS fuds_mrs_polygons_bbox
    ON fuds_mrs_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

-- Orphaned wells
CREATE TABLE IF NOT EXISTS wells (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,
    reported    TEXT,
    status      TEXT,
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS wells_idx USING rtree(
    id, minLon, maxLon, minLat, maxLat
);

-- Radon polygons (GRP == 1, high, only)
CREATE TABLE IF NOT EXISTS radon_polygons (
    id          INTEGER PRIMARY KEY,
    area_name   TEXT,
    description TEXT,
    grp         INTEGER,
    bbox_minLon REAL, bbox_maxLon REAL,
    bbox_minLat REAL, bbox_maxLat REAL,
    rings_json  TEXT NOT NULL,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE INDEX IF NOT EXISTS radon_polygons_bbox
    ON radon_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);

-- Cemeteries (non-hazard)
CREATE TABLE IF NOT EXISTS cemeteries (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,
    reported    TEXT,
    status      TEXT,
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT
);
CREATE VIRTUAL TABLE IF NOT EXISTS cemeteries_idx USING rtree(
    id, minLon, maxLon, minLat, maxLat
);
"""


def create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.commit()


# ---------------------------------------------------------------------------
# Meta helpers
# ---------------------------------------------------------------------------

def load_meta(name: str) -> dict:
    path = RAW / f"{name}.meta.json"
    if path.exists() and path.stat().st_size > 0:
        try:
            return json.loads(path.read_text())
        except Exception:
            pass
    return {}


def read_jsonl(name: str):
    path = RAW / name
    if not path.exists():
        print(f"  WARNING: {path} not found, skipping", file=sys.stderr)
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                yield json.loads(line)


# ---------------------------------------------------------------------------
# Source URL helpers
# ---------------------------------------------------------------------------

def parse_npl_source_url(site_progress_profile: str | None) -> str | None:
    """Extract the href from the Site_Progress_Profile HTML snippet."""
    if not site_progress_profile:
        return None
    m = re.search(r'href="([^"]+)"', site_progress_profile)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Layer loaders
# ---------------------------------------------------------------------------

def nice_name(s):
    """Tidy ALL-CAPS agency names for display: "SHELL STATION #4" -> "Shell Station #4"."""
    s = " ".join((s or "").split())
    if not s:
        return None
    if s.upper() != s:
        return s
    def word(m):
        w = m.group(0)
        if w[0].isdigit():
            return w.lower()
        # Keep acronyms (no vowels: PCBS, USN, NJ) upper-case, except street and title abbreviations.
        if w in FIXED:
            return FIXED[w]
        if w in ACRONYMS or (len(w) >= 2 and not re.search(r"[AEIOUY]", w) and w not in KEEP_TITLE):
            return w
        return w.capitalize()
    return re.sub(r"[A-Za-z0-9][A-Za-z0-9']*", word, s)


ACRONYMS = {"US", "USA", "USN", "USAF", "USMC", "USS", "EPA", "DOD", "DOE", "AFB", "NAS", "USACE", "FUDS", "UST", "LUST", "VA", "IA", "GA", "CA", "FL", "KY", "MI", "NV", "NH", "NM", "NY", "ND", "NC", "SD", "SC", "TN", "TX", "UT", "VT", "WA", "WV", "WI", "WY", "MN", "MS", "MD", "MT", "NJ", "RI", "CT", "KS", "AZ", "AR", "AK", "IL", "NE"}
FIXED = {"PCBS": "PCBs", "PCB'S": "PCBs", "TCE": "TCE", "PCE": "PCE"}
KEEP_TITLE = {"STN", "ST", "RD", "DR", "HWY", "BLVD", "PKWY", "LN", "CT", "MT", "FT", "JR", "SR", "MR", "MRS", "MS", "DBA", "NW", "NE", "SW", "SE", "N", "S", "W"}


IMPRECISE_MATCH = {"Locality", "Postal", "PostalExt", "PostalLoc", "Fail", "StreetName"}


def record_url(layer_url: str, oid) -> str:
    """Per-record view on the agency's own ArcGIS service."""
    if oid is None:
        return layer_url
    return f"{layer_url}/query?where=OBJECTID%3D{int(oid)}&outFields=*&f=html"


def ms_to_date(v):
    """ArcGIS dates are epoch milliseconds; return YYYY-MM-DD or None."""
    if v in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(v) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    except (ValueError, OverflowError, OSError):
        return None


UST_SKIPPED = {"imprecise_location": 0, "no_coordinates": 0, "shared_point_several_towns": 0}
UST_PLACE_DOUBT = {"flagged": 0}


def haversine_m(lat1, lon1, lat2, lon2):
    p = math.pi / 180
    a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(a))


def _town_key(town: str) -> str:
    t = town.upper().replace("SAINT ", "ST ").replace("TOWNSHIP", "TWP")
    return re.sub(r"[^A-Z]", "", t)


def _same_town(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a)):
        return True
    return len(a) >= 5 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.8


def place_doubts(points, radius_m=3000.0, min_neighbours=5):
    """For each (lat, lon, town), the town when the point sits among records from other towns:
    at least min_neighbours records with a town lie within radius_m and none of them is the
    same town (allowing for typos). EPA's row for a Flint, MI point said Grand Blanc, 10 km
    away. Such records are kept but marked, since a nearby town line can also cause it."""
    cell = 0.02
    grid = {}
    keys = [_town_key(t) for _, _, t in points]
    for i, (lat, lon, _) in enumerate(points):
        grid.setdefault((int(lat // cell), int(lon // cell)), []).append(i)
    out = [None] * len(points)
    k = int(radius_m / 2000) + 1
    for i, (lat, lon, town) in enumerate(points):
        if not keys[i]:
            continue
        cy, cx = int(lat // cell), int(lon // cell)
        near = set()
        n = 0
        for dy in range(-k, k + 1):
            for dx in range(-k, k + 1):
                for j in grid.get((cy + dy, cx + dx), ()):
                    if j != i and keys[j] and haversine_m(lat, lon, points[j][0], points[j][1]) <= radius_m:
                        n += 1
                        near.add(keys[j])
        if n >= min_neighbours and keys[i] not in near and not any(_same_town(keys[i], o) for o in near):
            out[i] = town.title()
    return out


def load_ust(conn: sqlite3.Connection) -> int:
    """Leaking tank releases. Records whose location is only a city, ZIP code or
    street-name centroid (EPA's Address_Match_Type) are left out: they can be
    miles from the real site, far more than the 1,500 ft rule. So are records that
    share one exact point with records from another town: that point is a state or
    county default (for example Bethpage and Rye Brook, NY, both placed in Midtown
    Manhattan), not the site."""
    meta = load_meta("lust.jsonl")
    dataset_url = meta.get("url", "https://www.epa.gov/ust/ust-finder")
    dataset_date = meta.get("fetched_at", "")[:10] if meta.get("fetched_at") else None

    rows, towns = [], []
    for rec in read_jsonl("lust.jsonl"):
        try:
            lat, lon = float(rec.get("Latitude")), float(rec.get("Longitude"))
        except (ValueError, TypeError):
            UST_SKIPPED["no_coordinates"] += 1
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            UST_SKIPPED["no_coordinates"] += 1
            continue
        if (rec.get("Address_Match_Type") or "") in IMPRECISE_MATCH:
            UST_SKIPPED["imprecise_location"] += 1
            continue
        rows.append((
            lon, lat,
            nice_name(rec.get("Name")),
            ms_to_date(rec.get("Reported_Date")),
            (rec.get("Status") or "").strip() or None,
            (rec.get("Substance") or "").strip() or None,
            record_url(dataset_url, rec.get("OBJECTID")),
            dataset_date,
        ))
        towns.append(" ".join((rec.get("City") or "").upper().split()))

    at_point = {}
    for (lon, lat, *_), town in zip(rows, towns):
        at_point.setdefault((round(lat, 5), round(lon, 5)), set()).add(town)
    kept = []
    for row in rows:
        if len(at_point[(round(row[1], 5), round(row[0], 5))]) >= 2:
            UST_SKIPPED["shared_point_several_towns"] += 1
        else:
            kept.append(row)
    kept_towns = [t for row, t in zip(rows, towns) if len(at_point[(round(row[1], 5), round(row[0], 5))]) < 2]
    rows = kept
    doubts = place_doubts([(row[1], row[0], t) for row, t in zip(rows, kept_towns)])
    UST_PLACE_DOUBT["flagged"] = sum(1 for d in doubts if d)
    rows = [row + (d,) for row, d in zip(rows, doubts)]

    conn.executemany(
        "INSERT INTO ust (lon,lat,name,reported,status,substance,source_url,dataset_date,place_doubt) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.execute("INSERT INTO ust_idx SELECT id,lon,lon,lat,lat FROM ust")
    conn.commit()
    print(f"  ust skipped: {UST_SKIPPED}; point in doubt (kept, marked): {UST_PLACE_DOUBT}")
    return len(rows)

def load_npl(conn: sqlite3.Connection) -> tuple[int, int]:
    meta = load_meta("npl.jsonl")
    dataset_date = meta.get("fetched_at", "")[:10] if meta.get("fetched_at") else None

    point_rows = []
    for rec in read_jsonl("npl.jsonl"):
        lat = rec.get("Latitude")
        lon = rec.get("Longitude")
        if lat is None or lon is None:
            continue
        try:
            lat, lon = float(lat), float(lon)
        except (ValueError, TypeError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        source_url = parse_npl_source_url(rec.get("Site_Progress_Profile"))

        reported = rec.get("Listing_Date") or rec.get("Proposed_Date")
        if reported:
            # dates like "03/31/1989" -> "1989-03-31"
            parts = reported.split("/")
            if len(parts) == 3:
                reported = f"{parts[2]}-{parts[0]}-{parts[1]}"
            reported = reported[:10]

        point_rows.append((
            float(lon), float(lat),
            rec.get("Site_Name"),
            reported,
            rec.get("Status"),
            None,
            source_url,
            dataset_date,
        ))

    conn.executemany(
        "INSERT INTO npl (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        point_rows,
    )
    conn.execute("INSERT INTO npl_idx SELECT id,lon,lon,lat,lat FROM npl")

    # Boundaries
    bmeta = load_meta("npl_boundaries.jsonl")
    bdataset_date = bmeta.get("fetched_at", "")[:10] if bmeta.get("fetched_at") else None
    bdataset_url = bmeta.get("url", "")

    profile_by_id = {}
    for rec in read_jsonl("npl.jsonl"):
        url = parse_npl_source_url(rec.get("Site_Progress_Profile"))
        if rec.get("Site_EPA_ID") and url:
            profile_by_id[rec["Site_EPA_ID"]] = url

    poly_rows = []
    for rec in read_jsonl("npl_boundaries.jsonl"):
        geom = rec.get("geometry")
        if not geom:
            continue
        rings = geom.get("rings", [])
        if not rings:
            continue
        try:
            minLon, maxLon, minLat, maxLat = rings_bbox(rings)
        except Exception:
            continue
        poly_rows.append((
            nice_name(rec.get("SITE_NAME")),
            minLon, maxLon, minLat, maxLat,
            json.dumps(rings, separators=(",", ":")),
            profile_by_id.get(rec.get("EPA_ID")) or record_url(bdataset_url, rec.get("OBJECTID")),
            bdataset_date,
        ))

    conn.executemany(
        "INSERT INTO npl_polygons "
        "(npl_site_name,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        poly_rows,
    )
    conn.commit()
    return len(point_rows), len(poly_rows)


def load_fuds(conn: sqlite3.Connection) -> tuple[int, int]:
    meta = load_meta("fuds_points.jsonl")
    dataset_date = meta.get("fetched_at", "")[:10] if meta.get("fetched_at") else None

    point_rows = []
    for rec in read_jsonl("fuds_points.jsonl"):
        lat = rec.get("LATITUDE")
        lon = rec.get("LONGITUDE")
        if lat is None or lon is None:
            continue
        try:
            lat, lon = float(lat), float(lon)
        except (ValueError, TypeError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        source_url = rec.get("EMSMGMTACTIONPLANLINK") or meta.get("url", "")

        point_rows.append((
            float(lon), float(lat),
            nice_name(rec.get("FEATURENAME")),
            None,
            rec.get("STATUS"),
            None,
            source_url,
            dataset_date,
        ))

    conn.executemany(
        "INSERT INTO fuds (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        point_rows,
    )
    conn.execute("INSERT INTO fuds_idx SELECT id,lon,lon,lat,lat FROM fuds")

    # MRS polygons
    mmeta = load_meta("fuds_mrs.jsonl")
    mdataset_date = mmeta.get("fetched_at", "")[:10] if mmeta.get("fetched_at") else None
    mdataset_url = mmeta.get("url", "")

    link_by_property = {}
    for rec in read_jsonl("fuds_points.jsonl"):
        if rec.get("DODFUDSPROPERTYIDPK") and rec.get("EMSMGMTACTIONPLANLINK"):
            link_by_property[rec["DODFUDSPROPERTYIDPK"]] = rec["EMSMGMTACTIONPLANLINK"]

    poly_rows = []
    for rec in read_jsonl("fuds_mrs.jsonl"):
        geom = rec.get("geometry")
        if not geom:
            continue
        rings = geom.get("rings", [])
        if not rings:
            continue
        try:
            minLon, maxLon, minLat, maxLat = rings_bbox(rings)
        except Exception:
            continue
        site = (rec.get("DODFORMERLYUSEDDEFENSESITENAME") or "").strip()
        feature = (rec.get("FEATURENAME") or "").strip()
        poly_rows.append((
            f"{nice_name(site)}: {feature}" if site and feature else (nice_name(site) or feature or None),
            minLon, maxLon, minLat, maxLat,
            json.dumps(rings, separators=(",", ":")),
            link_by_property.get(rec.get("FUDSPROPERTYID")) or record_url(mdataset_url, rec.get("OBJECTID")),
            mdataset_date,
        ))

    conn.executemany(
        "INSERT INTO fuds_mrs_polygons "
        "(fuds_name,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        poly_rows,
    )
    conn.commit()
    return len(point_rows), len(poly_rows)


def load_wells(conn: sqlite3.Connection) -> int:
    meta = load_meta("wells.jsonl")
    dataset_url = meta.get("url", "https://www.usgs.gov/")
    dataset_date = meta.get("fetched_at", "")[:10] if meta.get("fetched_at") else None

    rows = []
    for rec in read_jsonl("wells.jsonl"):
        lat = rec.get("latitude")
        lon = rec.get("longitude")
        if lat is None or lon is None:
            continue
        try:
            lat, lon = float(lat), float(lon)
        except (ValueError, TypeError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue

        rows.append((
            float(lon), float(lat),
            (rec.get("well_name") or "").strip() or "Unnamed well",
            None,
            rec.get("status"),
            rec.get("type"),
            record_url(dataset_url, rec.get("OBJECTID")),
            dataset_date,
        ))

    conn.executemany(
        "INSERT INTO wells (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.execute("INSERT INTO wells_idx SELECT id,lon,lon,lat,lat FROM wells")
    conn.commit()
    return len(rows)


def load_radon(conn: sqlite3.Connection) -> int:
    meta = load_meta("radon.jsonl")
    dataset_url = meta.get("url", "https://www.usgs.gov/")
    dataset_date = meta.get("fetched_at", "")[:10] if meta.get("fetched_at") else None

    rows = []
    for rec in read_jsonl("radon.jsonl"):
        if rec.get("GRP") != HIGH_RADON_GRP:
            continue
        geom = rec.get("geometry")
        if not geom:
            continue
        rings = geom.get("rings", [])
        if not rings:
            continue
        try:
            minLon, maxLon, minLat, maxLat = rings_bbox(rings)
        except Exception:
            continue
        rows.append((
            rec.get("AREANAME"),
            rec.get("DESCRIPTIO"),
            int(rec.get("GRP")),
            minLon, maxLon, minLat, maxLat,
            json.dumps(rings, separators=(",", ":")),
            dataset_url,
            dataset_date,
        ))

    conn.executemany(
        "INSERT INTO radon_polygons "
        "(area_name,description,grp,bbox_minLon,bbox_maxLon,bbox_minLat,bbox_maxLat,rings_json,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.commit()
    return len(rows)


def load_cemeteries(conn: sqlite3.Connection) -> int:
    """Read data/raw/cemeteries.jsonl (OpenStreetMap: landuse=cemetery or amenity=grave_yard).

    GNIS no longer carries a Cemetery feature class in DomesticNames, so cemeteries
    come from OpenStreetMap (ODbL). Cemeteries are a friendly non-hazard layer.
    """
    meta = load_meta("cemeteries.jsonl")
    dataset_date = meta.get("fetched_at", "")[:10] or None
    rows = []
    for rec in read_jsonl("cemeteries.jsonl"):
        lat, lon = rec.get("lat"), rec.get("lon")
        if lat is None or lon is None:
            continue
        osm = rec.get("osm", "")
        kind = {"n": "node", "w": "way", "r": "relation"}.get(osm[:1], "")
        url = f"https://www.openstreetmap.org/{kind}/{osm[1:]}" if kind else "https://www.openstreetmap.org/"
        rows.append((float(lon), float(lat), rec.get("name") or "Unnamed cemetery", None, None, None, url, dataset_date))
    conn.executemany(
        "INSERT INTO cemeteries (lon,lat,name,reported,status,substance,source_url,dataset_date) "
        "VALUES (?,?,?,?,?,?,?,?)",
        rows,
    )
    conn.execute("INSERT INTO cemeteries_idx SELECT id,lon,lon,lat,lat FROM cemeteries")
    conn.commit()
    return len(rows)


# ---------------------------------------------------------------------------
# sources.json writer
# ---------------------------------------------------------------------------

def write_sources(counts: dict) -> None:
    layers = {
        "ust":          {"label": "Leaking Underground Storage Tanks", "file": "lust.jsonl"},
        "npl":          {"label": "Superfund NPL Sites (points)",      "file": "npl.jsonl"},
        "npl_polygons": {"label": "Superfund NPL Boundaries",          "file": "npl_boundaries.jsonl"},
        "fuds":         {"label": "FUDS Property Points",              "file": "fuds_points.jsonl"},
        "fuds_mrs":     {"label": "FUDS MRS Polygons",                 "file": "fuds_mrs.jsonl"},
        "wells":        {"label": "Orphaned Oil/Gas Wells",            "file": "wells.jsonl"},
        "radon":        {"label": "Radon High-Potential Polygons",     "file": "radon.jsonl"},
        "cemeteries":   {"label": "Cemeteries (OpenStreetMap)",        "file": "cemeteries.jsonl"},
    }
    out = {}
    for key, info in layers.items():
        if key == "cemeteries" and not counts.get(key):
            continue  # cemetery layer not shipped (no complete US source fetched)
        meta_name = info["file"].replace(".zip", ".jsonl")
        meta = load_meta(meta_name)
        out[key] = {
            "label": info["label"],
            "row_count": counts.get(key, 0),
            "source_url": meta.get("url", ""),
            "fetched_at": meta.get("fetched_at", ""),
        }
        if key == "ust":
            out[key]["skipped"] = dict(UST_SKIPPED)
            out[key]["point_in_doubt"] = UST_PLACE_DOUBT["flagged"]
    (DATA / "sources.json").write_text(
        json.dumps(out, indent=2) + "\n", encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def build(db_path: Path) -> None:
    tmp = db_path.with_suffix(".tmp")
    if tmp.exists():
        tmp.unlink()

    conn = sqlite3.connect(str(tmp))
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")

    print("Creating schema...")
    create_schema(conn)

    print("Loading LUST (leaking underground storage tanks)...")
    n_ust = load_ust(conn)
    print(f"  ust: {n_ust:,} rows")

    print("Loading Superfund NPL...")
    n_npl, n_npl_poly = load_npl(conn)
    print(f"  npl points: {n_npl:,} rows")
    print(f"  npl_polygons: {n_npl_poly:,} rows")

    print("Loading FUDS...")
    n_fuds, n_fuds_mrs = load_fuds(conn)
    print(f"  fuds points: {n_fuds:,} rows")
    print(f"  fuds_mrs_polygons: {n_fuds_mrs:,} rows")

    print("Loading orphaned wells...")
    n_wells = load_wells(conn)
    print(f"  wells: {n_wells:,} rows")

    print("Loading radon polygons (GRP == 1, high, only)...")
    n_radon = load_radon(conn)
    print(f"  radon_polygons: {n_radon:,} rows")

    print("Loading cemeteries from cemeteries.jsonl (OpenStreetMap)...")
    n_cem = load_cemeteries(conn)
    print(f"  cemeteries: {n_cem:,} rows")

    # Ship a single self-contained file (no -wal/-shm) that opens read-only anywhere.
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("VACUUM")
    conn.close()

    # Atomic rename
    tmp.rename(db_path)
    print(f"\nDatabase written to {db_path}")

    counts = {
        "ust": n_ust,
        "npl": n_npl,
        "npl_polygons": n_npl_poly,
        "fuds": n_fuds,
        "fuds_mrs": n_fuds_mrs,
        "wells": n_wells,
        "radon": n_radon,
        "cemeteries": n_cem,
    }
    write_sources(counts)
    print(f"sources.json written to {DATA / 'sources.json'}")


def main():
    parser = argparse.ArgumentParser(description="Build data/haunts.db from raw JSONL files")
    parser.add_argument("--db", default=str(DATA / "haunts.db"), help="Output DB path")
    args = parser.parse_args()
    build(Path(args.db))


if __name__ == "__main__":
    main()
