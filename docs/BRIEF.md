# What Haunts This House — product brief (input for the Kiro spec)

## One line
Type any US address and see the hazards that public records hold about the ground around it — leaking fuel tanks, Superfund sites, old military land that may hold unexploded ordnance, orphaned oil and gas wells, brownfields, radon-prone geology, flood zones — that a home listing never shows. Each hazard appears as a "ghost" in the window of a drawn house.

## Who it is for
A person about to buy or rent a home (or who already lives there) and wants to know what is in the ground nearby before signing. They are not experts. They have 30 seconds.

## The one interaction
1. Type an address (or tap one of three sample places).
2. A house drawing appears; one ghost rises into a window for each hazard found, with a plain one-line caption ("A leaking fuel tank was reported 140 m away, 2009").
3. Tap a ghost: what the record says, the exact distance, the agency source with a link, and what to do next (e.g. "Radon test kits cost about $15").
4. No hazard: a calm, funny empty state ("Suspiciously quiet. No ghosts within a mile.") that still names the nearest record of each kind.

## Data (all public, US federal, preloaded — no live government call at lookup time except geocoding and flood)
- EPA UST Finder: leaking underground storage tank releases (lat/lon, reported date, status, substance).
- EPA Superfund National Priorities List sites (points + site boundary polygons, status).
- USACE Formerly Used Defense Sites: property points + Munitions Response Site polygons.
- USGS Documented Orphaned Well Database 2026 (130,121 unplugged orphaned oil and gas wells).
- EPA Brownfields (ACRES) properties.
- USGS geologic radon potential polygons.
- USGS GNIS cemeteries (shown as a friendly, non-hazard "neighbour" ghost; never counted as a hazard).
- FEMA National Flood Hazard Layer (live point query; if FEMA does not answer in 3 s, say so).
- US Census Geocoder for address -> coordinates (live).

## Distances (our documented choices, shown in the app's Methods page)
- Leaking tank release: within 1,500 ft (457 m) — the radius EPA's own UST Finder uses for "population within 1,500 ft".
- Superfund: inside the site boundary, or within 1 mile of the site point.
- Old military site: inside a Munitions Response Site polygon (strong), or within 1 mile of a FUDS property point.
- Orphaned well: within 1 km.
- Brownfield: within 500 m.
- Cemetery: within 200 m (not a hazard).
- Radon: the address lies in a "high" geologic radon potential area.
- Flood: the address lies in a FEMA Special Flood Hazard Area (zones A*/V*).

## Honesty rules (must hold everywhere)
- We report proximity to a public record, never contamination of the house. Every ghost card says so in plain words.
- Every ghost links to its source record or dataset and shows the dataset's date.
- Anything synthetic or illustrative is labelled where it appears. Sample places are public buildings, never private homes.
- Every number on any page comes from one generated file, numbers.json, produced by a script on the final data.

## Proof number
Run the same lookup on a random sample of real US home addresses (US DOT National Address Database, residential points) and report the share with at least one hazard record within the distances above. Baseline: the big listing sites show climate risk (flood, fire, heat, wind, air) but none of these records.

## Constraints
- Lookup answers in under 1.5 s (p95) on a Fly shared-cpu-1x 512 MB machine; first paint of the page under 1 s even after a cold start (static shell first).
- Works at 390 px phone width. Light theme: ink on paper, hand-drawn house; spooky but calm. No dense text.
- Stack: Python 3.12 stdlib HTTP server + SQLite R*Tree index built by scripts; vanilla HTML/CSS/JS front end; Hypothesis property-based tests; no paid APIs; no LLM in the lookup path.
