# What Haunts This House

Type a US address and see the public hazard records near it that a home listing leaves out: leaking fuel tanks, Superfund sites, old military land, orphaned oil and gas wells, high-radon geology and FEMA flood zones. Each kind of record is a ghost in a window of a drawn house, and every ghost links to where its record comes from: the EPA site page, the agency's data row or the USGS report.

**Live:** https://hk-kiroween.fly.dev  ·  **How we check:** https://hk-kiroween.fly.dev/methods

## The number

**38%** of 2,000 randomly drawn US street addresses are within our distance of at least one leaking fuel tank, Superfund site, old military site or orphaned well record (95 percent Wilson interval 35.9 to 40.2). A Superfund-only check with the same 1-mile rule finds 2.2%. A listing page on Zillow, Redfin or Realtor.com shows 0 of these records.

| Kind | Share of sample addresses | Rule |
|---|---|---|
| Leaking fuel tank (EPA LUST) | 33.8% | within 1,500 ft (457 m), the radius EPA's own tank map uses |
| Old military land (USACE FUDS) | 7.0% | inside a munitions response area or within 1 mile |
| Superfund site (EPA NPL) | 2.2% | inside a site boundary or within 1 mile |
| Orphaned oil or gas well (USGS) | 2.2% | within 1 km |
| High radon geology (USGS) | 31.9% | inside an area USGS rates high (not in the headline) |

6.8% of sample addresses have two or more of the four kinds, and 8.6% (7.4 to 9.9) are within 1,500 ft of a leaking tank case that is still open. All of these values are in [data/numbers.json](data/numbers.json), with the commit they were measured on (`git_commit`). `make numbers` takes about 20 seconds once the data is built.

The sample: 2,000 addresses drawn with reservoir sampling (seed 20261201) from the US DOT National Address Database, release 24 (99,226,272 rows), leaving out addresses whose type names a non-home use (commercial, industrial, school, government, vacant land and the like). Most NAD addresses have no type, so some businesses remain. Not every state contributes to the NAD; the sample covers 46 states and territories. Only coordinates and the state are kept; that file is published as [data/sample_homes.csv](data/sample_homes.csv), so `make check-live` can rerun the count against the live site without the 10 GB fetch.

The baseline: Redfin and Realtor.com listing pages show First Street climate risk (flood, fire, heat, wind, air quality); Zillow removed those scores in December 2025. None of them describes a listing section for these four kinds of record. Sources are on the methods page.

### Reproduce

```sh
make fetch     # ~10 GB into data/raw/: EPA, USACE, USGS ArcGIS layers + the NAD zip (needs curl)
make data      # data/haunts.db (SQLite R*Tree), data/sources.json
make sample    # data/sample_homes.csv (needs 7z: the NAD zip is Deflate64)
make numbers   # data/numbers.json
make test      # 96 tests, incl. Hypothesis property tests of the distance rules (pip install -r requirements-dev.txt)
make serve     # http://localhost:8080
make check-live  # check the live site's numbers against the same sample (no 10 GB fetch needed)
```

The government layers change over time, so a fresh fetch can move the number slightly.

## How it works

- `server/server.py`: Python standard library HTTP server, no framework. `/api/haunts` geocodes the address with the US Census geocoder (OpenStreetMap Nominatim as a labelled fallback for the real addresses Census's street ranges miss), then `server/lookup.py` queries a read-only SQLite database with R*Tree indexes (bounding box first, then exact haversine distance or point-in-polygon).
- `/api/flood` asks FEMA's National Flood Hazard Layer for the point, read through Esri Living Atlas' copy because FEMA's own server refuses our host. The page shows the other records at once and fills in the flood window when the map answers.
- `static/`: one HTML page, one CSS file, vanilla JS. Every statistic on the site is read from `/api/numbers`; `scripts/check_honesty.py` fails the build if a page hard-codes a percentage or uses alarm words.
- `/built` (`scripts/build_built_page.py`): a "How it was built" page generated from `.kiro/` and this README.
- `mcp/haunts_mcp.py`: a stdio MCP server (tools `haunts_lookup`, `dataset_sources`) so Kiro agents can query the same database; registered in `.kiro/settings/mcp.json`.
- Runs on one Fly.io shared-cpu machine that stops when idle.

## Data (all real, all public)

| Layer | Records | Source |
|---|---|---|
| Leaking underground storage tanks | 481,923 | EPA UST Finder. Left out: 43,598 located only to a town, ZIP code or street, 887 with no coordinates, and 4,902 that sit on one shared point with records from other towns (a default location, not a real one). 65,987 of the kept records are open cases. |
| Superfund NPL sites | 1,840 points, 1,235 boundaries | EPA |
| Formerly Used Defense Sites | 8,837 properties, 1,646 munitions response areas | US Army Corps of Engineers |
| Orphaned oil and gas wells | 130,121 | USGS Documented Unplugged Orphaned Oil and Gas Well dataset (from state regulators) |
| High radon geology | 299 areas | USGS Geologic Radon Potential (Open-File Report 93-292), its high group |
| Flood zones | live | FEMA National Flood Hazard Layer |
| Address sample | 2,000 | US DOT National Address Database r24 |

Nothing is synthetic. Fetch dates and per-layer counts are in [data/sources.json](data/sources.json) and on the methods page.

## Limits

- Distance is not exposure. A record nearby does not mean a home is affected; no record does not mean it is clear.
- Agency coordinates can be off by a block or more.
- A few large Superfund sites, such as Tar Creek in Oklahoma, have no published boundary, so only their point and the 1-mile rule are used.
- The radon map is 1993 geology at state-map scale: it says where to test first, not what a home measures.
- Brownfields, dry cleaners and state-only lists are not included. A cemetery layer was planned and dropped because no complete US source could be fetched in time.
- If the flood map does not answer within 4.5 seconds (the initial call), the page asks separately via `/api/flood` with a 12-second timeout. If that also times out, the flood window shows a question mark and links to FEMA's Map Service Center.

## Built with Kiro

Built by Touko Ursin with AI agents (Claude) and Kiro, during Kiroween 2026.

- **Kiro** (Kiro CLI, free tier) wrote the spec in [.kiro/specs](.kiro/specs/what-haunts-this-house) from a one-page brief, the steering files ([.kiro/steering](.kiro/steering)), the four hooks ([.kiro/hooks](.kiro/hooks): honesty gate on stop, property tests on save, numbers rebuild, and spec sync, which fired and updated design.md and tasks.md when the requirements changed; Kiro's own logs show 9 spec-sync runs and 10 honesty-gate runs, exported to [.kiro/hook-runs.jsonl](.kiro/hook-runs.jsonl), and [replays of three recorded runs](https://hk-kiroween.fly.dev/static/kiro/replay.html?run=9) show them in place; the save and numbers hooks have no recorded runs from the CLI), two custom agents ([.kiro/agents](.kiro/agents): `plain-words` reviewed all user-facing copy, `data-scout` checks datasets), the first versions of the lookup, server, database builder, numbers script and tests, and the MCP server with its tests. After two rounds of review by AI judge agents, Kiro also updated the spec and added the address check, the OpenStreetMap house-number guard, open and closed tank cases, the link labels and the fixes to its own honesty hook. In a third run it made its hooks fail for real, put plain words on old military records and nameless sites, filled the empty state for all six kinds, let a new search cancel the running one, stopped shared links from showing made-up place names, cached the flood lookup with one retry, rewrote the headline around open tank cases and added `make check-live`.
- **Claude** (Claude Code) wrote the brief, the data fetch and address sampling scripts, the front end and its design, the data fixes (radon group, tank location precision, flood source), the last parts of the review fixes when Kiro's run stopped (markup in addresses, failing tests), the house that wears its records (later night, cracks and fog as more kinds turn up), the deployment and this README.

MIT licensed.
