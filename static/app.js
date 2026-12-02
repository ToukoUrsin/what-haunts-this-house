"use strict";
// What Haunts This House — front end. No framework. Every statistic shown comes from /api/numbers.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// ---------------------------------------------------------------------------
// Junk name normalisation (US-10, AC 39)
// ---------------------------------------------------------------------------
const JUNK_NAMES = new Set([
  "property", "commercial property", "unknown", "no location aid",
  "in dot row", "closed-lackof recent info", "n/a", "none", ""
]);
function cleanName(raw) {
  if (raw == null || JUNK_NAMES.has(String(raw).trim().toLowerCase()))
    return "Unnamed site (the agency gave no name)";
  return raw;
}

// One window per kind of record. Positions are in the house drawing's viewBox (320 x 300).
const LAYERS = {
  superfund: { win: [137, 68, 46, 46], round: true, kind: "Superfund site", agency: "US EPA",
    rule: "inside a site boundary or within 1 mile (1.6 km) of the site",
    what: "A place on EPA's National Priorities List: sites EPA has ranked among the country's highest-priority for cleanup, funded through the federal Superfund program.",
    step: "Ask the seller or landlord whether the site's cleanup reaches this street, and read EPA's page for the site: it says what was found, how far cleanup has come and whether nearby wells were affected." },
  ust: { win: [66, 138, 40, 44], kind: "Leaking fuel tank", agency: "US EPA (state tank programs)",
    rule: "within 1,500 ft (457 m), the distance EPA's own tank map uses",
    what: "EPA's records show an underground fuel tank release was reported near this address, often at a gas station, sometimes at a business with its own tank. Most cases are cleaned up and closed; some are still open.",
    step: "Ask your state's tank program whether the case is open or closed. If the home uses a private well, ask the state program whether nearby wells were sampled as part of the investigation." },
  fuds: { win: [140, 138, 40, 44], kind: "Old military land", agency: "US Army Corps of Engineers",
    rule: "inside a munitions response area or within 1 mile (1.6 km) of the property",
    what: "The Army Corps of Engineers records this as land the military once owned or used. Some FUDS properties include areas where the Army Corps is still assessing munitions or other materials.",
    step: "Read the Army Corps record. If you ever find something that looks like munitions: don't touch it, walk away, call 911." },
  wells: { win: [214, 138, 40, 44], kind: "Orphaned oil or gas well", agency: "USGS (from state regulators)",
    rule: "within 1 km (0.6 mi)",
    what: "An oil or gas well with no owner left to plug it. Unplugged wells can leak methane or salty water.",
    step: "Look the well up on your state oil and gas regulator's map. Report a gas smell to the regulator or 911." },
  flood: { win: [74, 206, 40, 44], kind: "Flood zone", agency: "FEMA",
    rule: "inside FEMA's 1-percent-annual-chance flood area",
    what: "FEMA maps this spot inside the area with a 1-in-100 chance of flooding each year.",
    step: "Ask the seller about past flooding and get a flood insurance quote before you sign." },
  radon: { win: [206, 206, 40, 44], kind: "High radon geology", agency: "USGS",
    rule: "inside an area USGS rates as high radon potential",
    what: "USGS rates the geology under this area as high radon potential. Radon is a naturally occurring radioactive gas you can't see or smell. Only a test can say what a specific home measures.",
    step: "Test the home with a radon kit before you buy. EPA recommends testing every home." },
  cemetery: { neighbour: true, kind: "Cemetery", agency: "OpenStreetMap contributors",
    rule: "within 200 m (650 ft)",
    what: "A cemetery is nearby. Not a hazard: neighbours who keep to themselves.",
    step: "Nothing to do. Say hello on the way past." },
};
const ALIAS = { npl: "superfund", npl_boundary: "superfund", npl_polygons: "superfund", lust: "ust", fuds_mrs: "fuds", well: "wells", orphaned_wells: "wells", cemeteries: "cemetery", radon_high: "radon" };
const layerOf = (k) => ALIAS[k] || k;

// Source link labels per layer (US-8, AC 36)
const LINK_LABEL = {
  superfund: "EPA site page",
  ust: "EPA's raw data row",
  wells: "USGS raw data row",
  fuds: "USACE FUDS data",
  radon: "USGS radon report",
  flood: "FEMA flood map",
};

function dist(m) {
  if (m == null) return "";
  if (m <= 1) return "the address is inside the mapped area";
  const ft = m * 3.28084;
  // Feet up to half a mile, so a tank at 1,480 ft never reads "0.3 mi" against a 1,500 ft rule.
  if (ft < 2640) return Math.max(10, Math.round(ft / 10) * 10).toLocaleString("en-US") + " ft (" + Math.round(m) + " m) away";
  // Two decimals under 2 miles, so a record just past the 1-mile rule never reads "1.0 mi".
  const mi = m / 1609.344;
  return mi.toFixed(mi < 2 ? 2 : 1) + " mi (" + (m / 1000).toFixed(1) + " km) away";
}
// EPA's substance field can read "Unknown,Unknown": keep each real value once, drop the unknowns.
function cleanSubstance(s) {
  const seen = new Set();
  for (const part of String(s || "").split(/[,;]/)) {
    const p = part.trim();
    // One- or two-letter values are agency codes with no published key, so they are left out.
    if (p && p.length > 2 && !/^(unknown|unkown|other|none|n\/a)$/i.test(p)) seen.add(p);
  }
  return [...seen].join(", ");
}
function year(s) { const m = String(s ?? "").match(/(1[89]|20)\d\d/); return m ? m[0] : ""; }

// Accepts the API record shape and groups records by kind.
function group(data) {
  const out = {};
  for (const h of data.haunts || []) {
    const k = layerOf(h.layer);
    if (!LAYERS[k]) continue;
    const recs = h.records ? h.records : [h];
    (out[k] ||= []).push(...recs.map((r) => ({ ...(r.record || {}), ...r, record: undefined })));
  }
  // Nearest first, except open tank cases, which always come before closed ones (US-19, AC 55).
  // A tank case whose map point is in doubt (EPA's town is not the town around the point) goes after the others of its kind.
  for (const k in out) out[k].sort((a, b) => (k === "ust" ? (b.open ? 1 : 0) - (a.open ? 1 : 0) || (a.place_doubt ? 1 : 0) - (b.place_doubt ? 1 : 0) : 0) || (a.distance_m ?? 0) - (b.distance_m ?? 0));
  return out;
}

// --- rendering -------------------------------------------------------------
const flyer = $("#flyer"), windows = $("#windows"), proof = $("#proof");

// The drawing is 420 x 310; the house sits at (50, 10) inside it, so window boxes (in house units) shift by that.
const VB = { w: 420, h: 310, ox: 50, oy: 10 };
const house = $("#house");

// Night falls with the number of kinds that are still live (an open case, a listed site, a flood zone, radon
// geology): n1..n4 are cumulative (see style.css). Kinds whose cases are all closed light a faint window but
// bring only dusk, so an address haunted by old, closed cases never gets the darkest scene (US-32).
// The whole page takes on the night with the house: body.night when anything is live, body.dusk when only old ghosts.
function setScene(state, live, lit) {
  house.classList.remove("loading-sky", "done", "n0", "n1", "n2", "n3", "n4", "dusk");
  if (state === "loading") house.classList.add("loading-sky");
  if (state === "idle") setPage("");
  if (state !== "done") return;
  house.classList.add("done");
  if (live === 0) house.classList.add(lit > 0 ? "dusk" : "n0");
  for (let k = 1; k <= Math.min(live, 4); k++) house.classList.add("n" + k);
  setPage(live > 0 ? "night" : lit > 0 ? "dusk" : "");
  $("#rider-text").textContent = lit === 0 ? "ALL QUIET" : lit === 1 ? "1 KIND NEARBY" : lit + " KINDS NEARBY";
  house.style.setProperty("--rider-at", 1500 + lit * 140 + "ms");
}
function setPage(mode) {
  document.body.classList.toggle("night", mode === "night");
  document.body.classList.toggle("dusk", mode === "dusk");
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = mode === "night" ? "#10131b" : mode === "dusk" ? "#ece4d4" : "#fdfcf9";
}

function drawWindows(groups, flood, state) {
  windows.innerHTML = "";
  let i = 0, live = 0;
  for (const [k, L] of Object.entries(LAYERS)) {
    if (!L.win) continue;
    const [x, y, w, h] = L.win;
    const recs = groups[k] || [];
    const pending = k === "flood" && flood && flood.status === "pending";
    const unknown = k === "flood" && flood && !pending && !["inside_sfha", "outside_sfha"].includes(flood.status);
    const lit = recs.length > 0;
    const quietCase = lit && isQuiet(k, recs);
    const b = document.createElement(lit || unknown ? "button" : "span");
    if (lit && !quietCase) live++;
    b.dataset.kind = k;
    b.className = "win" + (L.round ? " round" : "") + (lit ? " lit" : "") + (quietCase ? " faded" : "") + (unknown && !lit ? " unknown" : "") + (pending ? " pending" : "");
    b.style.cssText = `left:${((x + VB.ox) / VB.w) * 100}%;top:${((y + VB.oy) / VB.h) * 100}%;width:${(w / VB.w) * 100}%;height:${(h / VB.h) * 100}%;--i:${lit ? i++ : 0}`;
    if (lit) {
      b.type = "button";
      b.setAttribute("aria-label", `${L.kind}: ${recs.length} record${recs.length > 1 ? "s" : ""}${quietCase ? ", all closed" : ""}. Open details`);
      b.innerHTML = '<svg class="ghost" viewBox="0 0 40 48" aria-hidden="true"><use href="#ghost"/></svg>' + (recs.length > 1 ? `<span class="n">${recs.length > 99 ? "99+" : recs.length}</span>` : "");
      b.onclick = () => openSheet(k, recs);
    } else if (unknown) {
      b.type = "button";
      b.textContent = "?";
      b.setAttribute("aria-label", "Flood zone: FEMA's map did not answer. Open details");
      b.onclick = () => openSheet("flood", [], true);
    } else if (pending) {
      b.setAttribute("role", "img");
      b.setAttribute("aria-label", "Flood zone: still asking FEMA's map");
      b.innerHTML = '<span class="dots" aria-hidden="true">…</span>';
    } else if (state === "done") {
      b.setAttribute("role", "img");
      b.setAttribute("aria-label", `${L.kind}: no record within our distance`);
    } else {
      b.setAttribute("aria-hidden", "true");
    }
    if (state === "loading") b.tabIndex = -1;
    windows.append(b);
  }
  setScene(state, live, i);
  return i;
}

// --- sound (off unless the visitor turns it on; made in the browser, no files) ----
const soundBtn = $("#sound");
let soundOn = false, audio = null;
try { soundOn = localStorage.getItem("haunt-sound") === "1"; } catch (e) {}
soundBtn.setAttribute("aria-pressed", String(soundOn));
function ctx() {
  const AC = window.AudioContext || window.webkitAudioContext;
  if (!AC) return null;
  audio ||= new AC();
  if (audio.state === "suspended") audio.resume();
  return audio;
}
function bell(c, t, f, vol) {
  const g = c.createGain(), g2 = c.createGain(), o = c.createOscillator(), o2 = c.createOscillator();
  o.frequency.value = f; o2.frequency.value = f * 2.76; g2.gain.value = 0.25;
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(vol, t + 0.015); g.gain.exponentialRampToValueAtTime(0.0001, t + 2.2);
  o.connect(g); o2.connect(g2).connect(g); g.connect(c.destination);
  o.start(t); o2.start(t); o.stop(t + 2.3); o2.stop(t + 2.3);
}
function wind(c, t, peak) {
  const len = c.sampleRate * 4, buf = c.createBuffer(1, len, c.sampleRate), d = buf.getChannelData(0);
  for (let j = 0; j < len; j++) d[j] = Math.random() * 2 - 1;
  const src = c.createBufferSource(), bp = c.createBiquadFilter(), g = c.createGain();
  src.buffer = buf; bp.type = "bandpass"; bp.Q.value = 0.9;
  bp.frequency.setValueAtTime(260, t); bp.frequency.linearRampToValueAtTime(620, t + 1.6); bp.frequency.linearRampToValueAtTime(300, t + 3.8);
  g.gain.setValueAtTime(0.0001, t); g.gain.linearRampToValueAtTime(peak, t + 1.3); g.gain.exponentialRampToValueAtTime(0.0001, t + 3.9);
  src.connect(bp).connect(g).connect(c.destination); src.start(t); src.stop(t + 4);
}
// Wind as night falls, then one low bell per ghost as it rises (same timing as the CSS); one high chime when all is quiet.
function playReveal(n) {
  if (!soundOn) return;
  const c = ctx(); if (!c) return;
  const t0 = c.currentTime + 0.05;
  if (n === 0) { bell(c, t0 + 0.6, 1046.5, 0.05); return; }
  wind(c, t0, 0.05 + 0.01 * n);
  const notes = [440, 392, 329.6, 293.7, 261.6, 220];
  for (let j = 0; j < n; j++) bell(c, t0 + (j * 140 + 960) / 1000, notes[j % notes.length], 0.08);
}
soundBtn.addEventListener("click", () => {
  soundOn = !soundOn;
  soundBtn.setAttribute("aria-pressed", String(soundOn));
  try { localStorage.setItem("haunt-sound", soundOn ? "1" : "0"); } catch (e) {}
  if (soundOn) { const c = ctx(); if (c) bell(c, c.currentTime + 0.05, 659.3, 0.05); }
});

// EPA's tank status in plain words ("Unkown" is EPA's own spelling).
function tankStatus(r) {
  if (r.open) return "Open case";
  if (/no further action/i.test(r.status || "")) return "Closed: no further action";
  return "Status unknown";
}

// FUDS status in plain words (US-11, AC 40; US-20, AC 57)
function fudsStatus(r) {
  const s = r.status || "";
  if (/properties without projects/i.test(s)) return "No cleanup project needed (USACE)";
  if (/all projects at site closeout/i.test(s)) return "All cleanup projects finished (USACE)";
  if (/properties with projects/i.test(s)) return "Cleanup project open or planned (USACE)";
  return s;
}

// A faint ghost: every leaking-tank case is closed, every Superfund site was deleted,
// or every FUDS record has no active cleanup project (US-11, AC 41; US-20, AC 58).
function isQuiet(k, recs) {
  if (k === "ust") return !recs.some((r) => r.open);
  if (k === "superfund") return recs.every((r) => /deleted/i.test(r.status || ""));
  if (k === "fuds") return recs.every((r) =>
    /properties without projects/i.test(r.status || "") ||
    /all projects at site closeout/i.test(r.status || "")
  );
  return false;
}

// Group UST records by facility: same name is one row, wherever EPA put its points (US-22, AC 61; US-32).
// Records keep their order, so a facility's row sits where its first (open or nearest) case sits.
const facility = (r) => String(r.name || "").trim().toLowerCase().replace(/[.,]+$/, "");
function groupUst(recs) {
  const groups = [];
  for (const r of recs) {
    const existing = JUNK_NAMES.has(facility(r)) ? null : groups.find((g) => facility(g[0]) === facility(r));
    if (existing) existing.push(r);
    else groups.push([r]);
  }
  return groups;
}
// Map points of one facility's cases: distances more than 10 m apart count as separate points.
function pointCount(grp) {
  const ds = [];
  for (const r of grp) if (!ds.some((d) => Math.abs(d - (r.distance_m || 0)) <= 10)) ds.push(r.distance_m || 0);
  return ds.length;
}
const sharedNote = (r) => r.shared_point > 0
  ? "EPA put " + (r.shared_point === 1 ? "another facility" : r.shared_point + " other facilities") + " on the same map point, so its real place may be elsewhere"
  : "";

function residentItem(k, recs) {
  const L = LAYERS[k];
  // For UST: find the nearest open case; if one exists, lead with it (US-19, AC 56).
  let displayRecs = recs;
  let openCount = 0;
  if (k === "ust") {
    const openRecs = recs.filter((r) => r.open);
    openCount = openRecs.length;
    displayRecs = openCount > 0 ? openRecs : recs;
  }
  const r = displayRecs[0];
  const name = k === "flood" ? "FEMA zone " + (r.zone || "") : k === "radon" ? (cleanName(r.name || r.area_name) || "High radon potential area") : cleanName(r.name || r.label) || L.kind;
  const bits = [];
  if (k === "ust") {
    bits.push(tankStatus(r));
    // "2 of 18 cases open": the open count leads, so a closed nearest record never hides an open one (US-19, AC 56).
    if (openCount > 0 && recs.length > 1) bits.push(openCount + " of " + recs.length + " cases open");
  } else if (k === "fuds" && r.status) {
    bits.push(fudsStatus(r));
  }
  if (k === "superfund" && /deleted/i.test(r.status || "")) bits.push("Taken off the list");
  if (k !== "ust" && k !== "fuds" && year(r.reported)) bits.push((k === "superfund" ? "Listed " : "Since ") + year(r.reported));
  if (k !== "radon" && k !== "flood") bits.push(dist(r.distance_m));
  if (r.place_doubt || r.shared_point > 0) bits.push("map point may be off");
  const places = k === "ust" ? groupUst(recs).length : 1;
  if (k === "ust" && openCount === 0 && recs.length > 1) bits.push(recs.length + " cases" + (places > 1 ? " at " + places + " facilities" : "") + ", all closed");
  else if (k !== "ust" && recs.length > 1) bits.push("+" + (recs.length - 1) + " more");
  const li = document.createElement("li");
  li.className = "resident" + (isQuiet(k, recs) ? " faded" : "");
  li.innerHTML = `<button type="button"><svg viewBox="0 0 40 48" aria-hidden="true"><use href="#ghost"/></svg><span><span class="kind">${esc(L.kind)}</span><span class="plate">${esc(name)}</span><span class="meta">${esc(bits.join(" · "))}</span></span><span class="more" aria-hidden="true">›</span></button>`;
  li.querySelector("button").onclick = () => openSheet(k, recs);
  return li;
}

let shown = null;

// The guide: one ghost that says where to start, in plain words, and points at that window (US-32).
// Order: the most serious live record first; old closed cases and a quiet house get their own lines.
function guideFor(groups, flood) {
  const g = (k) => groups[k] || [];
  const sf = g("superfund").filter((r) => !/deleted/i.test(r.status || ""));
  const inside = sf.find((r) => (r.distance_m ?? 1e9) <= 1);
  if (inside) return { k: "superfund", text: "You are inside the mapped boundary of " + cleanName(inside.name) + ", a Superfund site. Start here: ask the seller what its cleanup covers on this street." };
  const open = g("ust").filter((r) => r.open);
  if (open.length) return { k: "ust", text: "Start with the open case: a leaking fuel tank at " + cleanName(open[0].name) + ", " + dist(open[0].distance_m) + (open.length > 1 ? " (" + open.length + " open cases nearby)" : "") + ". Ask the state tank program whether the cleanup is finished and what it found." };
  if (sf.length) return { k: "superfund", text: "Start with " + cleanName(sf[0].name) + ", a Superfund site " + dist(sf[0].distance_m) + ". EPA's page says how far its cleanup has come." };
  if (g("flood").length) return { k: "flood", text: "FEMA maps this address in flood zone " + (g("flood")[0].zone || "") + ", its high-risk area. Get a flood insurance quote before you sign: lenders usually require it there." };
  const fudsOpen = g("fuds").filter((r) => /properties with projects/i.test(r.status || ""));
  if (fudsOpen.length) return { k: "fuds", text: "Old military land with a cleanup project open or planned: " + cleanName(fudsOpen[0].name) + ", " + dist(fudsOpen[0].distance_m) + ". The Army Corps record says what they are looking for." };
  if (g("wells").length) return { k: "wells", text: "An orphaned oil or gas well " + dist(g("wells")[0].distance_m) + ", with no owner left to plug it. Look it up on your state regulator's map." };
  if (g("radon").length) return { k: "radon", text: "The ground here is rated high radon. Only a test says what this home has: a radon kit before you buy." };
  const pending = flood && flood.status === "pending";
  const faded = Object.keys(groups).filter((k) => !LAYERS[k].neighbour);
  if (faded.length) return { k: faded[0], text: "Only old ghosts here: every case nearby is closed or needs no cleanup. Closed is not the same as never there, so ask the seller what was found." + (pending ? " Still asking FEMA about flooding." : "") };
  if (pending) return { k: null, text: "Nothing so far. Still asking FEMA's map about flooding, so don't leave yet." };
  return { k: null, text: "Nobody home. No hazard record within our distances. Suspiciously quiet, but we'll take it." };
}
function showGuide(groups, flood) {
  const el = $("#guide"), gd = guideFor(groups, flood);
  el.hidden = false;
  el.querySelector(".guide-text").textContent = gd.text;
  el.classList.toggle("go", Boolean(gd.k));
  el.onclick = gd.k ? () => openSheet(gd.k, groups[gd.k] || []) : null;
  el.disabled = !gd.k;
  document.querySelectorAll("#windows .win.beckon").forEach((w) => w.classList.remove("beckon"));
  const w = gd.k && document.querySelector('#windows .win[data-kind="' + gd.k + '"]');
  if (w) w.classList.add("beckon");
}

// Human-readable "checked, none" labels for each kind (US-21, AC 59-60)
const CHECKED_CLEAR = {
  ust:       "Leaking fuel tank: checked, none within 1,500 ft",
  superfund: "Superfund site: checked, none within 1 mile",
  fuds:      "Old military land: checked, none within 1 mile",
  wells:     "Orphaned well: checked, none within 1 km",
  radon:     "High radon geology: not in a high radon area",
  flood:     null,  // derived from flood.status
};

function floodCheckedClear(flood) {
  const fs = flood && flood.status;
  if (fs === "outside_sfha") return "Flood zone: checked, outside FEMA's high-risk area" + (flood.zone ? " (zone " + flood.zone + ")" : "");
  if (fs === "inside_sfha") return "Flood zone: inside FEMA's high-risk area";
  if (fs === "pending") return "Flood zone: still asking FEMA's map";
  return "Flood zone: FEMA's map did not answer";
}
function render(data, where, keepMotion) {
  shown = { data, where };
  if (keepMotion) flyer.classList.remove("rise");
  const groups = group(data);
  if (data.flood && data.flood.status === "inside_sfha") groups.flood = [{ zone: data.flood.zone, source_url: data.flood.source_url, distance_m: 0 }];
  const kinds = Object.keys(groups).filter((k) => !LAYERS[k].neighbour);
  flyer.hidden = false;
  flyer.classList.remove("loading", "idle");
  $("#where").textContent = where;
  const n = kinds.length;
  $("#count").textContent = n === 0 ? (data.flood && data.flood.status === "pending" ? "No hazard records within our distances so far. Still asking FEMA's flood map." : "No hazard records within our distances.") : `${n} kind${n > 1 ? "s" : ""} of public record nearby. Tap a window or a name.`;
  if (data.query && data.query.geocoder === "osm") $("#count").insertAdjacentHTML("afterbegin", '<span class="credit">Address located with OpenStreetMap (© OpenStreetMap contributors)</span>');
  if (data.query && data.query.state_guessed) $("#count").insertAdjacentHTML("afterbegin", '<span class="credit">No state given, so this is the first match. Add the state if it is the wrong town.</span>');
  const litN = drawWindows(groups, data.flood, "done");
  if (!keepMotion) playReveal(litN);
  $("#fence").style.display = groups.cemetery ? "" : "none";
  $("#ghost-key").hidden = !document.querySelector("#windows .win.faded");
  showGuide(groups, data.flood);
  flyer.after(proof);
  const list = $("#residents");
  list.innerHTML = "";
  for (const k of Object.keys(LAYERS)) {
    if (LAYERS[k].neighbour) continue;
    if (groups[k]) {
      list.append(residentItem(k, groups[k]));
    } else if (n > 0) {  // with nothing found, the "Quiet here" block lists the nearest of each kind instead
      // Checked-and-clear line for kinds with no record within trigger distance (US-21, AC 59-60)
      let clearText = null;
      if (k === "flood") {
        clearText = floodCheckedClear(data.flood);
      } else {
        clearText = CHECKED_CLEAR[k];
      }
      if (clearText) {
        const li = document.createElement("li");
        const cut = clearText.indexOf(": ");
        li.className = "resident checked-clear";
        li.innerHTML = `<span class="kind">${esc(clearText.slice(0, cut))}</span><span class="meta">${esc(clearText.slice(cut + 2))}</span>`;
        list.append(li);
      }
    }
  }
  $("#roster-title").hidden = n === 0;
  const quiet = $("#quiet");
  quiet.hidden = n !== 0;
  const floodPending = data.flood && data.flood.status === "pending";
  $(".quiet-line").textContent = floodPending ? "Quiet so far. Still asking FEMA's flood map." : "Quiet here.";
  if (n === 0) {
    const near = $("#nearest");
    near.innerHTML = "";
    // Point layers: nearest record or "none within 25 km"
    const pointKeys = ["ust", "superfund", "fuds", "wells"];
    const pointLabels = { ust: LAYERS.ust.kind, superfund: LAYERS.superfund.kind, fuds: LAYERS.fuds.kind, wells: LAYERS.wells.kind };
    for (const k of pointKeys) {
      const v = (data.nearest || {})[k];
      const li = document.createElement("li");
      if (v) {
        li.innerHTML = `<span>${esc(pointLabels[k])}</span><span>${esc(cleanName(v.name))}, ${esc(dist(v.distance_m))}</span>`;
      } else {
        li.innerHTML = `<span>${esc(pointLabels[k])}</span><span>none within 25 km (16 mi)</span>`;
      }
      near.append(li);
    }
    // Radon: always "not in a high radon area" in empty state
    const radonLi = document.createElement("li");
    radonLi.innerHTML = `<span>${esc(LAYERS.radon.kind)}</span><span>not in a high radon area</span>`;
    near.append(radonLi);
    // Flood: derive from flood.status
    const floodLi = document.createElement("li");
    const fs = data.flood && data.flood.status;
    let floodText = fs === "pending" ? "still asking FEMA's map" : "FEMA's map did not answer";
    if (fs === "outside_sfha") floodText = "outside FEMA's high-risk area" + (data.flood.zone ? " (zone " + data.flood.zone + ")" : "");
    else if (fs === "inside_sfha") floodText = "inside FEMA's high-risk area";
    floodLi.innerHTML = `<span>${esc(LAYERS.flood.kind)}</span><span>${esc(floodText)}</span>`;
    near.append(floodLi);
  }
  const nb = $("#neighbours");
  nb.innerHTML = "";
  if (groups.cemetery) {
    const c = groups.cemetery[0];
    const li = document.createElement("li");
    li.innerHTML = `<strong>Quiet neighbours:</strong> ${esc(c.name || "a cemetery")}, ${esc(dist(c.distance_m))}. Not a hazard.`;
    nb.append(li);
  }
  if (keepMotion) return;
  flyer.classList.remove("rise");
  void flyer.offsetWidth;
  flyer.classList.add("rise");
}

// Flood maps can take several seconds; ask separately and fill the window in when they answer.
async function askFlood(lat, lon, ctl) {
  let f = { status: "error", zone: null, source_url: "" };
  // The server waits up to 12 s per call and answers "pending" while FEMA's map is still working; ask up to 4 times.
  for (let tries = 0; tries < 4; tries++) {
    try {
      const res = await fetch("/api/flood?" + new URLSearchParams({ lat, lon }), { signal: ctl.signal });
      f = res.ok ? await res.json() : { status: "error", zone: null, source_url: "" };
    } catch (e) { if (e.name === "AbortError") return; f = { status: "error", zone: null, source_url: "" }; }
    if (f.status !== "pending" || ctl.signal.aborted) break;
  }
  if (f.status === "pending") f = { status: "timeout", zone: null, source_url: "" };
  if (ctl.signal.aborted || !shown) return;
  shown.data.flood = f;
  render(shown.data, shown.where, true);
}

function openSheet(k, recs, floodUnknown) {
  const L = LAYERS[k];
  let html = `<h2 id="sheet-title">${esc(L.kind)}</h2>`;
  if (floodUnknown) {
    html += `<p class="what">FEMA's flood map did not answer in time, so we can't say whether this address falls inside a flood zone. That silence is not the same as "outside."</p><div class="step"><b>What to do</b>Look the address up on FEMA's Flood Map Service Center to get the flood zone status directly.</div><p class="src"><a href="https://msc.fema.gov/portal/search" target="_blank" rel="noopener">FEMA flood map</a></p>`;
  } else {
    html += `<p class="what">${esc(L.what)}</p><p class="what"><b>Shown when:</b> ${esc(L.rule)}.</p><ul class="records">`;
    // Same facility, same place: one row with the number of cases and every source link (US-22, AC 61).
    const rows = k === "ust" ? groupUst(recs) : recs.map((r) => [r]);
    rows.forEach((grp, gi) => {
      if (gi === 12) html += `</ul><details class="more"><summary>Show ${rows.length - 12} more within the same distance</summary><ul class="records">`;
      const r = grp[0];
      const name = k === "flood" ? "FEMA zone " + (r.zone || "") : k === "radon" ? (cleanName(r.name || r.area_name) || "High radon potential area") : cleanName(r.name) || L.kind;
      const bits = [];
      if (k !== "radon" && k !== "flood") bits.push(dist(r.distance_m));
      if (k === "ust") bits.push(tankStatus(r));
      if (grp.length > 1) bits.push(grp.length + " cases" + (pointCount(grp) > 1 ? " at " + pointCount(grp) + " map points, nearest shown" : ""));
      if (k === "fuds" && r.status) bits.push(fudsStatus(r));
      else if (k !== "ust" && r.status) bits.push(r.status);
      if (cleanSubstance(r.substance)) bits.push(cleanSubstance(r.substance));
      if (r.place_doubt) bits.push("EPA lists it in " + r.place_doubt + ", but its point sits among records from other towns, so it may be off");
      if (sharedNote(r)) bits.push(sharedNote(r));
      if (year(r.reported)) bits.push((k === "ust" ? "reported " : k === "superfund" ? "listed " : "since ") + year(r.reported));
      const dateLabel = r.dataset_date ? "Data fetched " + r.dataset_date : k === "flood" ? "Asked live from FEMA's flood map" : "";
      const linkLabel = LINK_LABEL[k] || "Official record";
      const links = grp.map((x, i) => {
        const url = x.source_url || x.url;
        return url ? `<a href="${esc(url)}" target="_blank" rel="noopener">${esc(linkLabel + (grp.length > 1 ? " " + (i + 1) : ""))}</a>` : "";
      }).join(" ");
      html += `<li><span class="plate">${esc(name)}</span><span class="meta">${esc(bits.join(" · "))}</span>${dateLabel ? `<span class="meta date-fetched">${esc(dateLabel)}</span>` : ""}${links}</li>`;
    });
    html += rows.length > 12 ? "</ul></details>" : "</ul>";
    html += `<div class="step"><b>What to do</b>${esc(L.step)}</div><p class="src">Source: ${esc(L.agency)}. This record places a public data point near this address; it is not a test of the home. <a href="/methods">Method</a></p>`;
  }
  $("#sheet-body").innerHTML = html;
  const d = $("#sheet");
  if (!d.open) d.showModal();
}
$("#sheet").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });

// --- lookup ----------------------------------------------------------------
const form = $("#ask"), input = $("#addr"), go = $("#go"), err = $("#err");
let inflight = null, lastCtl = null;

function setBusy(on) {
  // Keep button enabled so a new submit can abort the running lookup (US-13, AC 43)
  go.textContent = on ? "Checking" : "Check";
  flyer.setAttribute("aria-busy", on ? "true" : "false");
}
function showError(msg) { err.textContent = msg; err.hidden = !msg; }

const MESSAGES = {
  address_not_found: "No house answers at that address. Try street, city and state, like 350 5th Ave, New York, NY.",
  address_incomplete: "Ghosts need a door to knock on: type a house number, street and city, like 350 5th Ave, New York, NY.",
  geocoder_unavailable: "The US Census address service isn't answering right now. Try again in a minute, or open one of the sample places below.",
  coordinates_outside_supported_range: "That location is outside the United States. We only hold US public records.",
  network: "We couldn't reach the server. Check your connection and try again.",
  outside_us: "Our ghosts only haunt the United States: we hold US public records, so try a US street address.",
};

async function lookup(params, where, push) {
  // A new search that cancels one still running replaces its history entry, so Back skips the abandoned address.
  if (inflight) inflight.abort();
  if (lastCtl) lastCtl.abort();
  const ctl = (inflight = lastCtl = new AbortController());
  showError("");
  setBusy(true);
  flyer.hidden = false;
  flyer.classList.remove("idle");
  flyer.classList.add("loading");
  flyer.classList.remove("rise");
  $("#where").textContent = where;
  $("#count").textContent = "Checking public records…";
  drawWindows({}, null, "loading");
  $("#residents").innerHTML = ""; $("#neighbours").innerHTML = ""; $("#quiet").hidden = true; $("#fence").style.display = "none";
  $("#ghost-key").hidden = true;
  $("#guide").hidden = true;
  flyer.after(proof);
  if ((push || innerWidth < 720) && flyer.getBoundingClientRect().top > innerHeight * 0.55)
    flyer.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  try {
    const res = await fetch("/api/haunts?" + new URLSearchParams({ ...params, flood: "later" }), { signal: ctl.signal });
    const data = await res.json().catch(() => ({ error: "internal_error" }));
    if (!res.ok || data.error) throw Object.assign(new Error(data.error || "internal_error"), { slug: String(data.error || "").replace(/\s+/g, "_") });
    const used = data.query && (data.query.address_used || data.query.matched_address);
    // Only a search that found a house gets a history entry, so Back never walks through error states.
    if (push) history.pushState(params, "", "?" + new URLSearchParams(params));
    render(data, params.label || used || where);
    // Bring the house into view once it is drawn when any of it is below the fold (a shared link or reload starts at the top).
    const hb = $("#house").getBoundingClientRect();
    if (hb.bottom > innerHeight || hb.top < 0) flyer.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    if (data.flood && data.flood.status === "pending" && data.query) askFlood(data.query.lat, data.query.lon, ctl);
  } catch (e) {
    if (e.name === "AbortError") return;
    showIdle();
    form.scrollIntoView({ block: "start" });
    showError(MESSAGES[e.slug] || (e instanceof TypeError ? MESSAGES.network : "Something went wrong on our end. Try again, or open one of the sample places below."));
    input.focus();
  } finally {
    if (inflight === ctl) { inflight = null; setBusy(false); }
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = input.value.trim();
  if (!q) { showError("The house is waiting. Type a US street address first."); input.focus(); return; }
  if (q.length > 200) { showError("That's too long for an address."); return; }
  // Clear any highlighted sample chip (US-25, AC 65)
  document.querySelectorAll("#sample-list button.active").forEach((b) => b.classList.remove("active"));
  lookup({ address: q }, q, true);
});

function fromUrl() {
  const p = Object.fromEntries(new URLSearchParams(location.search));
  if (p.address) { input.value = p.address; lookup({ address: p.address }, p.address, false); }
  else if (p.lat && p.lon) {
    const label = safeLabel(p.label, p.lat, p.lon);
    const params = { lat: p.lat, lon: p.lon, ...(label ? { label } : {}) };
    lookup(params, label || "Pinned spot", false);
  }
  else { if (inflight) inflight.abort(); if (lastCtl) lastCtl.abort(); shown = null; showError(""); input.value = ""; showIdle(); }
}

function showIdle() {
  flyer.hidden = false;
  flyer.classList.remove("loading", "rise");
  flyer.classList.add("idle");
  $("#where").textContent = ""; $("#count").textContent = "";
  drawWindows({}, null, "idle");
  $("#fence").style.display = "none";
  $("#ghost-key").hidden = true;
  $("#guide").hidden = true;
  document.querySelectorAll("#sample-list button.active").forEach((b) => b.classList.remove("active"));
  $("#rider-text").textContent = "";
  $("#key").before(proof);
}
window.addEventListener("popstate", fromUrl);

// --- landing data ------------------------------------------------------------
let _sampleLabels = new Set();

const samplesReady = fetch("/static/samples.json").then((r) => r.json()).then((list) => {
  _sampleLabels = new Set(list.map((s) => s.label));
  const ul = $("#sample-list");
  for (const s of list) {
    const li = document.createElement("li"), b = document.createElement("button");
    b.type = "button"; b.textContent = s.label;
    b.onclick = () => {
      document.querySelectorAll("#sample-list button.active").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      input.value = "";
      lookup({ lat: s.lat, lon: s.lon, label: s.label }, s.label, true);
    };
    li.append(b); ul.append(li);
  }
  $("#samples").hidden = !list.length;
}).catch(() => {});

// Validate a ?label= param: only known sample labels pass through (US-14, AC 44).
function safeLabel(label, lat, lon) {
  if (!label) return null;
  if (_sampleLabels.has(label)) return label;
  const la = parseFloat(lat).toFixed(4);
  const lo = parseFloat(lon).toFixed(4);
  return `Pinned spot, ${la}, ${lo}`;
}

fetch("/api/numbers").then((r) => (r.ok ? r.json() : null)).then((n) => {
  if (!n || !n.headline) return;
  const p = $("#proof");
  p.innerHTML = `<strong>${esc(n.headline.value)}</strong>${esc(n.headline.sentence)} <a href="/methods">How we counted</a>`;
  p.hidden = false;
}).catch(() => {});

// A shared link's label is checked against the sample list, so wait for it (a small static file).
samplesReady.finally(fromUrl);
