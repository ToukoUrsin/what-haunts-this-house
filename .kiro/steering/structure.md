---
inclusion: always
---

# Project Structure

```
what-haunts-this-house/
├── data/
│   ├── raw/              # Downloaded source files (not committed; reproduced by ingest scripts)
│   ├── processed/        # Normalised CSVs before DB load
│   └── haunts.db         # SQLite database with R*Tree index (generated artifact)
├── scripts/
│   ├── ingest/           # One script per data source (ust.py, npl.py, fuds.py, wells.py,
│   │                     #   brownfields.py, radon.py, cemeteries.py)
│   └── build_numbers.py  # Generates data/numbers.json from haunts.db
├── server/
│   ├── server.py         # Python 3.12 stdlib HTTP server entry point
│   ├── lookup.py         # Spatial query logic against haunts.db
│   └── geocode.py        # US Census Geocoder + FEMA NFHL live calls
├── static/
│   ├── index.html        # Static shell (served immediately on cold start)
│   ├── style.css
│   └── app.js            # Fetches /api/haunts, renders ghosts
├── tests/
│   ├── test_lookup.py    # Hypothesis property-based tests
│   └── test_api.py       # HTTP contract tests
├── docs/
│   └── BRIEF.md          # Original product brief (source of truth for intent)
└── data/numbers.json     # Generated; every on-page statistic must reference this file
```

## Conventions
- Each ingest script is idempotent: re-running it produces the same DB state.
- `build_numbers.py` must be re-run after any ingest script changes the DB.
- The `static/` directory contains only files that can be served verbatim with no server-side templating.
- All distance thresholds are defined once in `server/lookup.py` as named constants, not scattered across files.
