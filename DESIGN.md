# DESIGN.md — What Haunts This House

## World
An open-house flyer for a haunted house. The listing a seller prints shows the kitchen; ours shows the residents nobody mentions: each public hazard record is a ghost in a window of a drawn house, and the roster below introduces them like features on a flyer ("Meet the residents"). The yard sign is the header. The flyer's fine print carries the honesty rule: distance to a public record, never a test of the home.

Fused from: real-estate open-house flyer + yard sign (assigned), with the character-roster grammar (each resident gets a name plate, a date, one line).

## System
- Palette: flyer white #fdfcf9, ink #1c1a17, muted ink #5b564d, rule #ddd7ca, one rider colour #a63c17 (yard-sign rider and the only accent; links, focus, counts), lit window #f3cd55, dark window #2b2824. Ghosts are white with an ink outline. No gradients.
- Type: Archivo variable (self-hosted, OFL). Sign and headlines at font-stretch 68-75%, weight 800, uppercase, tight leading — the yard-sign voice. Body at 100% stretch, 400, 17px/1.45. Numbers tabular.
- Shapes: square corners on paper and sign (print), 2px ink rules, the only round things are ghosts and the attic window.
- Topology: one page. Sign (header) → address form → result flyer (house, roster, fine print). Ghost detail opens as a bottom sheet (dialog). Methods is a separate Read page with the same sign.
- States: idle (sign, form, sample places, headline number), loading (house drawn, windows dark, status line), result (lit windows with ghosts, roster; every kind always listed — faint "checked, none" line for empty kinds), quiet result (all windows dark, "Suspiciously quiet", nearest record of each kind), error (plain sentence under the field, field keeps its text), flood unknown (shuttered window marked "?").
- Flood behaviour: `/api/haunts?flood=later` seeds one background FEMA query with a 40 s limit. `/api/flood` waits up to 12 s per call and answers "pending" while the query runs. The browser asks `/api/flood` up to 4 times. If still pending after 4 calls the flood window shows the timeout message. No separate retry query is started by `/api/flood`.
- Motion: one authored moment, night falls. The house waits at dusk (warm sky, clean walls, yard sign "OPEN HOUSE"). When a result lands the sky darkens by how many live kinds were found (US-32: kinds whose cases are all closed light a faint window and bring only dusk; the whole page turns to night with the house when anything is live; a guide ghost says where to start and that window beckons) (0 stays dusk and the rider reads "ALL QUIET"; 1 night with moon, stars and a crack; 2 deeper night, cloud, missing shingles, fog; 3 bare tree, boarded door, crooked chimney; 4+ second fog bank, red moon), windows flicker on one by one, ghosts rise past their sill and settle, then the sign's rider drops with the count. About 2 seconds end to end. Sound (wind, one bell per ghost) only after the visitor turns it on. prefers-reduced-motion: final state, no motion.
- Scene: 420 x 310 drawing, edge to edge on a phone, house at (50, 10); dusk #eee6d4 to #f5ddb4, night #121621 to #2a3146.
- Responsive: designed at 390px; above 720px the flyer gets a two-column layout (house left, roster right).
