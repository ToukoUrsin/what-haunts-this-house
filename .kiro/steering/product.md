---
inclusion: always
---

# Product — What Haunts This House

## Purpose
Show anyone about to buy or rent a US home the public-record hazards in the ground nearby — leaking fuel tanks, Superfund sites, old military land, orphaned wells, radon-prone geology, flood zones — that a listing never mentions. Each hazard appears as a ghost in a drawn house window.

## User
One person, not an expert, with 30 seconds. They type an address (or tap a sample place) and read plain one-line captions. No prior knowledge assumed.

## The single interaction
1. User types an address or taps a sample place.
2. A house drawing appears; one ghost rises per hazard found, captioned in plain English ("A leaking fuel tank was reported 140 m away, 2009").
3. Tapping a ghost shows: the full record, exact distance, agency source with a link, and a next-step suggestion.
4. No hazard found → calm, lightly funny empty state that still names the nearest record of each type.

## Hazard layers and distances
| Layer | Source | Trigger distance |
|---|---|---|
| Leaking underground storage tank release | EPA UST Finder | within 1,500 ft (457 m) |
| Superfund NPL site | EPA NPL | inside boundary, or within 1 mile of site point |
| Formerly Used Defense Site | USACE FUDS | inside Munitions Response Site polygon, or within 1 mile of FUDS property point |
| Orphaned oil/gas well | USGS Orphaned Well DB 2026 | within 1 km |
| Radon potential | USGS geologic radon polygons | address falls in "high" zone |
| Flood zone | FEMA NFHL (live query) | address inside Special Flood Hazard Area (A*/V*) |

Brownfields and cemeteries were planned and dropped: no complete national source could be fetched in time.

## The costume
The house waits at dusk. Night falls by how many live kinds turn up (open cases, listed sites, flood zone, radon; closed-only kinds bring dusk and a faint ghost), and the whole page goes dark with it (moon, stars, cracks, a bare tree, a boarded door, a red moon at four or more). A guide ghost says in one sentence where to start, and its window beckons (US-32), windows light one by one, ghosts rise, and the yard sign's rider drops with the count. Sound only after the visitor turns it on. Reduced motion shows the final state. See DESIGN.md and US-28.

## Proof number
Run the lookup on a random sample of US residential addresses (US DOT National Address Database) and report the share with ≥ 1 hazard record within the stated distances.

## Non-goals
- Real-time government data (except geocoding and FEMA flood).
- Paid APIs.
- LLMs in the lookup path.
- Rating or ranking homes; ranking implies liability.
