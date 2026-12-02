# Design — What Haunts This House

---

## Architecture

```
Browser
  │  GET /               → static index.html (shell)
  │  GET /static/*       → CSS, JS, SVG assets
  │  GET /api/haunts?... → JSON hazard results (DB layers; flood status = "pending")
  │  GET /api/flood?...  → JSON flood result (filled in after DB layers render)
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

The page shows DB-layer results immediately from `/api/haunts` (with `flood=later`), then fills the flood window when `/api/flood` answers separately. This keeps the median lookup fast regardless of FEMA response time.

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
    status      TEXT,          -- e.g. "Open", "Closed"; EPA also uses "Unkown" (sic)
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
  "fuds_property_count": 8837,
  "well_count": 130121,
  "radon_high_zone_area_km2": 999999,
  "proof_number_sample_size": 10000,
  "proof_number_pct_with_hazard": 42.3,
  "share_open_tank_case_pct": 18.4,
  "share_open_tank_case_ci95_pct": [16.8, 20.1]
}
```

`share_open_tank_case_pct` is the share of sample addresses within 457 m of at least one UST record whose `status` is exactly `"Open"`. Computed with the same Wilson 95% interval as the headline figure. *(US-6, AC 30)*

---

## Lookup algorithm

`lookup.py` exposes one function:

```python
def find_haunts(lat: float, lon: float) -> HauntResult
```

### Step-by-step

1. **UST releases** — R\*Tree range query within a bounding box that bounds a 457 m circle, then filter by exact great-circle distance ≤ 457 m. Return all matches sorted by distance; ghost shows the nearest. Each returned `Record` includes an `open` boolean (`True` iff `status == "Open"`).

2. **Superfund** — Two sub-queries:
   a. Polygon check: candidate polygons whose bbox overlaps the query point, then exact WKT point-in-polygon test.
   b. Point buffer: R\*Tree range query within bbox bounding 1,609 m, filter by distance ≤ 1,609 m.
   Trigger if either sub-query returns a row.

3. **FUDS** — Same two-sub-query structure as Superfund (MRS polygon OR property point within 1,609 m). A property point that the Corps also gave to two or more differently named properties (`fuds_point_names(conn, lat, lon) >= SHARED_FUDS_MIN`, 3) is a shared default point and is left out; MRS polygon hits are kept. *(US-33, AC 90)*

4. **Orphaned wells** — R\*Tree range query within bbox bounding 1,000 m, filter by distance ≤ 1,000 m.

5. **Brownfields** — *(removed; no national point dataset available.)*

6. **Radon** — Polygon check only: candidate polygons whose bbox contains the point, then exact point-in-polygon test for zones where `GRP == 1` (high potential).

7. **Cemeteries** — *(dropped for launch; code path present but layer ships empty and is hidden.)*

8. **FEMA flood** — HTTP call to the FEMA NFHL flood zones with a short timeout (`FEMA_TIMEOUT_S`, defined in `server/fema.py`). Inside = SFHA_TF "T". Returns zone designation string or timeout sentinel. The `/api/flood` endpoint uses a longer timeout (`FLOOD_LATER_TIMEOUT_S`, defined in `server/server.py`) for the follow-up call the browser makes after the DB results render.

All DB steps run synchronously; the browser requests FEMA separately via `/api/flood` so DB results are never held up.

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

## Address validation (server-side)

Before geocoding, `server.py` validates the address string: *(US-1, AC 7)*

- Length > 200 characters → `400 {"error": "address_incomplete"}`
- No leading house number (no digit before the first space or comma) → `400 {"error": "address_incomplete"}`
- No city component (a comma-separated part after the street) and no 5-digit ZIP code → `400 {"error": "address_incomplete"}`

These checks run before any geocoder call. Any remaining invalid input is passed to the Census Geocoder as-is; if it finds no match the normal `404 address_not_found` path applies. No address string input may produce a `500` response.

---

## OpenStreetMap house-number guard

When the Census Geocoder finds no match and the OSM fallback is used, the result is accepted only if the Nominatim response includes a `house_number` field in its `address` object. A result without `house_number` (a street-only centroid) is treated as not found. *(US-1, AC 2)*

---

## API contract

### `GET /api/haunts`

Accepts either form:

| Parameter | Type | Required | Notes |
|---|---|---|---|
| `address` | string | one of address or lat+lon | URL-encoded US address |
| `lat` | float | one of address or lat+lon | WGS-84 latitude |
| `lon` | float | one of address or lat+lon | WGS-84 longitude |
| `flood` | string | no | Pass `"later"` to skip FEMA and return `flood.status = "pending"` |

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
      "is_hazard": true,
      "records": [
        {
          "name": "Acme Gas Station",
          "distance_m": 140,
          "reported": "2009-03-14",
          "status": "Open",
          "open": true,
          "substance": "Gasoline",
          "source_url": "https://...",
          "dataset_date": "2024-11-01"
        }
      ]
    }
  ],
  "flood": {
    "status": "pending",
    "zone": null,
    "source_url": ""
  },
  "nearest": {
    "ust":       {"name": "Acme Gas Station", "distance_m": 140},
    "superfund": {"name": "Bayou Bonfouca",   "distance_m": 4200},
    "fuds":      null,
    "wells":     null
  },
  "empty": false
}
```

The `nearest` object contains keys for `"ust"`, `"superfund"`, `"fuds"`, and `"wells"` only. The `"cemetery"` key is not included. *(US-8, AC 34)*

Each UST record includes an `"open"` boolean. *(US-8, AC 35)*

`haunts` is an empty array when no layer triggers; `empty` is `true`. The `flood` object is always present. `query.geocoder` is `"census"` when the US Census Geocoder placed the address, `"osm"` when OpenStreetMap Nominatim placed it, and `null` when coordinates were supplied directly.

#### Error responses

| Condition | Status | Body |
|---|---|---|
| Neither `address` nor `lat`+`lon` supplied | `400` | `{"error": "address or lat+lon required"}` |
| Address fails validation (too long, no house number, no city/ZIP) | `400` | `{"error": "address_incomplete"}` |
| `lat` or `lon` out of US bounds (approx) | `400` | `{"error": "coordinates outside supported range"}` |
| Both geocoders find no match | `404` | `{"error": "address_not_found"}` |
| Both geocoders unreachable | `502` | `{"error": "geocoder_unavailable"}` |
| Internal error | `500` | `{"error": "internal_error"}` |

No address string input may cause a `500` response; malformed strings are caught by validation or by the geocoder's not-found path.

---

## Hook exit codes *(US-9, AC 37–38)*

Both hooks use `bash -c 'set -o pipefail; <command> | tail -N'` so the pipeline exit code is the check/test exit code, not `tail`'s. Alternatively the `tail` pipe is dropped entirely and the full output is returned. Either way, a non-zero exit from `scripts/check_honesty.py` or `pytest` causes the hook to report failure.

---

## Junk record name normalisation *(US-10, AC 39)*

A set of known junk names is defined in `static/app.js` as `JUNK_NAMES` (a `Set` of lowercase strings). Before displaying any record name — in the resident row, the detail panel record list, and the empty-state nearest list — the front end passes it through `cleanName(raw)`:

```js
const JUNK_NAMES = new Set([
  "property", "commercial property", "unknown", "no location aid",
  "in dot row", "closed-lackof recent info", "n/a", "none", ""
]);
function cleanName(raw) {
  if (!raw || JUNK_NAMES.has(String(raw).trim().toLowerCase()))
    return "Unnamed site (the agency gave no name)";
  return raw;
}
```

The raw value is never rendered.

---

## FUDS "no cleanup needed" plain-language status *(US-11, AC 40–41)*

`app.js` maps the FUDS status string to plain language:

```js
function fudsStatus(r) {
  if (/properties without projects/i.test(r.status || ""))
    return "No cleanup project needed (USACE)";
  return r.status || "";
}
```

`isQuiet()` is extended: a FUDS window whose every record has status `"Properties without projects"` is treated as quiet (faint ghost), the same rule as a closed tank window.

---

## Full empty-state detail *(US-12, AC 42)*

When `empty` is `true`, the empty-state block shows one line per hazard kind, not just the point layers that happen to have a nearest record:

| Kind | Display logic |
|---|---|
| UST / Superfund / FUDS / Wells | Nearest name + distance from `nearest[kind]`, or `"none within 25 km (16 mi)"` when null |
| Radon | Always show `"not in a high radon area"` (radon is polygon-only; if the query returned no radon hit the address is outside all high zones) |
| Flood | `"outside FEMA's flood area"` / `"inside FEMA's flood area"` / `"FEMA's map did not answer"` derived from `flood.status` |

The `flood` and `radon` entries are added by `app.js` using data already in the response; no API change is needed.

---

## Check button stays enabled *(US-13, AC 43)*

`setBusy(on)` in `app.js` no longer disables `go` or the sample buttons. The `lookup()` function already calls `inflight.abort()` at the top, so a new submit naturally cancels the previous request.

---

## Shared link label validation *(US-14, AC 44)*

`fromUrl()` in `app.js` validates the `label` query parameter before using it:

```js
function safeLabel(label, lat, lon, sampleLabels) {
  if (sampleLabels.has(label)) return label;
  const la = parseFloat(lat).toFixed(4);
  const lo = parseFloat(lon).toFixed(4);
  return `Pinned spot, ${la}, ${lo}`;
}
```

`sampleLabels` is the `Set` of labels loaded from `/static/samples.json`. The check runs before `lookup()` is called; the `label` sent to the API is also the validated value.

---

## FEMA flood query deduplication *(US-15, AC 45–48)*

A new module `server/flood_cache.py` holds a thread-safe in-process cache:

```python
_cache: dict[tuple, CacheEntry]  # key = (round(lat,5), round(lon,5))

class CacheEntry:
    result: FloodResult | None
    event: threading.Event       # set when result is ready
    started_at: float            # time.monotonic()
    TTL_S = 120
```

**`/api/haunts?flood=later`**: after returning the DB result, spawns one background thread that calls `query_flood` with a 40 s limit (`FLOOD_QUERY_TIMEOUT_S`) and stores the result in `_cache`. If an entry for those coordinates already exists and is not expired, it skips the spawn.

**`/api/flood`**: looks up the cache entry and waits on its `event` up to `FLOOD_LATER_TIMEOUT_S` (12 s). If the query is still running it answers `{"status": "pending"}`; the page asks up to 4 times and then shows the timeout state. If no cache entry exists, it starts a fresh query (stored in the cache first) and waits. No second query is started while one is running, because a cold FEMA answer can take 35 s and a second query only queues behind the first. *(AC 48, flood design changed by Claude after measuring cold FEMA answers.)*

---

## `build_numbers.py` headline sentence *(US-16, AC 49)*

The `headline.sentence` string is assembled entirely from computed values:

```python
sentence = (
    f"of {n:,} random US street addresses are within our distance of a leaking fuel tank, "
    f"Superfund site, old military site or orphaned well record. "
    f"{share(open_tank_count):.0f}% are near a leaking tank case that is still open. "
    f"A Superfund-only check finds {share(hits['superfund']):.0f}%. "
    f"The big listing sites show no section for any of these."
)
```

No number is typed. The `headline.value` field (`"XX%"`) remains as before.

---

## Live-site spot-check script *(US-17, AC 50–52)*

`scripts/check_live.py`:

- Reads `data/sample_homes.csv` (columns `lat`, `lon`, `state`).
- Calls `GET /api/haunts?lat=..&lon=..&flood=later` for each row; at most 4 concurrent requests using `threading` and a `Semaphore` (stdlib only).
- Counts hits per layer and open-tank hits exactly as `build_numbers.py` does.
- Prints: headline share, open-case share, per-kind shares.
- Accepts base URL as an optional positional argument; default `https://hk-kiroween.fly.dev`.

`Makefile` adds:

```makefile
check-live:
	$(PYTHON) scripts/check_live.py
```

`README.md` Reproduce section adds one line: `make check-live  # check the live site's numbers against the same sample`.

---

## Detail panel link labels *(US-8, AC 36)*

Each source link in the detail panel is labelled by what it opens:

| Layer | Link target | Label |
|---|---|---|
| Superfund (cumulis.epa.gov) | EPA site page | "EPA site page" |
| Leaking tank / well (ArcGIS) | ArcGIS feature row | "EPA's raw data row" / "USGS raw data row" (US-32) |
| FUDS | USACE FUDS record | "USACE FUDS data" |
| Radon | https://pubs.usgs.gov/publication/ofr93292 | "USGS radon report" |
| Flood | FEMA MSC | "FEMA flood map" |

---

## Leaking tank status display *(US-3, AC 17)*

In the resident row and detail panel, UST status is rendered in plain words:

| Raw `status` value | Displayed as |
|---|---|
| `"Open"` | "open case" |
| `"Unkown"` (EPA misspelling) | "Unknown" |
| anything else | value as-is |

The `open` boolean in the API record drives the resident-row badge; the `status` string drives the detail panel text.

---

## Dataset date display *(US-3, AC 13, 16)*

Every detail panel shows the dataset date as "Data fetched YYYY-MM-DD". When `dataset_date` is null or empty, the panel shows "date unknown".

---

## Empty-state nearest display *(US-2, AC 11)*

When no hazard layer triggers, the empty-state list shows each kind with both the name of the nearest record and its distance (e.g. "Leaking fuel tank — Acme Gas Station, 2.3 mi away"). The `nearest` object in the API response already includes `name` and `distance_m` for each layer.

---

## FEMA timeout values

Two timeout constants govern FEMA queries:

- `FEMA_TIMEOUT_S` in `server/fema.py`: the timeout used when `query_flood` is called directly (e.g. in the synchronous path). Currently **4.5 s**.
- `FLOOD_LATER_TIMEOUT_S` in `server/server.py`: the timeout used by the `/api/flood` endpoint, which the browser calls after DB results are shown. Currently **12 s**.

These values are referenced consistently in requirements (US-4, AC 18), this design document, `.kiro/steering/tech.md`, `.kiro/steering/honesty.md`, and `README.md`. *(US-4, AC 18)*

---

## Error handling

- **Census Geocoder timeout** (8 s) or no match: fall back to OpenStreetMap Nominatim once (US only, house-level only — result must have `house_number`, at most 1 request/s). The fallback is never silent: when OSM places the address `query.geocoder` is `"osm"` and the page shows "Address located with OpenStreetMap (© OpenStreetMap contributors)". If both geocoders find no match, return `404 address_not_found`. If both are unreachable, return `502 geocoder_unavailable`. *(US-1, AC 2, 4, 5)*
- **FEMA timeout** (`FEMA_TIMEOUT_S`): `/api/haunts?flood=later` returns `flood.status = "pending"`. The browser then calls `/api/flood` which uses `FLOOD_LATER_TIMEOUT_S`. If that also times out, the UI shows "Flood zone status unavailable — FEMA did not respond in time". *(US-4, AC 18–20)*
- **DB read error**: return `500 internal_error` and log the exception server-side. Never surface a stack trace to the client.
- **Address validation failure**: return `400 address_incomplete` before any geocoder call. *(US-1, AC 7)*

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
| P6 | A query at a sample-place coordinate matches at least the records that a manual bounding-box query on the DB returns for that point. | Parametrised over the five sample places. |
| P7 | No haunt caption contains the words "contaminated", "toxic", "dangerous", or "unsafe" unless the source record field itself contains them. | Generate arbitrary DB rows; assert caption text. |
