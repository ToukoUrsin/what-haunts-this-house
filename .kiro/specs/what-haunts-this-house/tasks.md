# Tasks — What Haunts This House

Numbered checklist of implementation tasks. Each task is small enough to complete in one sitting. Requirement numbers reference `requirements.md`.

---

## Phase 1 — Data pipeline

- [x] **T1** Create `data/raw/` and `data/processed/` directories; add `.gitkeep` and a `README` listing each expected source file, its URL, and its licence. *(no req — scaffolding)* *Done differently (Claude): `scripts/fetch_all.sh` creates `data/raw/`; source URLs and licences are in `data/sources.json`, the README and the methods page.*
- [x] **T2** Write `scripts/ingest/ust.py`: download EPA UST Finder CSV, normalise to `(id, lat, lon, name, reported, status, substance, source_url, dataset_date)`, write to `data/processed/ust.csv`. *(US-5, AC 21)* *Done differently (Claude): `scripts/fetch_all.sh` and `scripts/fetch_arcgis.py` fetch every layer into `data/raw/`, and `scripts/build_db.py` normalises them straight into `haunts.db`; no per-layer CSVs.*
- [x] **T3** Write `scripts/ingest/npl.py`: download EPA NPL GeoJSON (points + boundary polygons), normalise to `npl.csv` and `npl_polygons.csv`. *(US-5, AC 22)* *Done differently (Claude).*
- [x] **T4** Write `scripts/ingest/fuds.py`: download USACE FUDS GDB/GeoJSON (property points + MRS polygons), normalise to `fuds.csv` and `fuds_mrs_polygons.csv`. *(US-5, AC 23)* *Done differently (Claude).*
- [x] **T5** Write `scripts/ingest/wells.py`: download USGS Orphaned Well DB 2026 CSV (130,121 rows), normalise to `wells.csv`. *(US-5, AC 24)* *Done differently (Claude).*
- **T6** *(removed)* ~~`scripts/ingest/brownfields.py`~~: removed — no national brownfield point dataset available. *(AC 25 removed from requirements)*
- [x] **T7** Write `scripts/ingest/radon.py`: read `data/raw/radon.jsonl`, extract polygons where `GRP == 1`, write to `radon_polygons.csv`. *(US-5, AC 26)* *Done differently (Claude).*
- **T8** *(removed)* ~~Cemeteries layer~~ dropped for launch. *(US-2, AC 10; US-5, AC 27)*
- [x] **T9** Write `scripts/build_db.py`: create `data/haunts.db`, define all tables and R\*Tree virtual tables, load all processed data. Script must be idempotent. *(US-5, AC 21–24, 26–27)*
- [x] **T10** Write `scripts/build_numbers.py`: query `haunts.db` for all counts and the proof-number statistic; write `data/numbers.json` with `generated_at` timestamp. *(US-6, AC 28–29)*

---

## Phase 2 — Server core

- [x] **T11** Write `server/geocode.py`: call US Census Geocoder with an 8 s timeout; fall back to OpenStreetMap Nominatim once (US only, house-level only); return `GeocoderResult` or raise typed exceptions. *(US-1, AC 2, 4, 5)*
- [x] **T12** Write `server/fema.py`: call FEMA NFHL flood zones with `FEMA_TIMEOUT_S` timeout; return `FloodResult`. *(US-4, AC 18–20)*
- [x] **T13** Implement `haversine_m` in `server/lookup.py` with Earth radius 6,371,000 m. *(design P3)*
- [x] **T14** Implement `bbox_for_radius(lat, lon, radius_m)` in `server/lookup.py`. *(design §Bounding-box derivation)*
- [x] **T15** Implement `query_ust(conn, lat, lon)` returning all UST records within 457 m sorted by distance. Each `Record` includes an `open` boolean. *(US-5, AC 21; US-8, AC 35)*
- [x] **T16** Implement `query_npl(conn, lat, lon)`: polygon containment then point buffer within 1,609 m. *(US-5, AC 22)*
- [x] **T17** Implement `query_fuds(conn, lat, lon)`: MRS polygon then property point buffer within 1,609 m. *(US-5, AC 23)*
- [x] **T18** Implement `query_wells(conn, lat, lon)`: nearest well within 1,000 m. *(US-5, AC 24)*
- **T19** *(removed)* ~~`query_brownfields`~~: removed with brownfields layer.
- [x] **T20** Implement `query_radon(conn, lat, lon)`: polygon containment for zones with `GRP == 1`. *(US-5, AC 26)*
- **T21** *(removed)* ~~`query_cemeteries`~~: the code path exists but the cemetery layer was dropped for launch (no complete national source), so it ships empty and is hidden.
- [x] **T22** Implement `find_haunts(lat, lon, conn)` in `server/lookup.py`: call T15–T18, T20; assemble and return `HauntResult`. The `nearest` dict includes only `ust`, `superfund`, `fuds`, `wells` — no `cemetery` key. *(US-2, AC 8–11; US-8, AC 34)*
- [x] **T23** Write `server/server.py`: Python 3.12 `http.server.BaseHTTPRequestHandler` routing. *(US-1, AC 3; US-7, AC 31)*

---

## Phase 3 — API layer

- [x] **T24** Implement `/api/haunts` handler: parse `address` or `lat`+`lon` params, validate inputs, call `geocode.py` if needed, call `find_haunts`, serialise `HauntResult` to JSON. Include `geocoder` field in `query` object. *(US-1, AC 2–5; US-5)*
- [x] **T25** Implement all API error responses (`400`, `404`, `502`, `500`) with machine-readable JSON slugs. *(US-1, AC 4, 5)*
- [x] **T26** Add CORS header `Access-Control-Allow-Origin: *` on `/api/haunts` responses. *(no req — dev ergonomics)*

---

## Phase 4 — Front end

- [x] **T27** Write `static/index.html`: static shell with address input, five sample-place buttons, house SVG placeholder, ghost container. Must render meaningfully before JS runs. 6 ghost slots. *(US-7, AC 31)*
- [x] **T28** Write `static/style.css`: ink-on-paper light theme, hand-drawn house aesthetic, 390 px minimum width, no horizontal scroll. *(US-7, AC 32–33)*
- [x] **T29** Write `static/app.js`: on form submit, call `/api/haunts?address=...`, render ghost elements per response. When `query.geocoder === "osm"`, display OSM attribution. *(US-1, AC 2; US-2, AC 8–9)*
- [x] **T30** Implement ghost tap → detail panel in `app.js`: render record fields, proximity disclaimer, next-step text, source link labelled by what it opens, dataset date as "Data fetched YYYY-MM-DD" or "date unknown". *(US-3, AC 13–17; US-8, AC 36)*
- [x] **T31** Implement empty-state rendering in `app.js`: show calm message and nearest record per type with both name and distance. *(US-2, AC 11)*
- [x] **T32** Implement flood status display in `app.js` for all four states. *(US-4, AC 19–20)*

---

## Phase 5 — Tests

- [x] **T33** Write Hypothesis tests P1–P7 in `tests/test_lookup.py` using an in-memory SQLite DB. *(US-5; design P1–P7)*
- [x] **T34** Write `tests/test_api.py`: HTTP contract tests for success, `400`, `404`, `502`, `500` paths. *(US-1, AC 2–5; US-4)*
- [x] **T35** Add a `Makefile` target `make test` that runs both test files and exits non-zero on failure. *(no req — CI ergonomics)*
- [x] **T38** Write `mcp/haunts_mcp.py`: stdio MCP server exposing `haunts_lookup` and `dataset_sources` tools. *(no req — MCP integration)*

---

## Phase 6 — Numbers and Methods page

- [x] **T36** Write `static/methods.html`: plain-language explanation of each layer, distances, data sources, proof-number methodology. Every statistic rendered via JS reading `data/numbers.json`. *(US-6, AC 28–29)*
- [x] **T37** Verify that no HTML, JS, or Markdown file contains a hard-coded statistic. *(US-6, AC 28–29)*

---

## Phase 7 — Reviewer gap fixes

- [x] **T39** Address validation (server): add pre-geocoder checks in `server/server.py` — reject addresses longer than 200 characters, missing a house number, or missing both a city and a 5-digit ZIP with `400 {"error": "address_incomplete"}`. Ensure no address input can produce a 500. *(US-1, AC 7)* *Kiro added the checks; Claude made the server strip markup before geocoding and turn any other geocoder failure into 502, after Census answered `<script>` with an HTML page.*
- [x] **T40** OSM house-number guard (server/geocode.py): accept a Nominatim result only when `address.house_number` is present; treat street-only results as not found. *(US-1, AC 2)*
- [x] **T41** Detail panel dataset date: show "Data fetched YYYY-MM-DD"; show "date unknown" when missing. *(US-3, AC 13, 16)*
- [x] **T42** Empty-state nearest: show name and distance for each kind, not distance alone. *(US-2, AC 11)*
- [x] **T43** Leaking tank `open` field and status display: `lookup.py` adds `open: bool` to UST records; detail panel shows "open case" / "closed: No Further Action"; EPA misspelling "Unkown" is displayed as "Unknown"; resident row reflects open/closed. *(US-3, AC 17; US-8, AC 35)*
- [x] **T44** `build_numbers.py`: add `share_open_tank_case_pct` and `share_open_tank_case_ci95_pct`; `static/methods.js` displays `share_open_tank_case_pct` in the number section. *(US-6, AC 30)*
- [x] **T45** Detail panel link labels: label each source link by what it opens per the design table. *(US-8, AC 36)* *Radon link set to the USGS report in `lookup.py` by Claude.*
- [x] **T46** Remove `cemetery` from `nearest` in `find_haunts` and from API tests. *(US-8, AC 34)*
- [x] **T47** Fix `honesty-gate.json`: remove the `|| true` so the gate exits non-zero when `scripts/check_honesty.py` finds a problem. *(no req — CI correctness)*
- [x] **T48** Align FEMA timeout documentation: update `requirements.md`, `design.md`, `.kiro/steering/tech.md`, `.kiro/steering/honesty.md`, and `README.md` to state the actual timeout values (`FEMA_TIMEOUT_S` and `FLOOD_LATER_TIMEOUT_S`) and describe the two-call flood architecture. *(US-4, AC 18)*
- [x] **T49** Sample places count: confirm `static/samples.json` has exactly five public-building entries. *(US-1, AC 6)*

---

## Phase 8 — Reviewer gap fixes (round 2)

- [x] **T50** Fix hook exit codes: update `honesty-gate.json` and `tests-on-save.json` so a failing check or failing tests cause a non-zero hook exit (use `bash -c 'set -o pipefail; ...'` or drop the `tail` pipe). *(US-9, AC 37–38)*
- [x] **T51** Junk record name normalisation: add `JUNK_NAMES` set and `cleanName()` to `static/app.js`; apply in the resident row, detail panel record list, and empty-state nearest list. *(US-10, AC 39)*
- [x] **T52** FUDS plain-language status and quiet ghost: add `fudsStatus()` to `app.js` and extend `isQuiet()` for FUDS records all having `"Properties without projects"`. *(US-11, AC 40–41)*
- [x] **T53** Full empty-state detail: for all six kinds show a specific answer (nearest name+distance or "none within 25 km", "not in a high radon area", FEMA answer). *(US-12, AC 42)*
- [x] **T54** Keep Check button enabled: remove `go.disabled = on` and sample-button disabling from `setBusy()` in `app.js`. *(US-13, AC 43)*
- [x] **T55** Shared link label validation: add `safeLabel()` in `app.js`, load sample labels from `samples.json`, validate before lookup and display. *(US-14, AC 44)*
- [x] **T56** FEMA flood query deduplication: add `server/flood_cache.py` with TTL cache; wire `/api/haunts?flood=later` to seed the cache; wire `/api/flood` to wait on cache with one retry. *(US-15, AC 45–48)*
  - Claude, after measuring: a cold Esri flood query took 35 s and a second query only queued behind it, so `/api/flood` now answers "pending" after 12 s while the one background query (40 s limit) keeps running, and the page asks up to 4 times instead of retrying the query.
- [x] **T57** `build_numbers.py` headline sentence: replace the hand-composed sentence with a fully computed f-string including open-tank and Superfund-only percentages. *(US-16, AC 49)*
- [x] **T58** `scripts/check_live.py`: implement live-site spot-check; add `make check-live` to `Makefile`; add one line to README Reproduce section. *(US-17, AC 50–52)*
- [x] **T59** Add tests for T50–T58: hook-command exit-code tests, `cleanName` unit tests, `fudsStatus`/`isQuiet` unit tests (via test_api.py or a new file), flood-cache deduplication tests, `check_live.py` unit test against a mock server, headline-sentence format test.

---

## Phase 9 — Judge-round-3 gap fixes

- [x] **T60** Fix hook path matchers: update `tests-on-save.json` matcher to `(^|/)(server|scripts)/[^/]+\.py$` and `numbers-on-build.json` matcher to `(^|/)scripts/build_(db|numbers)\.py$`. *(US-18, AC 53–54)*
- [x] **T61** Sort UST records open-first in `server/lookup.py` `query_ust`; update `residentItem` in `app.js` to show nearest open case name + open-case count when open cases exist. *(US-19, AC 55–56)*
- [x] **T62** Add two additional FUDS status translations to `fudsStatus()` in `app.js` and extend `isQuiet()` for the "all projects at site closeout" status. *(US-20, AC 57–58)*
- [x] **T63** Add checked-and-clear lines to the results roster in `app.js`: for every kind that has no records within trigger distance, render one "checked, none within X" line in the roster alongside the found records. *(US-21, AC 59–60)*
- [x] **T64** Collapse duplicate UST facility rows in `residentItem` / `group()` in `app.js`: group by name+distance (within 10 m), show "N cases" count, keep all source links in the detail sheet. *(US-22, AC 61)*
- [x] **T65** Add 24 h in-memory geocoder cache to `server/geocode.py`, keyed by normalised address. When an OSM result is used, return the user's typed address (normalised) as `matched_address` rather than OSM's label. *(US-23, AC 62–63)*
- [x] **T66** Tighten `validate_address` in `server/server.py`: reject strings that contain no letter characters (pure ZIP or digits) with `400 address_incomplete` before calling any geocoder. *(US-24, AC 64)*
- [x] **T67** Clear highlighted sample chip in `app.js` when the form is submitted with a typed address. *(US-25, AC 65)*
- [x] **T68** Remove brownfield/cemetery references from `mcp/haunts_mcp.py` description and output note; update `.kiro/steering/tech.md` to describe the actual flood flow (40 s background query, `/api/flood` answers "pending" up to 4 times, no retry). *(US-26, AC 66; US-27, AC 67–68)*
- [x] **T69** Sync flood-flow description in `README.md` and `DESIGN.md` to match the actual behaviour (40 s background query, 12 s `/api/flood` wait, up to 4 browser asks, no retry). *(US-27, AC 68)*
- [x] **T70** Add tests for T60–T69: hook matcher regex unit tests, UST open-sort test, FUDS status translation tests, checked-and-clear roster content test, duplicate-row collapse test, geocoder cache unit test, ZIP-only validation test, sample-chip clear content test, MCP description content test, flood-flow doc consistency test.
- [x] **T71** Superfund boundaries from EPA's own FAC_Superfund_Site_Boundaries_EPA_Public layer (2,118 features, 1,909 sites) instead of the public view (1,255 features), which had no boundary for Bunker Hill (Kellogg, Idaho); one row per site when several boundary features contain the address, with the listing date and status of the site's NPL point. *(Found by a judge in round 3.)*

> Claude's note: Kiro wrote the requirements, tasks and most code for T60 to T70 in run 12, then the CLI stopped with "You've reached your monthly usage limit" (free tier) while writing the tests. Claude finished it: checked-and-clear lines with the real flood zone, duplicate tank rows merged in the detail sheet too, the typed address tidied for the heading ("NJ", not "Nj"), the measured AC 3 (Kiro's draft said 100 ms with no measurement), the flood text in design.md, and T71.
- [x] **T72** Night falls (US-28, AC 69 to 72): sky, stars, moon, wear and yard-sign rider driven by classes n0 to n4 that `drawWindows` sets from the number of lit windows; Web Audio wind and bells behind a sound toggle; reduced motion shows the final state. *(Claude, after Kiro's monthly limit ran out.)*
- [x] **T73** Trust fixes from judge round 4 (US-29, AC 73 to 76): `same_street` check on Census and OpenStreetMap matches in `server/geocode.py`; `state_guessed` in the API query and a note on the page; `place_doubts` in `scripts/build_db.py` (3 km, 5 neighbours, typo-tolerant town match) with a `place_doubt` column, sorting and wording; feet under half a mile; substance clean-up; `share_open_tank_case_point_not_in_doubt_pct` and `share_fuds_open_project_pct` in numbers.json; steering files brought up to date with the shipped product. *(Claude, after Kiro's monthly limit ran out.)*
- [x] **T74** Clearer answers from judge round 5 (US-30, AC 77 to 80): street-type check in `same_street`; `outside_us` in `server/server.py`; the city rule accepts a word after the street type; scroll the result into view when the house is cut off; faint-ghost legend only with a faint ghost; "Quiet here."; Superfund next step names the question; replaced history entry for a cancelled search. *(Claude, after Kiro's monthly limit ran out.)*
- [x] **T75** Round-6 fixes (US-31, AC 81 to 84): pending-flood wording on an empty result, two-decimal miles under 2 miles, the same flood wording in the empty state, substance codes left out, sample highlight and yard sign cleared on the empty house, ink focus outline, red moon at four kinds. *(Claude, after Kiro's monthly limit ran out.)*
- [x] **T76** Night for what is live, the page at night, a guide ghost (US-32, AC 85 to 89): `drawWindows` counts live kinds for `setScene`, `body.night`/`body.dusk` with the house's own colours scoped, `guideFor`/`showGuide` with a beckoning window, facility rows merged by name with map-point counts, `shared_point` in `query_ust`, playful error copy, raw-row link labels. *(Claude, after Kiro's monthly limit ran out.)*
- [x] **T77** Round-7 fixes (US-33, AC 90 to 94): `fuds_point_names` and `SHARED_FUDS_MIN` in `query_fuds` leave out properties on a shared default point, numbers.json re-measured (old military land 7.0% to 6.9%, two or more kinds 6.8% to 6.7%, the 38% unchanged); "Show N more" in the sheet; history entry only after a found house; placeholder and error examples that geocode; guide, tank and flood wording; no moon at dusk; text colour flips mid-fade. *(Claude, after Kiro's monthly limit ran out.)*
