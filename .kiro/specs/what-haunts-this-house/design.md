# Design — What Haunts This House

---

## Architecture

```
Browser
  │  GET /               → static index.html (shell)
  │  GET /static/*       → CSS, JS, SVG assets
  │  GET /api/haunts?... → JSON hazard results
  ▼
Python 3.12 stdlib HTTP server  (server/server.py)
  ├── geocode.py          US Census Geocoder with OpenStreetMap Nominatim fallback (live HTTP)
  ├── fema.py             FEMA NFHL live query (live HTTP)
  └── lookup.py           Spatial queries against SQLite R*Tree

SQLite (data/haunts.db)
  ├── R*Tree virtual tables  (one per point-geometry layer)
  ├── Polygon tables          (Superfund boundaries, FUDS MRS, radon zones)
  └── Attribute tables        (record fields per layer)
```

The server is a single process. It opens `haunts.db` read-only on startup and holds the connection for the lifetime of the process.

---

## Data model (SQLite)

### Point layers — R\*Tree index pattern

Each point-geometry layer has two tables:

```sql
-- Spatial index (minX = maxX = lon, minY = maxY = lat for point records)
CREATE VIRTUAL TABLE ust_idx USING rtree(
    id,          -- integer primary key, matches ust.rowid
    minLon, maxLon,
    minLat, maxLat
);

-- Attribute table
CREATE TABLE ust (
    id          INTEGER PRIMARY KEY,
    lon         REAL NOT NULL,
    lat         REAL NOT NULL,
    name        TEXT,          -- facility name
    reported    TEXT,          -- ISO-8601 date or NULL
    status      TEXT,          -- e.g. "Open", "Closed"
    substance   TEXT,
    source_url  TEXT,
    dataset_date TEXT          -- last-updated date of the dataset
);
```

The same pattern applies to: `npl` (Superfund points), `fuds` (FUDS property points), `wells`.

### Polygon layers — point-in-polygon tables

For layers where the trigger is polygon containment (Superfund boundaries, FUDS Munitions Response Sites, radon potential zones), polygons are stored as WKT or as pre-rasterised bounding boxes with an exact geometry check:

```sql
CREATE TABLE npl_polygons (
    id          INTEGER PRIMARY KEY,
    npl_id      INTEGER REFERENCES npl(id),
    bbox_minLon REAL, bbox_maxLon REAL,
    bbox_minLat REAL, bbox_maxLat REAL,
    geom_wkt    TEXT NOT NULL   -- WKT POLYGON for exact pip check
);
CREATE INDEX npl_polygons_bbox ON npl_polygons(bbox_minLon, bbox_maxLon, bbox_minLat, bbox_maxLat);
```

The same pattern applies to `fuds_mrs_polygons` and `radon_polygons`. Radon polygons are stored only for rows where `GRP == 1` (the USGS "high" class, Radon Index 12+, aligned with EPA radon zone 1; GRP 3 is the low class, verified against the RI values in the data).

### numbers.json schema (excerpt)

```json
{
  "generated_at": "ISO-8601 timestamp",
  "ust_release_count": 123456,
  "npl_site_count": 1340,
  "fuds_property_count": 4500,
  "well_count": 130121,
  "radon_high_zone_area_km2": 999999,
  "proof_number_sample_size": 10000,
  "proof_number_pct_with_hazard": 42.3
}
```

---

## Lookup algorithm

`lookup.py` exposes one function:

```python
def find_haunts(lat: float, lon: float) -> HauntResult
```

### Step-by-step

1. **UST releases** — R\*Tree range query within a bounding box that bounds a 457 m circle, then filter by exact great-circle distance ≤ 457 m. Return all matches sorted by distance; ghost shows the nearest.

2. **Superfund** — Two sub-queries:
   a. Polygon check: candidate polygons whose bbox overlaps the query point, then exact WKT point-in-polygon test.
   b. Point buffer: R\*Tree range query within bbox bounding 1,609 m, filter by distance ≤ 1,609 m.
   Trigger if either sub-query returns a row.

3. **FUDS** — Same two-sub-query structure as Superfund (MRS polygon OR property point within 1,609 m).

4. **Orphaned wells** — R\*Tree range query within bbox bounding 1,000 m, filter by distance ≤ 1,000 m.

5. **Brownfields** — *(removed; no national point dataset available.)*

6. **Radon** — Polygon check only: candidate polygons whose bbox contains the point, then exact point-in-polygon test for zones where `GRP == 1` (high potential).

7. **Radon** — Polygon check only: candidate polygons whose bbox contains the point, then exact point-in-polygon test for zones where `GRP == 1` (high potential).

8. **Cemeteries** — *(dropped for launch; code path present but layer ships empty and is hidden.)*

9. **FEMA flood** — HTTP call to the FEMA NFHL flood zones with a 4.5 s timeout, through Esri Living Atlas' copy of the layer (USA Flood Hazard Areas) because hazards.fema.gov resets connections from Fly. Inside = SFHA_TF "T". Returns zone designation string or timeout sentinel.

All DB steps run synchronously; FEMA runs concurrently with steps 1–7 using `threading.Thread` so the DB query and network call overlap.

### Bounding-box derivation

For a radius `r` metres around `(lat, lon)`:

```
Δlat = r / 111_320          # degrees per metre, N-S
Δlon = r / (111_320 * cos(radians(lat)))
bbox = (lon - Δlon, lon + Δlon, lat - Δlat, lat + Δlat)
```

This box is used in the R\*Tree `WHERE minLon <= maxQ AND maxLon >= minQ AND minLat <= maxQ AND maxLat >= minQ` query. It over-selects; the subsequent distance filter is exact.

### Distance function

```python
def haversine_m(lat1, lon1, lat2, lon2) -> float:
    # standard haversine, returns metres, Earth radius 6_371_000 m
```

---

## API contract

### `GET /api/haunts`

Accepts either form:

| Parameter | Type | Required | Notes |
|---|---|---|---|
| `address` | string | one of address or lat+lon | URL-encoded US address |
| `lat` | float | one of address or lat+lon | WGS-84 latitude |
| `lon` | float | one of address or lat+lon | WGS-84 longitude |

Both forms are equivalent after geocoding. `lat`+`lon` skips the Census Geocoder call.

#### Success response `200 OK`

```json
{
  "query": {
    "lat": 37.7749,
    "lon": -122.4194,
    "address_used": "City Hall, San Francisco, CA",
    "geocoder": "census"
  },
  "haunts": [
    {
      "layer": "ust",
      "label": "Leaking underground storage tank",
      "distance_m": 140,
      "caption": "A leaking fuel tank was reported 140 m away, 2009.",
      "record": {
        "name": "Acme Gas Station",
        "reported": "2009-03-14",
        "status": "Open",
        "substance": "Gasoline",
        "source_url": "https://...",
        "dataset_date": "2024-11-01"
      },
      "is_hazard": true,
      "next_step": "Contact your state environmental agency for current remediation status."
    }
  ],
  "flood": {
    "status": "inside_sfha",   // "inside_sfha" | "outside_sfha" | "timeout" | "error"
    "zone": "AE",
    "source_url": "https://msc.fema.gov/..."
  },
  "empty": false
}
```

`haunts` is an empty array when no layer triggers; `empty` is `true`. The `flood` object is always present. `query.geocoder` is `"census"` when the US Census Geocoder placed the address, `"osm"` when OpenStreetMap Nominatim placed it, and `null` when coordinates were supplied directly.

#### Error responses

| Condition | Status | Body |
|---|---|---|
| Neither `address` nor `lat`+`lon` supplied | `400` | `{"error": "address or lat+lon required"}` |
| `lat` or `lon` out of US bounds (approx) | `400` | `{"error": "coordinates outside supported range"}` |
| Both geocoders find no match | `404` | `{"error": "address_not_found"}` |
| Both geocoders unreachable | `502` | `{"error": "geocoder_unavailable"}` |
| Internal error | `500` | `{"error": "internal_error"}` |

All error bodies are JSON with a single `"error"` key containing a machine-readable slug.

---

## Error handling

- **Census Geocoder timeout** (8 s) or no match: fall back to OpenStreetMap Nominatim once (US only, house- or street-level, at most 1 request/s). The fallback is never silent: when OSM places the address `query.geocoder` is `"osm"` and the page shows "Address located with OpenStreetMap (© OpenStreetMap contributors)". If both geocoders find no match, return `404 address_not_found`. If both are unreachable, return `502 geocoder_unavailable`. *(US-1, AC 2, 4, 5)*
- **FEMA timeout** (4.5 s): return `200` with `flood.status = "timeout"`. The partial result (all DB layers) is still useful. *(US-4, AC 18)*
- **DB read error**: return `500 internal_error` and log the exception server-side. Never surface a stack trace to the client.
- **Malformed address string**: pass to Census Geocoder as-is; return its result. If it matches, proceed; if not, attempt OSM fallback, then return `404 address_not_found`.

---

## Correctness properties for Hypothesis

These properties are intended for `tests/test_lookup.py` using `hypothesis.strategies`.

| # | Property | Strategy |
|---|---|---|
| P1 | For any point strictly outside all trigger distances, `find_haunts` returns an empty `haunts` list for that layer. | Generate (lat, lon) + synthetic record placed at distance > threshold; assert layer absent. |
| P2 | For any point strictly inside a trigger distance, the matching layer appears in `haunts`. | Generate (lat, lon) + synthetic record placed at distance ≤ threshold; assert layer present. |
| P3 | `distance_m` in every haunt equals `haversine_m(query_lat, query_lon, record_lat, record_lon)` to within 1 m. | Generate arbitrary query point and record point; compare. |
| P4 | The bounding-box over-selection never misses a record within the trigger radius. | For any (lat, lon) and any record within radius, it must appear in the R\*Tree candidate set before distance filtering. |
| P5 | `find_haunts` is idempotent: calling it twice with the same inputs returns identical results. | Generate arbitrary (lat, lon); assert two calls are equal. |
| P6 | A query at a sample-place coordinate matches at least the records that a manual bounding-box query on the DB returns for that point. | Parametrised over the three sample places. |
| P7 | No haunt caption contains the words "contaminated", "toxic", "dangerous", or "unsafe" unless the source record field itself contains them. | Generate arbitrary DB rows; assert caption text. |
