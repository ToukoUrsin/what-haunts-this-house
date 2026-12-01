# Requirements — What Haunts This House

User stories and acceptance criteria use EARS (Easy Approach to Requirements Syntax) notation. Each acceptance criterion is independently testable.

---

## US-1 Address lookup

**As a** prospective home buyer or renter,  
**I want to** type a US address and see nearby public hazard records,  
**so that** I can learn what is in the ground near a home before committing to it.

### Acceptance criteria

1. **[Ubiquitous]** The system shall display a text input on initial load with placeholder text that invites the user to type an address.
2. **[Event-driven]** When the user submits a valid US address, the system shall geocode it via the US Census Geocoder and return (lat, lon) coordinates.
3. **[Event-driven]** When geocoding succeeds, the system shall query all hazard layers against the returned coordinates and render results within 1.5 s at p95.
4. **[Unwanted behaviour]** If the Census Geocoder returns no match, the system shall display "Address not found — try adding a city or state" and not proceed to a spatial query.
5. **[Event-driven]** When the user taps one of three provided sample places, the system shall behave identically to a typed address. Sample places shall be public buildings, never private residences.

---

## US-2 Hazard ghost display

**As a** user who has submitted an address,  
**I want to** see one ghost per hazard type found,  
**so that** I can understand at a glance how many types of hazard records exist nearby.

### Acceptance criteria

6. **[Ubiquitous]** The system shall render a drawn house illustration with one ghost per distinct hazard type found.
7. **[Ubiquitous]** Each ghost shall display a one-sentence caption in plain English including: hazard type, distance in metres or miles (whichever is shorter to display), and year of the record.
8. **[Ubiquitous]** The system shall not display more ghost slots than there are distinct hazard layer types (7 total: UST, Superfund, FUDS, well, radon, flood, cemetery).
9. **[Event-driven]** When no hazard record is found within any trigger distance, the system shall display the empty-state message and name the nearest record of each type regardless of distance.
10. **[Unwanted behaviour]** The system shall not use the words "contaminated", "toxic", "dangerous", or "unsafe" in any generated caption unless those words appear verbatim in the source record and are explicitly quoted.

---

## US-3 Ghost detail panel

**As a** user curious about a specific ghost,  
**I want to** tap it and see the full record details,  
**so that** I know exactly what the record says and what I can do next.

### Acceptance criteria

11. **[Event-driven]** When the user taps a ghost, the system shall display: the full record fields from the source dataset, the exact distance in metres, the name of the source dataset, a hyperlink to the source record or dataset, the dataset's publication or last-updated date, and a next-step suggestion.
12. **[Ubiquitous]** Every detail panel shall include a plain-English proximity disclaimer ("This record means a release was reported nearby, not that your home is affected.") in visible text, not a tooltip.
13. **[Ubiquitous]** Next-step suggestions shall be concrete and cost-aware (e.g. "Radon test kits cost about $15 at hardware stores").
14. **[Unwanted behaviour]** If a source dataset date is unavailable, the system shall display "date unknown" rather than omitting the field.

---

## US-4 Flood zone (live FEMA query)

**As a** user submitting an address,  
**I want to** know whether the address is in a FEMA Special Flood Hazard Area,  
**so that** I can factor flood risk into my decision.

### Acceptance criteria

15. **[Event-driven]** When coordinates are available, the system shall query the FEMA NFHL live API with a 3-second timeout.
16. **[Event-driven]** When the FEMA response arrives in time, the system shall display whether the address is inside a Special Flood Hazard Area (zones A\* or V\*).
17. **[Unwanted behaviour]** If the FEMA query times out or returns an error, the system shall display "Flood zone status unavailable — FEMA did not respond in time" and shall not display a default or fallback flood status.

---

## US-5 Spatial correctness by layer

**As a** developer,  
**I want to** verify that every layer triggers only within its documented distance,  
**so that** published proximity claims are accurate.

### Acceptance criteria

18. **[Ubiquitous]** The system shall trigger the leaking UST layer only for release records whose point is within 457 m (1,500 ft) of the query coordinates.
19. **[Ubiquitous]** The system shall trigger the Superfund layer only when the query point is inside a site boundary polygon or within 1,609 m (1 mile) of the site point.
20. **[Ubiquitous]** The system shall trigger the FUDS layer only when the query point is inside a Munitions Response Site polygon or within 1,609 m of the FUDS property point.
21. **[Ubiquitous]** The system shall trigger the orphaned well layer only for well records within 1,000 m of the query coordinates.
22. **[Ubiquitous]** ~~Brownfields removed — no national point dataset available.~~
23. **[Ubiquitous]** The system shall trigger the radon layer only when the query point falls inside a "high" geologic radon potential polygon (GRP == 1, the USGS "high" class with Radon Index 12+, per USGS Open-File Report 93-292).
24. **[Ubiquitous]** The system shall display the cemetery layer (non-hazard) only for GNIS cemetery records within 200 m of the query coordinates.

---

## US-6 Statistics and numbers

**As a** user reading the Methods page or any app statistic,  
**I want to** know that every number came from the actual dataset,  
**so that** I can trust the figures shown.

### Acceptance criteria

25. **[Ubiquitous]** Every numeric statistic displayed in the UI, Methods page, or README shall correspond to a key in `data/numbers.json`.
26. **[Ubiquitous]** `data/numbers.json` shall be generated exclusively by `scripts/build_numbers.py` from the live database; no statistic shall be hard-coded in HTML, JS, or documentation prose.

---

## US-7 Performance and accessibility

**As a** user on a mid-range phone,  
**I want to** see the page and results quickly even on a slow connection,  
**so that** the app is usable during a property viewing.

### Acceptance criteria

27. **[Ubiquitous]** The system shall serve a static HTML shell as the first response so that first paint occurs in under 1 s even after a cold start.
28. **[Ubiquitous]** The layout shall be fully usable at 390 px viewport width with no horizontal scrolling.
29. **[Ubiquitous]** Ghost captions and detail panel text shall pass WCAG 2.1 AA colour-contrast requirements against the light ink-on-paper theme.
