# What Haunts This House

Type a US address and see the public hazard records near it that a home listing leaves out: leaking fuel tanks, Superfund sites, old military land, orphaned oil and gas wells, high-radon geology and FEMA flood zones. Each kind of record is a ghost in a window of a drawn house, and every ghost links to its official record.

**Live:** https://hk-kiroween.fly.dev  ·  **How we check:** https://hk-kiroween.fly.dev/methods

## The number

**38%** of 2,000 randomly drawn US street addresses are within our distance of at least one leaking fuel tank, Superfund site, old military site or orphaned well record (95 percent Wilson interval 36.0 to 40.2). A Superfund-only check with the same 1-mile rule finds 2.2%. A listing page on Zillow, Redfin or Realtor.com shows 0 of these records.

| Kind | Share of sample addresses | Rule |
|---|---|---|
| Leaking fuel tank (EPA LUST) | 33.8% | within 1,500 ft (457 m), the radius EPA's own tank map uses |
| Old military land (USACE FUDS) | 7.0% | inside a munitions response area or within 1 mile |
| Superfund site (EPA NPL) | 2.2% | inside a site boundary or within 1 mile |
| Orphaned oil or gas well (USGS) | 2.2% | within 1 km |
| High radon geology (USGS) | 31.9% | inside an area USGS rates high (not in the headline) |

6.8% of sample addresses have two or more of the four kinds. All of these values are in [data/numbers.json](data/numbers.json), with the commit they were measured on (`git_commit`). `make numbers` takes about 20 seconds once the data is built.

The sample: 2,000 addresses drawn with reservoir sampling (seed 20261201) from the US DOT National Address Database, release 24 (99,226,272 rows), leaving out addresses whose type names a non-home use (commercial, industrial, school, government, vacant land and the like). Most NAD addresses have no type, so some businesses remain. Not every state contributes to the NAD; the sample covers 46 states and territories. Only coordinates are kept and the sample file is not published.

The baseline: Redfin and Realtor.com listing pages show First Street climate risk (flood, fire, heat, wind, air quality); Zillow removed those scores in December 2025. None of them describes a listing section for these four kinds of record. Sources are on the methods page.

### Reproduce

```sh
make fetch     # ~10 GB into data/raw/: EPA, USACE, USGS ArcGIS layers + the NAD zip (needs curl)
make data      # data/haunts.db (SQLite R*Tree), data/sources.json
make sample    # data/sample_homes.csv (needs 7z: the NAD zip is Deflate64)
make numbers   # data/numbers.json
make test      # 54 tests, incl. Hypothesis property tests of the distance rules (pip install -r requirements-dev.txt)
make serve     # http://localhost:8080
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
| Leaking underground storage tanks | 486,825 | EPA UST Finder. Records with no coordinates or only a town, ZIP or street-level location are left out (44,485). |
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
- The radon map is 1993 geology at state-map scale: it says where to test first, not what a home measures.
- Brownfields, dry cleaners and state-only lists are not included. A cemetery layer was planned and dropped because no complete US source could be fetched in time.
- If the flood map does not answer within 12 seconds, the flood window shows a question mark and links to FEMA's Map Service Center.

## Built with Kiro

Built by Touko Ursin with AI agents (Claude) and Kiro, during Kiroween 2026.

- **Kiro** (Kiro CLI, free tier) wrote the spec in [.kiro/specs](.kiro/specs/what-haunts-this-house) from a one-page brief, the steering files ([.kiro/steering](.kiro/steering)), the four hooks ([.kiro/hooks](.kiro/hooks): honesty gate on stop, property tests on save, numbers rebuild, and spec sync, which fired and updated design.md and tasks.md when the requirements changed; a later Kiro run brought the spec in line with the OpenStreetMap fallback), two custom agents ([.kiro/agents](.kiro/agents): `plain-words` reviewed all user-facing copy, `data-scout` checks datasets), the first versions of the lookup, server, database builder, numbers script and tests, and the MCP server with its tests.
- **Claude** (Claude Code) wrote the brief, the data fetch and address sampling scripts, the front end and its design, the data fixes (radon group, tank location precision, flood source), the deployment and this README.

MIT licensed.
