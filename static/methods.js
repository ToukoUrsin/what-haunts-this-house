"use strict";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
fetch("/api/numbers").then((r) => r.json()).then((n) => {
  const h = n.headline || {};
  let html = `<p><span class="big">${esc(h.value)}</span> ${esc(h.sentence)}</p>`;
  html += `<p>How: we drew ${esc(n.sample_size)} residential addresses at random (fixed seed) from the US DOT National Address Database, kept only their coordinates, and ran the same lookup this site runs. Measured on commit ${esc(String(n.git_commit || "").slice(0, 7))}, ${esc(String(n.generated_at || "").slice(0, 10))}. Reproduce with <code>make sample numbers</code>.</p>`;
  if (n.share_by_layer) {
    html += "<table><thead><tr><th>Kind</th><th>Share of sample homes</th></tr></thead><tbody>";
    for (const [k, v] of Object.entries(n.share_by_layer)) html += `<tr><td>${esc(k)}</td><td>${esc(typeof v === "number" ? (v * 100).toFixed(1) + "%" : v)}</td></tr>`;
    html += "</tbody></table>";
  }
  document.getElementById("number").innerHTML = html;
}).catch(() => { document.getElementById("number").innerHTML = "<p>The measured number is not available right now.</p>"; });
fetch("/api/sources").then((r) => r.json()).then((s) => {
  const rows = Object.entries(s.layers || s).map(([k, v]) => `<tr><td>${v.url ? `<a href="${esc(v.url)}">${esc(k)}</a>` : esc(k)}</td><td>${esc(Number(v.rows ?? v.count ?? 0).toLocaleString("en-US"))}</td><td>${esc(String(v.fetched_at || "").slice(0, 10))}</td></tr>`);
  document.getElementById("sources").innerHTML = rows.join("");
}).catch(() => { document.getElementById("sources").innerHTML = '<tr><td colspan="3">Not available right now.</td></tr>'; });
