"use strict";
// What Haunts This House — front end. No framework. Every statistic shown comes from /api/numbers.

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// One window per kind of record. Positions are in the house drawing's viewBox (320 x 300).
const LAYERS = {
  superfund: { win: [142, 74, 36, 36], round: true, kind: "Superfund site", agency: "US EPA",
    rule: "inside a site boundary or within 1 mile (1.6 km) of the site",
    what: "A place on EPA's National Priorities List: the country's most serious hazardous waste sites, under federal cleanup.",
    step: "Read EPA's page for the site: it says what was found, how far cleanup has come and whether nearby wells were affected." },
  ust: { win: [66, 138, 40, 44], kind: "Leaking fuel tank", agency: "US EPA (state tank programs)",
    rule: "within 1,500 ft (457 m), the distance EPA's own tank map uses",
    what: "An underground fuel tank, usually at a gas station, leaked here. Most cases are cleaned up and closed; some are still open.",
    step: "Ask your state's tank program whether the case is closed. If the home uses a private well, test the water." },
  fuds: { win: [140, 138, 40, 44], kind: "Old military land", agency: "US Army Corps of Engineers",
    rule: "inside a munitions response area or within 1 mile (1.6 km) of the property",
    what: "Land the military once owned or used. Some of these sites still hold old munitions or chemicals in the ground.",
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
    what: "The rock under this area tends to release radon, a radioactive gas you can't see or smell. Many homes here are fine. A test is the only way to know.",
    step: "Test the home with a radon kit before you buy. EPA recommends testing every home." },
  cemetery: { neighbour: true, kind: "Cemetery", agency: "USGS place names",
    rule: "within 200 m (650 ft)",
    what: "A cemetery is nearby. Not a hazard: neighbours who keep to themselves.",
    step: "Nothing to do. Say hello on the way past." },
};
const ALIAS = { npl: "superfund", npl_boundary: "superfund", npl_polygons: "superfund", lust: "ust", fuds_mrs: "fuds", well: "wells", orphaned_wells: "wells", cemeteries: "cemetery", radon_high: "radon" };
const layerOf = (k) => ALIAS[k] || k;

function dist(m) {
  if (m == null) return "";
  if (m <= 1) return "the address is inside the mapped area";
  const ft = m * 3.28084;
  if (ft < 1000) return Math.max(10, Math.round(ft / 10) * 10).toLocaleString("en-US") + " ft (" + Math.round(m) + " m) away";
  return (m / 1609.344).toFixed(1) + " mi (" + (m / 1000).toFixed(1) + " km) away";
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
  for (const k in out) out[k].sort((a, b) => (a.distance_m ?? 0) - (b.distance_m ?? 0));
  return out;
}

// --- rendering -------------------------------------------------------------
const flyer = $("#flyer"), windows = $("#windows");

function drawWindows(groups, flood, state) {
  windows.innerHTML = "";
  let i = 0;
  for (const [k, L] of Object.entries(LAYERS)) {
    if (!L.win) continue;
    const [x, y, w, h] = L.win;
    const recs = groups[k] || [];
    const unknown = k === "flood" && flood && !["inside_sfha", "outside_sfha"].includes(flood.status);
    const lit = recs.length > 0;
    const b = document.createElement(lit || unknown ? "button" : "span");
    b.className = "win" + (L.round ? " round" : "") + (lit ? " lit" : "") + (unknown && !lit ? " unknown" : "");
    b.style.cssText = `left:${(x / 320) * 100}%;top:${(y / 300) * 100}%;width:${(w / 320) * 100}%;height:${(h / 300) * 100}%;--i:${lit ? i++ : 0}`;
    if (lit) {
      b.type = "button";
      b.setAttribute("aria-label", `${L.kind}: ${recs.length} record${recs.length > 1 ? "s" : ""}. Open details`);
      b.innerHTML = '<svg class="ghost" viewBox="0 0 40 48" aria-hidden="true"><use href="#ghost"/></svg>' + (recs.length > 1 ? `<span class="n">${recs.length > 99 ? "99+" : recs.length}</span>` : "");
      b.onclick = () => openSheet(k, recs);
    } else if (unknown) {
      b.type = "button";
      b.textContent = "?";
      b.setAttribute("aria-label", "Flood zone: FEMA's map did not answer. Open details");
      b.onclick = () => openSheet("flood", [], true);
    } else {
      b.setAttribute("role", "img");
      b.setAttribute("aria-label", `${L.kind}: no record within our distance`);
    }
    if (state === "loading") b.tabIndex = -1;
    windows.append(b);
  }
}

function residentItem(k, recs) {
  const L = LAYERS[k], r = recs[0];
  const name = k === "flood" ? "FEMA zone " + (r.zone || "") : k === "radon" ? (r.name || r.area_name || "High radon potential area") : (r.name || r.label || L.kind);
  const bits = [];
  if (year(r.reported)) bits.push((k === "ust" ? "Reported " : "Since ") + year(r.reported));
  if (k !== "radon" && k !== "flood") bits.push(dist(r.distance_m));
  if (recs.length > 1) bits.push("+" + (recs.length - 1) + " more");
  const li = document.createElement("li");
  li.className = "resident";
  li.innerHTML = `<button type="button"><svg viewBox="0 0 40 48" aria-hidden="true"><use href="#ghost"/></svg><span><span class="kind">${esc(L.kind)}</span><span class="plate">${esc(name)}</span><span class="meta">${esc(bits.join(" · "))}</span></span><span class="more" aria-hidden="true">›</span></button>`;
  li.querySelector("button").onclick = () => openSheet(k, recs);
  return li;
}

function render(data, where) {
  const groups = group(data);
  if (data.flood && data.flood.status === "inside_sfha") groups.flood = [{ zone: data.flood.zone, source_url: data.flood.source_url, distance_m: 0 }];
  const kinds = Object.keys(groups).filter((k) => !LAYERS[k].neighbour);
  flyer.hidden = false;
  flyer.classList.remove("loading", "idle");
  $("#where").textContent = where;
  const n = kinds.length;
  $("#count").textContent = n === 0 ? "No hazard records within our distances." : `${n} kind${n > 1 ? "s" : ""} of public record nearby. Tap a window or a name.`;
  drawWindows(groups, data.flood, "done");
  $("#fence").style.display = groups.cemetery ? "" : "none";
  const list = $("#residents");
  list.innerHTML = "";
  for (const k of Object.keys(LAYERS)) if (groups[k] && !LAYERS[k].neighbour) list.append(residentItem(k, groups[k]));
  $("#roster-title").hidden = n === 0;
  const quiet = $("#quiet");
  quiet.hidden = n !== 0;
  if (n === 0) {
    const near = $("#nearest");
    near.innerHTML = "";
    const entries = Object.entries(data.nearest || {}).map(([k, v]) => [layerOf(k), v]).filter(([k, v]) => LAYERS[k] && v);
    for (const [k, v] of entries) {
      const li = document.createElement("li");
      li.innerHTML = `<span>${esc(LAYERS[k].kind)}</span><span>${esc(dist(v.distance_m))}</span>`;
      near.append(li);
    }
    if (!entries.length) near.innerHTML = "<li><span>Nothing of any kind within 25 km (16 mi).</span></li>";
  }
  const nb = $("#neighbours");
  nb.innerHTML = "";
  if (groups.cemetery) {
    const c = groups.cemetery[0];
    const li = document.createElement("li");
    li.innerHTML = `<strong>Quiet neighbours:</strong> ${esc(c.name || "a cemetery")}, ${esc(dist(c.distance_m))}. Not a hazard.`;
    nb.append(li);
  }
  flyer.classList.remove("rise");
  void flyer.offsetWidth;
  flyer.classList.add("rise");
}

function openSheet(k, recs, floodUnknown) {
  const L = LAYERS[k];
  let html = `<h2 id="sheet-title">${esc(L.kind)}</h2>`;
  if (floodUnknown) {
    html += `<p class="what">FEMA's flood map did not answer in time, so we can't say whether this spot is in a flood zone. That is not a "no".</p><div class="step"><b>What to do</b>Look the address up on FEMA's Flood Map Service Center.</div><p class="src"><a href="https://msc.fema.gov/portal/search" target="_blank" rel="noopener">FEMA Flood Map Service Center</a></p>`;
  } else {
    html += `<p class="what">${esc(L.what)}</p><p class="what"><b>Shown when:</b> ${esc(L.rule)}.</p><ul class="records">`;
    for (const r of recs.slice(0, 12)) {
      const name = k === "flood" ? "FEMA zone " + (r.zone || "") : r.name || L.kind;
      const bits = [];
      if (k !== "radon" && k !== "flood") bits.push(dist(r.distance_m));
      if (r.status) bits.push(r.status);
      if (r.substance) bits.push(r.substance);
      if (year(r.reported)) bits.push((k === "ust" ? "reported " : "since ") + year(r.reported));
      const url = r.source_url || r.url;
      html += `<li><span class="plate">${esc(name)}</span><span class="meta">${esc(bits.join(" · "))}</span>${url ? `<a href="${esc(url)}" target="_blank" rel="noopener">Official record</a>` : ""}</li>`;
    }
    html += "</ul>";
    if (recs.length > 12) html += `<p class="meta">and ${recs.length - 12} more within the same distance.</p>`;
    html += `<div class="step"><b>What to do</b>${esc(L.step)}</div><p class="src">Source: ${esc(L.agency)}. A record nearby is not a finding about this home. <a href="/methods">Method</a></p>`;
  }
  $("#sheet-body").innerHTML = html;
  const d = $("#sheet");
  if (!d.open) d.showModal();
}
$("#sheet").addEventListener("click", (e) => { if (e.target === e.currentTarget) e.currentTarget.close(); });

// --- lookup ----------------------------------------------------------------
const form = $("#ask"), input = $("#addr"), go = $("#go"), err = $("#err");
let inflight = null;

function setBusy(on) {
  go.disabled = on;
  go.textContent = on ? "Checking" : "Check";
  for (const b of document.querySelectorAll(".samples button")) b.disabled = on;
  flyer.setAttribute("aria-busy", on ? "true" : "false");
}
function showError(msg) { err.textContent = msg; err.hidden = !msg; }

const MESSAGES = {
  address_not_found: "We couldn't find that address. Try street, city and state, like 100 Main St, Columbus, OH.",
  geocoder_unavailable: "The US Census address finder isn't answering. Try again in a minute, or open a public place below.",
  coordinates_outside_supported_range: "That spot is outside the United States. We only have US records.",
  network: "We couldn't reach the server. Check your connection and try again.",
};

async function lookup(params, where, push) {
  if (inflight) inflight.abort();
  const ctl = (inflight = new AbortController());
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
  if (push) history.pushState(params, "", "?" + new URLSearchParams(params));
  try {
    const res = await fetch("/api/haunts?" + new URLSearchParams(params), { signal: ctl.signal });
    const data = await res.json().catch(() => ({ error: "internal_error" }));
    if (!res.ok || data.error) throw Object.assign(new Error(data.error || "internal_error"), { slug: String(data.error || "").replace(/\s+/g, "_") });
    const used = data.query && (data.query.address_used || data.query.matched_address);
    render(data, params.label || used || where);
  } catch (e) {
    if (e.name === "AbortError") return;
    showIdle();
    showError(MESSAGES[e.slug] || (e instanceof TypeError ? MESSAGES.network : "Something went wrong on our side. Try again, or open a public place below."));
    input.focus();
  } finally {
    if (inflight === ctl) { inflight = null; setBusy(false); }
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  const q = input.value.trim();
  if (!q) { showError("Type a US street address first."); input.focus(); return; }
  if (q.length > 200) { showError("That's too long for an address."); return; }
  lookup({ address: q }, q, true);
});

function fromUrl() {
  const p = Object.fromEntries(new URLSearchParams(location.search));
  if (p.address) { input.value = p.address; lookup({ address: p.address }, p.address, false); }
  else if (p.lat && p.lon) lookup({ lat: p.lat, lon: p.lon, ...(p.label ? { label: p.label } : {}) }, p.label || "Pinned spot", false);
  else { if (inflight) inflight.abort(); showError(""); input.value = ""; showIdle(); }
}

function showIdle() {
  flyer.hidden = false;
  flyer.classList.remove("loading", "rise");
  flyer.classList.add("idle");
  drawWindows({}, null, "idle");
  $("#fence").style.display = "none";
}
window.addEventListener("popstate", fromUrl);

// --- landing data ------------------------------------------------------------
fetch("/static/samples.json").then((r) => r.json()).then((list) => {
  const ul = $("#sample-list");
  for (const s of list) {
    const li = document.createElement("li"), b = document.createElement("button");
    b.type = "button"; b.textContent = s.label;
    b.onclick = () => { input.value = ""; lookup({ lat: s.lat, lon: s.lon, label: s.label }, s.label, true); };
    li.append(b); ul.append(li);
  }
  $("#samples").hidden = !list.length;
}).catch(() => {});

fetch("/api/numbers").then((r) => (r.ok ? r.json() : null)).then((n) => {
  if (!n || !n.headline) return;
  const p = $("#proof");
  p.innerHTML = `<strong>${esc(n.headline.value)}</strong>${esc(n.headline.sentence)} <a href="/methods">How we counted</a>`;
  p.hidden = false;
}).catch(() => {});

fromUrl();
