# What Haunts This House

Type a US address and see the public hazard records near it that a home listing leaves out: leaking fuel tanks, Superfund sites, old military land, orphaned oil and gas wells, high-radon geology and FEMA flood zones. Each kind of record is a ghost in a window of a drawn house, and every ghost links to where its record comes from: the EPA site page, the agency's data row or the USGS report.

**Live:** https://hk-kiroween.fly.dev  ·  **How we check:** https://hk-kiroween.fly.dev/methods

## The number

Of 2,000 randomly drawn US street addresses, **8.6%** are within 1,500 ft of a leaking fuel tank case that is still open (95 percent Wilson interval 7.4 to 9.9), and **38%** are within our distance of at least one leaking fuel tank, Superfund site, old military site or orphaned well record (36.1 to 40.4). A Superfund-only check with the same 1-mile rule finds 2.4%. The big listing sites show no section for any of these.

| Kind | Share of sample addresses | Rule |
|---|---|---|
| Leaking fuel tank (EPA LUST) | 33.8% | within 1,500 ft (457 m), the radius EPA's own tank map uses |
| Old military land (USACE FUDS) | 6.9% | inside a munitions response area or within 1 mile |
| Superfund site (EPA NPL) | 2.4% | inside a site boundary or within 1 mile |
| Orphaned oil or gas well (USGS) | 2.2% | within 1 km |
| High radon geology (USGS) | 31.9% | inside an area USGS rates high (not in the headline) |

6.7% of sample addresses have two or more of the four kinds. All of these values are in [data/numbers.json](data/numbers.json), with the commit they were measured on (`git_commit`). `make numbers` takes about 20 seconds once the data is built.

The sample: 2,000 addresses drawn with reservoir sampling (seed 20261201) from the US DOT National Address Database, release 24 (99,226,272 rows), leaving out addresses whose type names a non-home use (commercial, industrial, school, government, vacant land and the like). Most NAD addresses have no type, so some businesses remain. Not every state contributes to the NAD; the sample covers 46 states and territories. Only coordinates and the state are kept; that file is published as [data/sample_homes.csv](data/sample_homes.csv), so `make check-live` can rerun the count against the live site without the 10 GB fetch.

The baseline: Redfin and Realtor.com listing pages show First Street climate risk (flood, fire, heat, wind, air quality); Zillow removed those scores in December 2025. None of them describes a listing section for these four kinds of record. Sources are on the methods page.

### Reproduce

```sh
make fetch     # ~10 GB into data/raw/: EPA, USACE, USGS ArcGIS layers + the NAD zip (needs curl)
make data      # data/haunts.db (SQLite R*Tree), data/sources.json
make sample    # data/sample_homes.csv (needs 7z: the NAD zip is Deflate64)
make numbers   # data/numbers.json
make test      # 178 tests, incl. Hypothesis property tests of the distance rules (pip install -r requirements-dev.txt)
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
| Superfund NPL sites | 1,840 points, 2,118 boundary features for 1,909 sites | EPA |
| Formerly Used Defense Sites | 8,837 properties, 1,646 munitions response areas | US Army Corps of Engineers |
| Orphaned oil and gas wells | 130,121 | USGS Documented Unplugged Orphaned Oil and Gas Well dataset (from state regulators) |
| High radon geology | 299 areas | USGS Geologic Radon Potential (Open-File Report 93-292), its high group |
| Flood zones | live | FEMA National Flood Hazard Layer |
| Address sample | 2,000 | US DOT National Address Database r24 |

Nothing is synthetic. Fetch dates and per-layer counts are in [data/sources.json](data/sources.json) and on the methods page.

## Limits

- Distance is not exposure. A record nearby does not mean a home is affected; no record does not mean it is clear.
- Agency coordinates can be off by a block or more. Some leaking-tank points sit among records from another town (the build counts them as `point_in_doubt` in data/sources.json). They are kept, shown last and marked "map point may be off", and numbers.json gives the open-case share with and without them.
- A geocoder match on a different street than the one typed (another name or another street type) is refused, and so is an address that ends with another country, so a made-up address gets "not found" rather than a stranger's house. With no state or ZIP, the first match is used and the page says so.
- Most old military (FUDS) records near sample homes have no cleanup project; numbers.json gives the share that has one open or planned.
- Superfund boundaries come from EPA's own boundary layer (FAC_Superfund_Site_Boundaries_EPA_Public). An earlier public view of it had no boundary for Bunker Hill in Kellogg, Idaho; a judge found that and the layer was switched. A site with no published boundary uses its point and the 1-mile rule.
- The radon map is 1993 geology at state-map scale: it says where to test first, not what a home measures.
- Brownfields, dry cleaners and state-only lists are not included. A cemetery layer was planned and dropped because no complete US source could be fetched in time.
- Flood zones come live from FEMA's map. The lookup starts one background query with a 40-second limit; the page then asks `/api/flood` up to 4 times, and each call waits up to 12 seconds and answers "pending" while the query runs. If FEMA has not answered by then, the flood window shows a question mark and links to FEMA's Map Service Center.

## Built with Kiro

Built by Touko Ursin with AI agents (Claude) and Kiro, during Kiroween 2026.

- **Kiro** (Kiro CLI, free tier) wrote the spec in [.kiro/specs](.kiro/specs/what-haunts-this-house) from a one-page brief, the steering files ([.kiro/steering](.kiro/steering)), the four hooks ([.kiro/hooks](.kiro/hooks): honesty gate on stop, property tests on save, numbers rebuild, and spec sync, which updates design.md and tasks.md when the requirements change), two custom agents ([.kiro/agents](.kiro/agents): `plain-words` for user-facing copy, which ran once and made 11 copy edits, and `data-scout` for datasets, which was written but never run), the first versions of the lookup, server, database builder, numbers script and tests, and the MCP server with its tests. Kiro's own session logs show 12 spec-sync runs, 10 honesty-gate runs and 6 test runs on save; the raw session files are in the repo (see "Check the Kiro claims yourself" below). The save hook only started firing in the fourth run, after its path matcher was fixed; the numbers hook has never fired from the CLI. [Replays of recorded runs](https://hk-kiroween.fly.dev/static/kiro/replay.html?run=9) show the hooks in place. Each later run started from a prompt Claude wrote out of AI judge agents' reviews; Kiro wrote each change into the requirements first, then the tasks, code and tests: the address check, open and closed tank cases, plain words for old military records, a full empty state, cancelling a running search, a flood cache, `make check-live`, and in the fourth run open cases first, checked-and-clear lines, merged duplicate rows, a stable geocode and fixed hook matchers. The fourth run ended when the free tier's monthly limit ran out.
- **Claude** (Claude Code) wrote the brief and every prompt to Kiro, the data fetch and address sampling scripts, the front end and its design, the data fixes (radon group, tank location precision, flood source, Superfund boundary layer), the parts of review fixes left when a Kiro run stopped (markup in addresses, failing tests, the end of the fourth run), the night-falls costume (the house waits at dusk and night falls by how many kinds turn up, with wear, a yard-sign rider and optional sound), written into the spec as US-28 after Kiro's limit ran out, the trust fixes from the last two judge rounds (US-29 to US-31: street check, state note, tank points in doubt, feet under half a mile, scrolling to the result, plainer wording), US-32 (night falls only for live records, the whole page goes dark with the house, a guide ghost that says where to start, one row per facility, shared map points flagged) and US-33 (old military properties on a shared default point left out, every row reachable in the sheet, no history entries for failed searches), the steering files brought up to date with what shipped, the deployment and this README.

### Check the Kiro claims yourself

[.kiro/raw-sessions](.kiro/raw-sessions) holds Kiro CLI's own session files for this repo, copied unedited from `~/.kiro/sessions` on the build machine: 11 sessions (`session.json` and `messages.jsonl` each) and 5 early CLI sessions. Nothing in them was written by us except the prompts.

- Hook runs: `python3 scripts/export_hook_runs.py .kiro/raw-sessions` reads the `ContextualHookInvoked` events and rebuilds [.kiro/hook-runs.jsonl](.kiro/hook-runs.jsonl) (28 runs). The yellow "Hook" lines in the [replays](https://hk-kiroween.fly.dev/static/kiro/replay.html?run=12) are placed from these events, because the CLI does not print hook runs in the terminal.
- Custom agent: `grep -h '"agentMode"' .kiro/raw-sessions/*/*/session.json` shows the copy review ran as `plain-words` (session `sess_c1ce330f`, 11 edits). `data-scout` never ran. The other 10 sessions say `"vibe"`, Kiro CLI's default agent: the spec-first order came from the prompts (the review-fix runs ask for the requirements change before any code; the others build tasks already in the spec) and from the spec-sync hook, not from a Kiro spec mode.
- The free tier's end: session `sess_df200657` (run 12) has `"status": "failed"`; it ends with Kiro's "You've reached your monthly usage limit" error.
- The honesty gate's one stop was a false positive (SVG filter percentages in run 10); it has not caught a real hard-coded number.

MIT licensed.
