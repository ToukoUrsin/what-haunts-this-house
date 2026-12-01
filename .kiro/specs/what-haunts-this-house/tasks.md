# Tasks — What Haunts This House

Numbered checklist of implementation tasks. Each task is small enough to complete in one sitting. Requirement numbers reference `requirements.md`.

---

## Phase 1 — Data pipeline

- [x] **T1** Create `data/raw/` and `data/processed/` directories; add `.gitkeep` and a `README` listing each expected source file, its URL, and its licence. *(no req — scaffolding)* *Done differently (Claude): `scripts/fetch_all.sh` creates `data/raw/`; source URLs and licences are in `data/sources.json`, the README and the methods page.*
- [x] **T2** Write `scripts/ingest/ust.py`: download EPA UST Finder CSV, normalise to `(id, lat, lon, name, reported, status, substance, source_url, dataset_date)`, write to `data/processed/ust.csv`. *(US-5, AC 19)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- [x] **T3** Write `scripts/ingest/npl.py`: download EPA NPL GeoJSON (points + boundary polygons), normalise to `npl.csv` and `npl_polygons.csv`. *(US-5, AC 20)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- [x] **T4** Write `scripts/ingest/fuds.py`: download USACE FUDS GDB/GeoJSON (property points + MRS polygons), normalise to `fuds.csv` and `fuds_mrs_polygons.csv`. *(US-5, AC 21)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- [x] **T5** Write `scripts/ingest/wells.py`: download USGS Orphaned Well DB 2026 CSV (130,121 rows), normalise to `wells.csv`. *(US-5, AC 22)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- **T6** *(removed)* ~~`scripts/ingest/brownfields.py`~~: removed — no national brownfield point dataset available. *(AC 23 removed from requirements)*
- [x] **T7** Write `scripts/ingest/radon.py`: read `data/raw/radon.jsonl`, extract polygons where `GRP == 1` (the USGS "high" class, Radon Index 12+, aligned with EPA radon zone 1; GRP 3 is the low class, verified against the RI values in the data), write to `radon_polygons.csv` (rings JSON + bbox). *(US-5, AC 24)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- **T8** *(removed)* ~~Cemeteries layer~~ dropped for launch: GNIS no longer has a cemetery class and no complete US OpenStreetMap extract could be fetched (Overpass timed out per state). Code path stays; the layer ships empty and is hidden. *(US-2, AC 9; US-5, AC 25)*
- [x] **T9** Write `scripts/build_db.py`: create `data/haunts.db`, define all tables and R\*Tree virtual tables as per design `## Data model`, load all processed CSVs (UST, NPL, FUDS, wells, radon, cemeteries). Script must be idempotent (DROP + recreate or upsert). *(US-5, AC 19–22, 24–25)*
- [x] **T10** Write `scripts/build_numbers.py`: query `haunts.db` for all counts (UST, NPL, FUDS, wells, radon) and the proof-number statistic; write `data/numbers.json` with `generated_at` timestamp. *(US-6, AC 26–27)*

---

## Phase 2 — Server core

- [x] **T11** Write `server/geocode.py`: call US Census Geocoder with an 8 s timeout; when Census finds no match or is unreachable, fall back to OpenStreetMap Nominatim once (US only, house- or street-level, ≤ 1 request/s); return `GeocoderResult(lat, lon, matched_address, source)` where `source` is `"census"` or `"osm"`, or raise typed exceptions (`AddressNotFound`, `GeocoderUnavailable`). *(US-1, AC 2, 4, 5)*
- [x] **T12** Write `server/fema.py`: call FEMA NFHL flood zones (via Esri Living Atlas' copy; FEMA's host resets our connections) with a 4.5 s timeout; return `FloodResult(status, zone, source_url)` where `status` ∈ `{inside_sfha, outside_sfha, timeout, error}`. *(US-4, AC 16–18)*
- [x] **T13** Implement `haversine_m` in `server/lookup.py` with Earth radius 6,371,000 m. *(design P3)*
- [x] **T14** Implement `bbox_for_radius(lat, lon, radius_m)` in `server/lookup.py`. *(design §Bounding-box derivation)*
- [x] **T15** Implement `query_ust(conn, lat, lon)` using R\*Tree range + distance filter, returning the nearest UST within 457 m or `None`. *(US-5, AC 19)*
- [x] **T16** Implement `query_npl(conn, lat, lon)`: polygon containment check then point buffer within 1,609 m. *(US-5, AC 20)*
- [x] **T17** Implement `query_fuds(conn, lat, lon)`: MRS polygon check then property point buffer within 1,609 m. *(US-5, AC 21)*
- [x] **T18** Implement `query_wells(conn, lat, lon)`: nearest well within 1,000 m. *(US-5, AC 22)*
- **T19** *(removed)* ~~`query_brownfields`~~: removed with brownfields layer. *(AC 23 removed)*
- [x] **T20** Implement `query_radon(conn, lat, lon)`: polygon containment check for zones with `GRP == 1` (high potential). *(US-5, AC 24)*
- [x] **T21** Implement `query_cemeteries(conn, lat, lon)`: nearest cemetery within 200 m; tag as non-hazard. *(US-5, AC 25 — layer ships empty)*
- [x] **T22** Implement `find_haunts(lat, lon, conn)` in `server/lookup.py`: call T15–T18, T20–T21 for DB layers (brownfields omitted), run FEMA concurrently via `threading.Thread`, assemble and return `HauntResult`. *(US-2, AC 7–10; US-4, AC 16–18)*
- [x] **T23** Write `server/server.py`: Python 3.12 `http.server.BaseHTTPRequestHandler` routing `GET /`, `GET /static/*`, `GET /api/haunts`. Open `haunts.db` read-only on startup. *(US-1, AC 3; US-7, AC 28)*

---

## Phase 3 — API layer

- [x] **T24** Implement `/api/haunts` handler: parse `address` or `lat`+`lon` params, validate inputs, call `geocode.py` if needed, call `find_haunts`, serialise `HauntResult` to JSON per design `## API contract`. Include `geocoder` field (`"census"`, `"osm"`, or `null`) in `query` object. *(US-1, AC 2–5; US-5)*
- [x] **T25** Implement all API error responses (`400`, `404`, `502`, `500`) with machine-readable JSON slugs per design `## Error handling`. *(US-1, AC 4, 5)*
- [x] **T26** Add CORS header `Access-Control-Allow-Origin: *` on `/api/haunts` responses to allow local dev. *(no req — dev ergonomics)*

---

## Phase 4 — Front end

- [x] **T27** Write `static/index.html`: static shell with address input, sample-place buttons, house SVG placeholder, ghost container. Must render meaningfully before JS runs. 6 ghost slots (UST, Superfund, FUDS, well, radon, flood — cemetery and brownfields removed). *(US-7, AC 28)*
- [x] **T28** Write `static/style.css`: ink-on-paper light theme, hand-drawn house aesthetic, 390 px minimum width, no horizontal scroll. *(US-7, AC 29–30)*
- [x] **T29** Write `static/app.js`: on form submit, call `/api/haunts?address=...`, render ghost elements per response. When `query.geocoder === "osm"`, display "Address located with OpenStreetMap (© OpenStreetMap contributors)". No framework; vanilla `fetch`. *(US-1, AC 2; US-2, AC 7–8)*
- [x] **T30** Implement ghost tap → detail panel in `app.js`: render all fields from `record`, proximity disclaimer, next-step text, source link, dataset date. *(US-3, AC 12–15)*
- [x] **T31** Implement empty-state rendering in `app.js`: show calm message and nearest record per type. *(US-2, AC 10)*
- [x] **T32** Implement flood status display in `app.js` for all four states (`inside_sfha`, `outside_sfha`, `timeout`, `error`). No brownfields ghost slot. *(US-4, AC 17–18)*

---

## Phase 5 — Tests

- [x] **T38** Write `mcp/haunts_mcp.py`: stdio MCP server (JSON-RPC 2.0, protocol version 2025-06-18) exposing `haunts_lookup` and `dataset_sources` tools; register as server "haunts" in `.kiro/settings/mcp.json`; add `@haunts` to data-scout agent tools; cover with `tests/test_mcp.py` (initialize, notifications/initialized, tools/list, tools/call, error paths). *(no req — MCP integration)*

- [x] **T33** Write Hypothesis tests P1–P7 from design `## Correctness properties for Hypothesis` in `tests/test_lookup.py` using an in-memory SQLite DB populated with synthetic records. *(US-5; design P1–P7)*
- [x] **T34** Write `tests/test_api.py`: HTTP contract tests for success, `400`, `404`, `502`, `500` paths using `unittest` and `http.client`. Covers both geocoder-not-found (`404 address_not_found`) and both-geocoders-unreachable (`502 geocoder_unavailable`) paths. *(US-1, AC 2–5; US-4)*
- [x] **T35** Add a `Makefile` target `make test` that runs both test files and exits non-zero on failure. *(no req — CI ergonomics)*

---

## Phase 6 — Numbers and Methods page

- [x] **T36** Write `static/methods.html`: plain-language explanation of each layer, distances, data sources, proof-number methodology. Every statistic rendered via JS reading `data/numbers.json`. *(US-6, AC 26–27)*
- [x] **T37** Verify that no HTML, JS, or Markdown file contains a hard-coded statistic (use `grep` in CI to check for numeric literals that should be in `numbers.json`). *(US-6, AC 26–27)*
