// Primitives d'interface : marque, glyphes, toasts, info-bulles, formats.
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
export const fmt = (x, d = 3) => x == null || Number.isNaN(x) ? "—" : Number(x).toFixed(d).replace(".", ",");
export const pct = (x, d = 0) => x == null || Number.isNaN(x) ? "—" : (100 * x).toFixed(d).replace(".", ",") + " %";
export const ms = (x) => x == null ? "—" : (x < 10 ? x.toFixed(2) : x.toFixed(1)).replace(".", ",") + " ms";
export const fmtP = (p) => p == null ? "—" : p < 1e-3 ? p.toExponential(1).replace(".", ",") : p.toFixed(3).replace(".", ",");

export const MARK = `<svg viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="19" fill="#183D32"/><path d="M20 31c0-8 0-12 0-17M20 22c-4-1-7-4-7.5-8.5 4.5.3 7.3 3.2 7.5 8.5zM20 19c3.6-.8 6.3-3.5 6.8-7.5-4 .3-6.6 3-6.8 7.5z" fill="none" stroke="#F6F4EC" stroke-width="1.6" stroke-linecap="round"/><circle cx="20" cy="31" r="1.8" fill="#B77B53"/></svg>`;
export const brand = (href = "#/", sub = "M2 SIE · ENS Meknès") =>
  `<a class="brand" href="${href}">${MARK}<span><b>Organic Intelligence</b><small>${sub}</small></span></a>`;

const P = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
export const GLYPH = {
  oucontent: P(`<path d="M12 21V9"/><path d="M12 13c-3.5 0-6-2.6-6-6.5 3.6 0 6 2.6 6 6.5z"/><path d="M12 11c3 0 5.2-2.2 5.2-5.5-3.1 0-5.2 2.2-5.2 5.5z"/>`),
  resource: P(`<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 12c2 1.5 4 1.5 6 0M9 16h6"/>`),
  subpage: P(`<path d="M5 5c4-2 10-2 14 0v14c-4-2-10-2-14 0z"/><path d="M12 4v15"/>`),
  url: P(`<path d="M4 20c3-6 7-9 16-12"/><path d="M13 8h7v7"/><circle cx="6" cy="18" r="1.4"/>`),
  quiz: P(`<circle cx="12" cy="12" r="8"/><path d="M9.6 9.5a2.5 2.5 0 1 1 3.3 2.4c-.6.2-.9.7-.9 1.3v.6"/><circle cx="12" cy="16.6" r=".5" fill="currentColor"/>`),
  forumng: P(`<path d="M4 5h11v8H8l-4 3z"/><path d="M15 9h5v8l-3-2h-6v-2"/>`),
};
export const ICON = {
  eco: P(`<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="6.5" stroke-dasharray="2 2.5"/><circle cx="12" cy="12" r="10" opacity=".5"/>`),
  rings: P(`<path d="M12 21c-5 0-9-4-9-9s4-9 9-9 9 4 9 9"/><path d="M12 17a5 5 0 1 1 5-5"/><circle cx="12" cy="12" r="1.5"/>`),
  history: P(`<path d="M3 12a9 9 0 1 0 3-6.7"/><path d="M3 4v4h4"/><path d="M12 8v4l3 2"/>`),
  shield: P(`<path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6z"/><path d="M9 12l2 2 4-4"/>`),
  catalog: P(`<path d="M4 4h6v16H4zM14 4l6 1.5-3 15-6-1.5z"/>`),
  out: P(`<path d="M15 4h4v16h-4"/><path d="M10 8l-4 4 4 4M6 12h10"/>`),
  arrow: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  star: `<svg viewBox="0 0 24 24"><path fill="currentColor" d="M12 2.8c.5 0 .9.3 1.1.7l2.2 4.6 5 .7c1 .1 1.4 1.3.7 2l-3.6 3.6.9 5c.2 1-.9 1.7-1.7 1.2L12 18.3l-4.6 2.4c-.9.5-1.9-.3-1.7-1.2l.9-5-3.6-3.6c-.7-.7-.3-1.9.7-2l5-.7 2.2-4.6c.2-.4.6-.6 1.1-.6z"/></svg>`,
};
export const LANG = { fr: "Français", en: "English", ar: "العربية" };

export function toast(msg, t = 2600) {
  const el = $("#toast"); el.textContent = msg; el.classList.add("on");
  clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), t);
}
export function tip(html, ev) {
  const el = $("#tip");
  if (!html) { el.classList.remove("on"); return; }
  el.innerHTML = html; el.classList.add("on");
  const x = Math.min(ev.clientX + 16, innerWidth - el.offsetWidth - 12), y = Math.min(ev.clientY + 14, innerHeight - el.offsetHeight - 12);
  el.style.left = x + "px"; el.style.top = y + "px";
}
// Bruit pseudo-aléatoire déterministe pour formes organiques
export function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }
export function blobPath(cx, cy, r, wobble, seed, n = 9) {
  const R = rng(seed), pts = [];
  for (let i = 0; i < n; i++) { const a = (i / n) * Math.PI * 2; const rr = r * (1 + (R() - .5) * wobble); pts.push([cx + rr * Math.cos(a), cy + rr * Math.sin(a)]); }
  let d = "";
  for (let i = 0; i < n; i++) {
    const p0 = pts[(i - 1 + n) % n], p1 = pts[i], p2 = pts[(i + 1) % n], p3 = pts[(i + 2) % n];
    if (i === 0) d += `M${p1[0].toFixed(1)},${p1[1].toFixed(1)}`;
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6], c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += `C${c1[0].toFixed(1)},${c1[1].toFixed(1)} ${c2[0].toFixed(1)},${c2[1].toFixed(1)} ${p2[0].toFixed(1)},${p2[1].toFixed(1)}`;
  }
  return d + "Z";
}
export function modal(html) {
  const wrap = document.createElement("div");
  wrap.innerHTML = `<div class="scrim on" style="z-index:150"></div><div style="position:fixed;inset:0;display:grid;place-items:center;z-index:160;padding:20px"><div class="aside-card" style="background:var(--paper);max-width:520px;width:100%;padding:34px;box-shadow:var(--shadow)">${html}</div></div>`;
  document.body.appendChild(wrap);
  return { el: wrap, close: () => wrap.remove() };
}
