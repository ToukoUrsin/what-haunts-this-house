"use strict";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
fetch("/api/numbers").then((r) => r.json()).then((n) => {
  const h = n.headline || {};
  let html = `<p><span class="big">${esc(h.value)}</span> ${esc(h.sentence)}</p>`;
  html += `<p>How: we drew ${esc(n.sample_size)} street addresses at random (fixed seed) from the US DOT National Address Database (leaving out ones typed as businesses, schools, government or vacant land), kept only their coordinates, and ran the same lookup this site runs. Measured on commit ${esc(String(n.git_commit || "").slice(0, 7))}, ${esc(String(n.generated_at || "").slice(0, 10))}. Reproduce with <code>make sample</code> then <code>make numbers</code>.</p>`;
  const sm = n.sample || {};
  if (sm.reservoir_rows) html += `<p>The type filter ran on a random reservoir of ${esc(Number(sm.reservoir_rows).toLocaleString("en-US"))} addresses drawn from all ${esc(Number(sm.nad_lines || 0).toLocaleString("en-US"))} NAD rows; ${esc(sm.reservoir_left_out_non_home)} of them were left out as non-home types. Most NAD addresses have no type, so some businesses remain.</p>`;
  const L = { ust: "Leaking fuel tank", superfund: "Superfund site", fuds: "Old military land", wells: "Orphaned oil or gas well", radon: "High radon geology", cemetery: "Cemetery (not a hazard)" };
  if (n.share_any_hazard_ci95_pct) html += `<p>95 percent confidence interval: ${esc(n.share_any_hazard_ci95_pct[0])}–${esc(n.share_any_hazard_ci95_pct[1])}%. Two or more kinds at once: ${esc(n.share_two_plus_kinds_pct)}%. The sample covers ${esc(n.states_in_sample)} states and territories.</p>`;
  if (n.share_open_tank_case_pct != null) {
    const ci = n.share_open_tank_case_ci95_pct ? ` (95 percent interval ${esc(n.share_open_tank_case_ci95_pct[0])}–${esc(n.share_open_tank_case_ci95_pct[1])}%)` : "";
    html += `<p>Of those sample addresses, ${esc(n.share_open_tank_case_pct)}%${ci} were within 457 m of at least one open (not yet closed) leaking-tank case.${n.share_open_tank_case_point_not_in_doubt_pct != null ? ` Counting only cases whose map point sits among records from the same town: ${esc(n.share_open_tank_case_point_not_in_doubt_pct)}%.` : ""}</p>`;
  }
  if (n.share_fuds_open_project_pct != null && n.per_layer_share) html += `<p>Old military land: ${esc(n.per_layer_share.fuds)}% of sample addresses are near a record, but only ${esc(n.share_fuds_open_project_pct)}% are near one with a cleanup project open or planned. The rest are properties where the Army Corps found no project needed or has closed every project.</p>`;
  if (n.per_layer_share) {
    html += "<table><thead><tr><th>Kind</th><th>Sample addresses</th><th>Median distance to nearest, when found</th></tr></thead><tbody>";
    for (const [k, v] of Object.entries(n.per_layer_share)) {
      const d = (n.per_layer_median_nearest_m || {})[k];
      html += `<tr><td>${esc(L[k] || k)}</td><td>${esc(v)}%</td><td>${d == null ? "" : d === 0 ? "inside the area" : esc(Math.round(d)) + " m"}</td></tr>`;
    }
    html += "</tbody></table>";
  }
  if (n.baselines) {
    html += "<p><b>Against the baselines.</b> ";
    for (const b of Object.values(n.baselines)) html += `${esc(b.what)}: ${esc(b.share_pct)}%. `;
    html += "</p>";
  }
  document.getElementById("number").innerHTML = html;
}).catch(() => { document.getElementById("number").innerHTML = "<p>The measured number is not available right now.</p>"; });
fetch("/api/sources").then((r) => r.json()).then((s) => {
  const rows = Object.entries(s).map(([k, v]) => {
    const name = esc(v.label || k);
    const link = v.source_url ? `<a href="${esc(v.source_url)}">${name}</a>` : name;
    const sk = v.skipped || {};
    const left = (sk.imprecise_location || 0) + (sk.no_coordinates || 0) + (sk.shared_point_several_towns || 0);
    const skipped = left ? ` (${esc(Number(left).toLocaleString("en-US"))} more left out: no coordinates, located only to a city, ZIP code or street, or placed on one point with records from another town)` : "";
    const doubt = v.point_in_doubt ? `; ${esc(Number(v.point_in_doubt).toLocaleString("en-US"))} kept but marked "map point may be off" because EPA's town for them is not the town of any record within 3 km` : "";
    return `<tr><td>${link}</td><td>${esc(Number(v.row_count ?? 0).toLocaleString("en-US"))}${skipped}${doubt}</td><td>${esc(String(v.fetched_at || "").slice(0, 10))}</td></tr>`;
  });
  document.getElementById("sources").innerHTML = rows.join("");
}).catch(() => { document.getElementById("sources").innerHTML = '<tr><td colspan="3">Not available right now.</td></tr>'; });
