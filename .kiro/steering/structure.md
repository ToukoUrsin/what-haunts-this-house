---
inclusion: always
---

# Project Structure

```
what-haunts-this-house/
├── data/
│   ├── raw/                  # Downloaded source files (not committed; make fetch)
│   ├── haunts.db             # SQLite database with R*Tree indexes (generated; make data)
│   ├── sources.json          # Per-layer source URL, fetch date, row and skip counts (generated)
│   ├── sample_homes.csv      # The 2,000 sample coordinates (generated; make sample)
│   └── numbers.json          # Every on-page statistic (generated; make numbers)
├── scripts/
│   ├── fetch_all.sh          # Fetches every layer (fetch_arcgis.py for ArcGIS layers) and the NAD zip
│   ├── build_db.py           # Normalises data/raw into haunts.db
│   ├── sample_homes.py       # Reservoir sample of NAD addresses
│   ├── build_numbers.py      # Runs the lookup on the sample, writes numbers.json
│   ├── check_live.py         # Reruns the sample against the live site
│   ├── check_honesty.py      # Fails on hard-coded statistics or alarm words in pages
│   └── build_built_page.py   # Generates static/built.html from .kiro and the README
├── server/
│   ├── server.py             # Python stdlib HTTP server and routes
│   ├── lookup.py             # Spatial queries against haunts.db; distance constants
│   ├── geocode.py            # US Census geocoder, OpenStreetMap fallback, 24 h cache
│   ├── fema.py               # FEMA flood zones (Esri Living Atlas copy of the NFHL)
│   └── flood_cache.py        # One background flood query per point
├── mcp/haunts_mcp.py         # stdio MCP server over haunts.db
├── static/                   # index.html, style.css, app.js, methods page, kiro replays
├── tests/                    # pytest + Hypothesis property tests
└── DESIGN.md                 # Visual system and the night-falls costume
```

## Conventions
- build_db.py is idempotent: re-running it produces the same DB state.
- `make numbers` must be re-run after any change to the DB or the lookup.
- The `static/` directory contains only files that can be served verbatim with no server-side templating.
- All distance thresholds are defined once in `server/lookup.py` as named constants, not scattered across files.
