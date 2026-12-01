# Requirements — What Haunts This House

User stories and acceptance criteria use EARS (Easy Approach to Requirements Syntax) notation. Each acceptance criterion is independently testable.

---

## US-1 Address lookup

**As a** prospective home buyer or renter,  
**I want to** type a US address and see nearby public hazard records,  
**so that** I can learn what is in the ground near a home before committing to it.

### Acceptance criteria

1. **[Ubiquitous]** The system shall display a text input on initial load with placeholder text that invites the user to type an address.
2. **[Event-driven]** When the user submits a valid US address, the system shall geocode it by first calling the US Census Geocoder; when Census returns no match or does not answer within its timeout, the system shall make one follow-up call to OpenStreetMap Nominatim (US addresses only, house- or street-level results, at most one request per second). When the OpenStreetMap geocoder places the address, the page shall display "Address located with OpenStreetMap (© OpenStreetMap contributors)". The system shall accept an OpenStreetMap result only when the result includes a `house_number` in its address details; a street-level point without a house number shall be treated as not found.
3. **[Event-driven]** When geocoding succeeds, the system shall query all hazard layers against the returned coordinates and render results within 1.5 s at p95.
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
36. **[Ubiquitous]** Every source link in a detail panel shall be labelled by what it opens: Superfund links (cumulis.epa.gov) are labelled "EPA site page"; leaking-tank and well links (ArcGIS query pages) are labelled "Agency data row"; FUDS links are labelled "USACE FUDS data"; radon links point to `https://pubs.usgs.gov/publication/ofr93292` and are labelled "USGS radon report"; flood links keep FEMA's URL and are labelled "FEMA flood map".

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

49. **[Ubiquitous]** The `headline.sentence` field in `data/numbers.json` shall be generated as: `"of {sample_size:,} random US street addresses are within our distance of a leaking fuel tank, Superfund site, old military site or orphaned well record. {open_pct}% are near a leaking tank case that is still open. A Superfund-only check finds {superfund_pct}%. Listing pages have no section for any of these."` where every number is computed from the proof-run data.

---

## US-17 Live-site spot-check script

**As a** developer or reviewer,  
**I want to** run a quick check against the live site using the same sample addresses,  
**so that** I can confirm the live API returns the same headline share as `build_numbers.py` without re-fetching 10 GB.

### Acceptance criteria

50. **[Ubiquitous]** `scripts/check_live.py` shall read `data/sample_homes.csv`, call `GET /api/haunts?lat=..&lon=..&flood=later` for each row (at most 4 concurrent requests, stdlib only), and print the headline share, the open-case share, and per-kind shares in the same format as `build_numbers.py` outputs them.
51. **[Ubiquitous]** `scripts/check_live.py` shall accept the base URL as a positional argument and default to `https://hk-kiroween.fly.dev`.
52. **[Ubiquitous]** The `Makefile` shall include a `check-live` target that runs `scripts/check_live.py`, and `README.md`'s Reproduce section shall mention `make check-live`.
