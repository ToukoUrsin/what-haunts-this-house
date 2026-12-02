# Requirements — What Haunts This House

User stories and acceptance criteria use EARS (Easy Approach to Requirements Syntax) notation. Each acceptance criterion is independently testable.

---

## US-1 Address lookup

**As a** prospective home buyer or renter,  
**I want to** type a US address and see nearby public hazard records,  
**so that** I can learn what is in the ground near a home before committing to it.

### Acceptance criteria

1. **[Ubiquitous]** The system shall display a text input on initial load with placeholder text that invites the user to type an address.
2. **[Event-driven]** When the user submits a valid US address, the system shall geocode it by first calling the US Census Geocoder; when Census returns no match or does not answer within its timeout, the system shall make one follow-up call to OpenStreetMap Nominatim (US addresses only, house- or street-level results, at most one request per second). When the OpenStreetMap geocoder places the address, the page shall display "Address located with OpenStreetMap (© OpenStreetMap contributors)". The system shall accept an OpenStreetMap result only when the result includes a `house_number` in its address details; a street-level point without a house number shall be treated as not found. When an OSM result is used, the page heading shall display the address the user typed (normalised), not OSM's own label.
3. **[Event-driven]** When geocoding succeeds and coordinates are supplied directly (no geocoder round-trip), the system shall complete the spatial query and return a JSON response within **p95 ≤ 250 ms** on a local server (measured 2026-12-01 over 100 sample addresses with coordinates given: p50 44 ms, p95 227 ms). The Census geocoder adds its own network time on top of that; warm lookups by address measured 1.9 to 3.1 s end to end, nearly all of it the geocoder. *(Changed by Claude after measuring; Kiro's draft said 100 ms without a measurement.)*
4. **[Unwanted behaviour]** If both geocoders find no match, the system shall display "We couldn't find that address. Try street, city and state, like 100 Main St, Columbus, OH." and shall not proceed to a spatial query.
5. **[Unwanted behaviour]** If both geocoders are unreachable, the system shall return HTTP 502 with `{"error": "geocoder_unavailable"}` and the page shall display "The US Census address service isn't answering right now. Try again in a minute, or open one of the sample places below."
6. **[Event-driven]** When the user taps one of five provided sample places, the system shall behave identically to a typed address. Sample places shall be public buildings, never private residences.
7. **[Unwanted behaviour]** If the address string is longer than 200 characters, or does not contain a house number, or does not contain either a city name (preceded by a comma) or a 5-digit ZIP code, the system shall return HTTP 400 with `{"error": "address_incomplete"}` and the page shall display "Type a street address with a number and a city, like 100 Main St, Columbus, OH." No internal server error (HTTP 500) shall be produced by any address string input, however malformed.

---

## US-2 Hazard ghost display

**As a** user who has submitted an address,  
**I want to** see one ghost per hazard type found,  
**so that** I can understand at a glance how many types of hazard records exist nearby.

### Acceptance criteria

8. **[Ubiquitous]** The system shall render a drawn house illustration with one ghost per distinct hazard type found.
9. **[Ubiquitous]** Each ghost shall display a one-sentence caption in plain English including: hazard type, distance in metres or miles (whichever is shorter to display), and year of the record.
10. **[Ubiquitous]** The system shall not display more ghost slots than there are distinct hazard layer types (6 total: UST, Superfund, FUDS, well, radon, flood). The cemetery layer was dropped for launch and the house has 6 windows.
11. **[Event-driven]** When no hazard record is found within any trigger distance, the system shall display the empty-state message, naming the nearest record of each type (including its name and distance) regardless of distance.
12. **[Unwanted behaviour]** The system shall not use the words "contaminated", "toxic", "dangerous", or "unsafe" in any generated caption unless those words appear verbatim in the source record and are explicitly quoted.

---

## US-3 Ghost detail panel

**As a** user curious about a specific ghost,  
**I want to** tap it and see the full record details,  
**so that** I know exactly what the record says and what I can do next.

### Acceptance criteria

13. **[Event-driven]** When the user taps a ghost, the system shall display: the full record fields from the source dataset, the exact distance in metres, the name of the source dataset, a hyperlink to the source record or dataset labelled by what it opens (e.g. "EPA site page", "Agency data row"), the dataset's publication or last-updated date shown as "Data fetched YYYY-MM-DD", and a next-step suggestion.
14. **[Ubiquitous]** Every detail panel shall include a plain-English proximity disclaimer ("This record means a release was reported nearby, not that your home is affected.") in visible text, not a tooltip.
15. **[Ubiquitous]** Next-step suggestions shall be concrete and cost-aware (e.g. "Radon test kits cost about $15 at hardware stores").
16. **[Unwanted behaviour]** If a source dataset date is unavailable, the system shall display "date unknown" rather than omitting the field.
17. **[Ubiquitous]** For leaking tank records the detail panel shall show "open case" when the status is "Open" and "closed: No Further Action" when it is not. The EPA misspelling "Unkown" in the status field shall be displayed as "Unknown".

---

## US-4 Flood zone (live FEMA query)

**As a** user submitting an address,  
**I want to** know whether the address is in a FEMA Special Flood Hazard Area,  
**so that** I can factor flood risk into my decision.

### Acceptance criteria

18. **[Event-driven]** When coordinates are available, the system shall query the FEMA NFHL live API. The initial `/api/haunts` call uses a short timeout of **4.5 s** (defined as `FEMA_TIMEOUT_S` in `server/fema.py`); the follow-up `/api/flood` call uses a longer timeout of **12 s** (defined as `FLOOD_LATER_TIMEOUT_S` in `server/server.py`). Both timeout values shall be documented consistently in requirements, design, steering and README.
19. **[Event-driven]** When the FEMA response arrives in time, the system shall display whether the address is inside a Special Flood Hazard Area (zones A\* or V\*). The other hazard records appear immediately from the database; the flood window fills in when `/api/flood` answers.
20. **[Unwanted behaviour]** If the FEMA query times out or returns an error, the system shall display "Flood zone status unavailable — FEMA did not respond in time" and shall not display a default or fallback flood status.

---

## US-5 Spatial correctness by layer

**As a** developer,  
**I want to** verify that every layer triggers only within its documented distance,  
**so that** published proximity claims are accurate.

### Acceptance criteria

21. **[Ubiquitous]** The system shall trigger the leaking UST layer only for release records whose point is within 457 m (1,500 ft) of the query coordinates.
22. **[Ubiquitous]** The system shall trigger the Superfund layer only when the query point is inside a site boundary polygon or within 1,609 m (1 mile) of the site point.
23. **[Ubiquitous]** The system shall trigger the FUDS layer only when the query point is inside a Munitions Response Site polygon or within 1,609 m of the FUDS property point.
24. **[Ubiquitous]** The system shall trigger the orphaned well layer only for well records within 1,000 m of the query coordinates.
25. **[Ubiquitous]** ~~Brownfields removed — no national point dataset available.~~
26. **[Ubiquitous]** The system shall trigger the radon layer only when the query point falls inside a "high" geologic radon potential polygon (GRP == 1, the USGS "high" class with Radon Index 12+, per USGS Open-File Report 93-292).
27. **[Ubiquitous]** ~~Cemetery layer dropped for launch — see T8.~~

---

## US-6 Statistics and numbers

**As a** user reading the Methods page or any app statistic,  
**I want to** know that every number came from the actual dataset,  
**so that** I can trust the figures shown.

### Acceptance criteria

28. **[Ubiquitous]** Every numeric statistic displayed in the UI, Methods page, or README shall correspond to a key in `data/numbers.json`.
29. **[Ubiquitous]** `data/numbers.json` shall be generated exclusively by `scripts/build_numbers.py` from the live database; no statistic shall be hard-coded in HTML, JS, or documentation prose.
30. **[Ubiquitous]** `data/numbers.json` shall include `share_open_tank_case_pct`: the share of sample addresses within 457 m of at least one Open leaking-tank case, computed with the same Wilson interval style as the headline figure. The Methods page shall display this figure.

---

## US-7 Performance and accessibility

**As a** user on a mid-range phone,  
**I want to** see the page and results quickly even on a slow connection,  
**so that** the app is usable during a property viewing.

### Acceptance criteria

31. **[Ubiquitous]** The system shall serve a static HTML shell as the first response so that first paint occurs in under 1 s even after a cold start.
32. **[Ubiquitous]** The layout shall be fully usable at 390 px viewport width with no horizontal scrolling.
33. **[Ubiquitous]** Ghost captions and detail panel text shall pass WCAG 2.1 AA colour-contrast requirements against the light ink-on-paper theme.

---

## US-8 API completeness and correctness

**As a** developer consuming the `/api/haunts` response,  
**I want to** receive a clean, accurate JSON structure,  
**so that** the front end renders correct information without defensive workarounds.

### Acceptance criteria

34. **[Ubiquitous]** The `/api/haunts` response shall not include a `"cemetery"` key in the `nearest` object or anywhere else in the response body.
35. **[Ubiquitous]** Every leaking-tank record in the API response shall include an `"open"` boolean field (`true` only when the status value is exactly `"Open"`).
36. **[Ubiquitous]** Every source link in a detail panel shall be labelled by what it opens: Superfund links (cumulis.epa.gov) are labelled "EPA site page"; leaking-tank and well links (ArcGIS query pages) are labelled "Agency data row" (since US-32: "EPA's raw data row" and "USGS raw data row"); FUDS links are labelled "USACE FUDS data"; radon links point to `https://pubs.usgs.gov/publication/ofr93292` and are labelled "USGS radon report"; flood links keep FEMA's URL and are labelled "FEMA flood map".

---

## US-9 Hook exit codes

**As a** developer using Kiro hooks,  
**I want to** both hooks to exit non-zero when a check fails,  
**so that** a failed honesty gate or broken tests are visible in the hook log rather than silently passing.

### Acceptance criteria

37. **[Ubiquitous]** The `honesty-gate.json` hook command shall exit non-zero when `scripts/check_honesty.py` exits non-zero (e.g. use `bash -c 'set -o pipefail; ...'` or drop the `tail` pipe).
38. **[Ubiquitous]** The `tests-on-save.json` hook command shall exit non-zero when pytest exits non-zero.

---

## US-10 Junk record names

**As a** user reading a ghost card or empty-state entry,  
**I want to** see a meaningful name even when the agency stored no real site name,  
**so that** I am not confused by agency filler text.

### Acceptance criteria

39. **[Ubiquitous]** When a record's `name` field equals any of `"Property"`, `"Commercial Property"`, `"Unknown"`, `"No Location Aid"`, `"In Dot Row"`, `"Closed-Lackof Recent Info"`, `"N/A"`, `"None"`, or is empty/null, the system shall display `"Unnamed site (the agency gave no name)"` in the resident row, the detail panel, and the empty-state list. The raw value shall not be shown.

---

## US-11 FUDS "no cleanup needed" status

**As a** user reading an old-military-land ghost card,  
**I want to** understand USACE's "Properties without projects" status in plain language,  
**so that** I know the status means no cleanup was needed, not that something is unknown.

### Acceptance criteria

40. **[Ubiquitous]** When a FUDS record's `status` is `"Properties without projects"`, the system shall display it as `"No cleanup project needed (USACE)"`.
41. **[Event-driven]** When every FUDS record visible in a lookup has the status `"Properties without projects"`, the FUDS ghost shall be rendered faint (the same `isQuiet()` rule as a closed-tank ghost).

---

## US-12 Full empty-state detail

**As a** user whose address has no hazard records within any trigger distance,  
**I want to** see a specific answer for each hazard kind (not just the ones with nearby records),  
**so that** I know the search actually ran for every kind.

### Acceptance criteria

42. **[Ubiquitous]** For each of the six hazard kinds, the empty-state area shall display one of:
    - For the four point layers (UST, Superfund, FUDS, wells): the name and distance of the nearest record if one exists within 25 km (16 mi), or `"none within 25 km (16 mi)"` when the API's `nearest` value for that kind is null.
    - For radon: `"not in a high radon area"`.
    - For flood: one of `"outside FEMA's flood area"`, `"inside FEMA's flood area"`, or `"FEMA's map did not answer"`.

---

## US-13 Check button stays enabled during lookup

**As a** user who wants to check a different address mid-lookup,  
**I want to** be able to submit a new address while a previous lookup is still running,  
**so that** I am not forced to wait for the previous request to finish.

### Acceptance criteria

43. **[Event-driven]** When the user submits a new address while a previous lookup is in progress, the system shall abort the previous lookup and start the new one immediately. The Check button shall remain enabled during a running lookup.

---

## US-14 Shared link label validation

**As a** user opening a shared link with `?lat=..&lon=..&label=...`,  
**I want to** see a trustworthy label for the pinned location,  
**so that** a shared link cannot display arbitrary text as an address.

### Acceptance criteria

44. **[Ubiquitous]** When a shared link carries a `label` query parameter, the system shall display that label only when it exactly matches one of the labels in `static/samples.json`. All other label values shall be replaced with `"Pinned spot, LAT, LON"` (coordinates to 4 decimal places).

---

## US-15 FEMA flood query deduplication

**As a** developer,  
**I want to** the `/api/flood` endpoint to reuse a FEMA query already in flight for the same coordinates,  
**so that** a second browser call does not start a redundant second FEMA request.

### Acceptance criteria

45. **[Event-driven]** When `/api/haunts?flood=later` is called, the server shall start the FEMA query in a background thread and cache its result for 120 s, keyed by `(lat, lon)` rounded to 5 decimal places.
46. **[Event-driven]** When `/api/flood` is called for the same coordinates within 120 s, it shall wait on the already-running FEMA query (up to `FLOOD_LATER_TIMEOUT_S`) instead of starting a new one.
47. **[Event-driven]** When `/api/flood` is called after the cache has expired or for coordinates with no pending query, it shall start a fresh FEMA query.
48. **[Unwanted behaviour]** When the FEMA query times out, `/api/flood` shall try once more before returning `"timeout"`.

---

## US-16 `build_numbers.py` headline sentence

**As a** reader of the Methods page or README,  
**I want to** the headline sentence to include the open-tank-case share and the Superfund-only share in a fixed format,  
**so that** the two context numbers are always present without being typed by hand.

### Acceptance criteria

49. **[Ubiquitous]** The `headline.sentence` field in `data/numbers.json` shall be generated as: `"of {sample_size:,} random US street addresses are within our distance of a leaking fuel tank, Superfund site, old military site or orphaned well record. {open_pct}% are near a leaking tank case that is still open. A Superfund-only check finds {superfund_pct}%. The big listing sites show no section for any of these."` where every number is computed from the proof-run data.

---

## US-17 Live-site spot-check script

**As a** developer or reviewer,  
**I want to** run a quick check against the live site using the same sample addresses,  
**so that** I can confirm the live API returns the same headline share as `build_numbers.py` without re-fetching 10 GB.

### Acceptance criteria

50. **[Ubiquitous]** `scripts/check_live.py` shall read `data/sample_homes.csv`, call `GET /api/haunts?lat=..&lon=..&flood=later` for each row (at most 4 concurrent requests, stdlib only), and print the headline share, the open-case share, and per-kind shares in the same format as `build_numbers.py` outputs them.
51. **[Ubiquitous]** `scripts/check_live.py` shall accept the base URL as a positional argument and default to `https://hk-kiroween.fly.dev`.
52. **[Ubiquitous]** The `Makefile` shall include a `check-live` target that runs `scripts/check_live.py`, and `README.md`'s Reproduce section shall mention `make check-live`.

---

## US-18 Hook path matchers

**As a** developer using Kiro hooks,  
**I want to** the tests-on-save and numbers-on-build hooks to fire when the CLI passes an absolute file path,  
**so that** saving a server or scripts file actually runs the hook.

### Acceptance criteria

53. **[Ubiquitous]** The `matcher` field in `tests-on-save.json` shall use the pattern `(^|/)(server|scripts)/[^/]+\.py$` (or equivalent) so it matches both relative and absolute paths.
54. **[Ubiquitous]** The `matcher` field in `numbers-on-build.json` shall use the pattern `(^|/)scripts/build_(db|numbers)\.py$` (or equivalent) so it matches both relative and absolute paths.

---

## US-19 Open UST cases sorted first

**As a** user reading the detail sheet for a leaking-tank ghost,  
**I want to** see open cases at the top of the list,  
**so that** the most important records are not buried behind closed ones.

### Acceptance criteria

55. **[Ubiquitous]** When a UST layer has both open and closed records, the detail sheet shall list open records before closed records; within each group records shall be sorted by distance ascending.
56. **[Ubiquitous]** The resident row for the UST layer shall show the nearest **open** case (name and distance) when at least one open case exists, together with a count of open cases (e.g. "2 open cases"). When no open case exists the row shall show the nearest record as before.

---

## US-20 Additional FUDS plain-language statuses

**As a** user reading an old-military-land ghost card,  
**I want to** understand all three USACE status values in plain language,  
**so that** I am not confused by agency terminology.

### Acceptance criteria

57. **[Ubiquitous]** The system shall translate the three USACE status values as follows:
    - `"Properties without projects"` → `"No cleanup project needed (USACE)"`
    - `"Properties with all projects at site closeout"` → `"All cleanup projects finished (USACE)"`
    - `"Properties with projects"` → `"Cleanup project open or planned (USACE)"`
58. **[Event-driven]** When every FUDS record visible in a lookup has a status of either `"Properties without projects"` or `"Properties with all projects at site closeout"`, the FUDS ghost shall be rendered faint.

---

## US-21 Checked-and-clear roster

**As a** user whose address has no hazard records within some (but not all) trigger distances,  
**I want to** see a "checked, none found" line for every hazard kind even when results exist for other kinds,  
**so that** I know the search ran for each kind, not just the ones with hits.

### Acceptance criteria

59. **[Ubiquitous]** The results roster shall always display all six hazard kinds, whether or not each has records within its trigger distance. For kinds with no record found, the roster shall show one short line such as "Leaking fuel tank: checked, none within 1,500 ft". The empty-state full page (AC 42) is shown only when **all** six kinds are empty.
60. **[Ubiquitous]** For the flood kind the checked-and-clear line shall read "outside FEMA's high-risk area (zone X)" once FEMA answers with no SFHA, "FEMA's map did not answer" on timeout, and "High-risk flood zone (SFHA)" when inside the SFHA.

---

## US-22 Duplicate UST facility rows collapsed

**As a** user reading the results,  
**I want to** see each facility listed once even when it has multiple tank records,  
**so that** the same name does not appear twice in the roster.

### Acceptance criteria

61. **[Ubiquitous]** When two or more UST records share the same facility name and are within 10 m of each other, the resident row shall show them as a single entry with a case count (e.g. "2 cases"). All individual source links shall remain accessible in the detail sheet.

---

## US-23 Geocoder address cache

**As a** user submitting the same address multiple times,  
**I want to** receive the same geocoded point each time,  
**so that** distances to records are consistent across lookups.

### Acceptance criteria

62. **[Ubiquitous]** The server shall cache geocoder results in memory, keyed by normalised address (lower-cased, single-spaced), for 24 hours. A second lookup for the same normalised address shall return the cached coordinates without calling any external geocoder.
63. **[Ubiquitous]** When an OSM geocoder result is returned for an address, the `address_used` field in the API response shall contain the address the user typed (normalised), not OSM's own display label.

---

## US-24 ZIP-only address rejected immediately

**As a** user who accidentally types only a ZIP code,  
**I want to** see an immediate "address incomplete" error,  
**so that** I am not left waiting 4+ seconds for the geocoders to time out.

### Acceptance criteria

64. **[Unwanted behaviour]** If the address string contains only digits and spaces (no letter characters), the system shall return HTTP 400 with `{"error": "address_incomplete"}` without calling any geocoder.

---

## US-25 Sample chip cleared on new typed search

**As a** user who tapped a sample place and then types a different address,  
**I want to** the sample chip highlight to clear when I submit my typed address,  
**so that** the UI does not show a chip as selected when a different address is displayed.

### Acceptance criteria

65. **[Event-driven]** When the user submits a typed address via the form, any previously highlighted sample chip shall have its active/selected state removed.

---

## US-26 MCP tool and steering accuracy

**As a** developer using the MCP tool or reading the steering files,  
**I want to** the descriptions to name only the six hazard kinds the site shows,  
**so that** the tool and steering are accurate about what the database contains.

### Acceptance criteria

66. **[Ubiquitous]** The `haunts_lookup` MCP tool description and its output shall not mention brownfields or cemeteries. The six kinds named shall be: leaking underground storage tank (UST), Superfund NPL site, Formerly Used Defense Site (FUDS), orphaned oil/gas well, high-radon geology, and flood zone.
67. **[Ubiquitous]** The steering file `tech.md` shall accurately describe the current flood behaviour: `/api/haunts?flood=later` starts one background FEMA query (40 s limit); `/api/flood` waits up to 12 s and answers "pending" while it runs; the page asks up to 4 times. It shall not describe a "retry" on timeout by `/api/flood`.

---

## US-27 Flood behaviour documented consistently

**As a** developer reading the project documentation,  
**I want to** README, steering/tech.md, and design.md to agree on the flood query flow,  
**so that** there is one authoritative description to refer to.

### Acceptance criteria

68. **[Ubiquitous]** `README.md`, `.kiro/steering/tech.md`, and `DESIGN.md` shall all describe the flood flow as: `/api/haunts?flood=later` seeds one 40 s background FEMA query; `/api/flood` waits up to 12 s and returns "pending" if the query is still running; the browser asks `/api/flood` up to 4 times. None of these documents shall describe the old "retry" mechanism.

---

## US-28 Night falls (costume)

*Written by Claude after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** person checking an address,  
**I want to** see the house change with what is found near it,  
**so that** a busy address feels different from a quiet one before I read a word.

### Acceptance criteria

69. **[State-driven]** While no address is checked, or when nothing is found within our distances, the house shall stand at dusk with a clean face and its yard sign shall read "ALL QUIET" after a check.
70. **[Event-driven]** When records of one or more kinds are found, night shall fall over the scene in proportion to the number of kinds (one kind: night, moon, first stars, a crack; two: deeper night, more stars, cloud, missing shingles, fog; three: a bare tree, a boarded door, a crooked chimney; four or more: a second fog bank and a red moon), the windows shall light one after another with their ghosts rising, and the yard sign's rider shall drop with the number of kinds nearby.
71. **[Optional feature]** Where the visitor turns sound on, the reveal shall play wind as night falls and one bell per ghost as it rises, made in the browser with no audio files; sound shall be off until turned on and the choice shall be remembered on that device.
72. **[Ubiquitous]** With prefers-reduced-motion, the scene shall show its final state with no transition or animation.

---

## US-29 No confident answer for the wrong place (judge round 4)

*Written by Claude from two AI judges' round-4 reviews, after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** person checking an address,  
**I want to** know when the address or a record may not be where I think,  
**so that** a quiet result or an open case is never about the wrong place.

### Acceptance criteria

73. **[Unwanted behaviour]** If the geocoder's match names a different street than the one typed (for example "742 Evergreen Terrace, Springfield" matched to "742 TER, SPRINGFIELD, MO"), then the system shall not use that match; when no geocoder matches the typed street, the API shall answer 404 `address_not_found`.
74. **[Event-driven]** When the typed address names neither a state nor a ZIP code, the result shall say that no state was given, so this is the first match, and to add the state if it is the wrong town.
75. **[Ubiquitous]** A leaking-tank record whose agency town matches no other record within 3 km (with at least 5 such records around it) shall be kept but marked: it sorts after the other cases of the same status, its row says "map point may be off", and its sheet entry names the agency's town. numbers.json shall report the open-case share both with and without these records.
76. **[Ubiquitous]** Distances under half a mile shall be shown in feet (so a tank at 1,480 ft never reads "0.3 mi" against a 1,500 ft rule), EPA substance values shall show each real value once and drop "Unknown", and the methods page shall say how many old-military records near sample addresses have a cleanup project open or planned.

---

## US-30 Clearer answers for strangers (judge round 5)

*Written by Claude from two AI judges' round-5 reviews, after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** stranger trying the site with my own address,  
**I want to** get a straight answer about where it looked and what to do next,  
**so that** I am never shown a quiet house for the wrong place, or left hunting for the result.

### Acceptance criteria

77. **[Unwanted behaviour]** If the typed street type differs from the matched one (Baker St against BAKER LN), or the address ends with a country other than the US, then the system shall not use the match; a non-US address shall get 400 `outside_us` and the page shall say it covers US addresses only.
78. **[Ubiquitous]** An address with a house number, a street type and a word after it ("2900 Main St Dallas") shall count as having a city, with or without a comma.
79. **[Event-driven]** When a result is drawn and any part of the house is outside the viewport, the page shall scroll the result into view; the faint-ghost legend shall show only when a faint ghost is on the house.
80. **[Ubiquitous]** The empty result shall say "Quiet here." (no alarm wording), the Superfund sheet's next step shall name the question to ask the seller or landlord, and a search that cancels one still running shall replace its history entry, so Back skips the abandoned address.

---

## US-31 No early all-clear, no unexplained codes (judge round 6)

*Written by Claude from two AI judges' round-6 reviews, after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** person reading a result quickly,  
**I want to** see only answers that are final and readable,  
**so that** I don't leave with "quiet" for a place FEMA has not answered for yet.

### Acceptance criteria

81. **[State-driven]** While the flood answer is pending and nothing else was found, the page shall say "Quiet so far. Still asking FEMA's flood map." instead of "Quiet here.".
82. **[Ubiquitous]** Distances from half a mile to 2 miles shall show two decimals (1.02 mi, never "1.0 mi" for a record past the 1-mile rule), the empty state shall use the same flood wording as the result rows, and one- or two-letter substance codes shall be left out.
83. **[Event-driven]** When the page goes back to the empty house, no sample stays highlighted and the yard sign holds no count.
84. **[Ubiquitous]** The focus outline shall not use the error colour, and four or more kinds shall turn the moon visibly red.

---

## US-32 Night falls for what is still live, and a ghost that guides (judge round 6, costume)

*Written by Claude from two AI judges' round-6 reviews, after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** home buyer or renter looking at a result,  
**I want to** feel the difference between an address with an open case and one with only old, closed records, and be told where to start,  
**so that** the scariest scene goes to the address that deserves it and I know which record to ask about first.

### Acceptance criteria

85. **[Ubiquitous]** Night shall fall by the number of live kinds (a kind with an open tank case, a listed Superfund site, an old military record with a cleanup project, an orphaned well, a flood zone or high radon geology). Kinds whose records are all closed or need no cleanup shall light a faint window and bring only dusk. Superseding AC 69 to 72 and the moon part of AC 84, a red moon needs four live kinds.
86. **[Event-driven]** When a result has at least one live kind, the whole page shall take on the night (dark background, light ink); with only faint ghosts it shall turn to dusk; the empty house and a quiet result keep the daylight page. The house drawing keeps its own colours.
87. **[Event-driven]** When a result is drawn, a guide ghost shall say in one sentence where to start (inside a Superfund boundary, then the nearest open tank case, a listed Superfund site, a flood zone, a military cleanup project, an orphaned well, radon geology; otherwise old closed cases, a pending flood answer, or a quiet house), its window shall beckon, and tapping the guide shall open that window's records.
88. **[Ubiquitous]** Leaking-tank records with the same facility name shall be one row in the sheet, saying how many map points they sit on; a record whose exact map point the agency also gave to differently named facilities shall say its real place may be elsewhere (`shared_point` in the API).
89. **[Ubiquitous]** Error messages shall stay specific and a little playful ("No house answers at that address.", "Our ghosts only haunt the United States"), and links to raw agency tables shall say they are raw data rows.

## US-33 Data a stranger can trust on the first try (judge round 7)

*Written by Claude from two AI judges' round-7 reviews, after the Kiro free tier's monthly limit ran out; built by Claude.*

**As a** first-time visitor typing my own address,  
**I want to** get records that are really near me, every record behind a ghost, and copy that neither shrugs off closed cases nor breaks on the example it gives me,  
**so that** I trust the house on the first try.

### Acceptance criteria

90. **[Ubiquitous]** An old military property whose exact map point the Corps also gave to two or more differently named properties (a shared default point, such as 42 Seattle properties on one downtown coordinate) shall be left out, as tank records on a shared default point are, and numbers.json shall be re-measured with the same rule.
91. **[Event-driven]** When a window holds more than 12 rows, the sheet shall show the rest behind a "Show N more" control, each row with its own source link.
92. **[Ubiquitous]** Only a search that found a house shall add a history entry; Back shall never walk through error states.
93. **[Ubiquitous]** The input's placeholder and the example address in error messages shall be an address the geocoder finds.
94. **[Ubiquitous]** The faint-only guide shall not play closed cases down ("Closed is not the same as never there"); the tank description shall say "often at a gas station"; a flood row without a dataset date shall say it was asked live from FEMA's map; dusk shall have no moon (the moon needs a live kind); and the page's text colour shall switch at the middle of the day-to-night fade, so text never sits grey on grey.
