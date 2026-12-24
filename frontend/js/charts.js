// Graphiques SVG sur mesure (pas de bibliothèque) : marques fines, étiquettes directes, survol systématique.
import { esc, tip, fmt } from "./ui.js";

const NS = "http://www.w3.org/2000/svg";
let scope = document.documentElement; // les jetons de couleur sont lus dans le thème du conteneur (clair ou observatoire)
const css = (v) => getComputedStyle(scope).getPropertyValue(v).trim();
const width = (el, min = 360) => Math.max(min, Math.round(el.clientWidth || 760));
function svg(el, W, H) {
  scope = el;
  el.innerHTML = "";
  el.classList.add("chart");
  const s = document.createElementNS(NS, "svg");
  s.setAttribute("viewBox", `0 0 ${W} ${H}`);
  s.setAttribute("role", "img");
  el.appendChild(s);
  return s;
}
function add(parent, tag, attrs = {}, text) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (text != null) n.textContent = text;
  parent.appendChild(n);
  return n;
}
const nice = (max) => { if (max <= 0) return 1; const p = 10 ** Math.floor(Math.log10(max)); const m = max / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 2.5 ? 2.5 : m <= 5 ? 5 : 10) * p; };
const bindTip = (node, html) => { node.addEventListener("mousemove", (e) => tip(html, e)); node.addEventListener("mouseleave", () => tip(null)); };

/* Courbes temporelles : crosshair + info-bulle, étiquettes en bout de ligne */
export function lineChart(el, { x, series, yFmt = (v) => v, height = 260, yMax, xFmt = (v) => v, area = true }) {
  const W = width(el), H = height, m = { l: 40, r: 90, t: 14, b: 28 };
  const s = svg(el, W, H);
  const all = series.flatMap((d) => d.values).filter((v) => v != null);
  const ymax = yMax ?? nice(Math.max(1, ...all) * 1.1);
  const X = (i) => m.l + (i / Math.max(x.length - 1, 1)) * (W - m.l - m.r), Y = (v) => H - m.b - (v / ymax) * (H - m.t - m.b);
  const g = add(s, "g", { class: "grid" });
  for (let k = 0; k <= 4; k++) { const v = (ymax * k) / 4; add(g, "line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }); add(s, "text", { x: m.l - 8, y: Y(v) + 3, "text-anchor": "end" }, yFmt(v)); }
  const step = Math.ceil(x.length / 6);
  x.forEach((lab, i) => { if (i % step === 0 || i === x.length - 1) add(s, "text", { x: X(i), y: H - 8, "text-anchor": "middle" }, xFmt(lab)); });
  const ends = [];
  series.forEach((sr, si) => {
    const pts = sr.values.map((v, i) => [X(i), Y(v ?? 0)]);
    const d = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + "," + p[1].toFixed(1)).join("");
    if (area) {
      const grad = add(s, "linearGradient", { id: `ga${si}${el.id}`, x1: 0, y1: 0, x2: 0, y2: 1 });
      add(grad, "stop", { offset: "0", "stop-color": sr.color, "stop-opacity": .22 }); add(grad, "stop", { offset: "1", "stop-color": sr.color, "stop-opacity": 0 });
      add(s, "path", { d: d + `L${X(x.length - 1)},${Y(0)}L${X(0)},${Y(0)}Z`, fill: `url(#ga${si}${el.id})` });
    }
    const p = add(s, "path", { d, fill: "none", stroke: sr.color, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" });
    const len = p.getTotalLength?.() || 1000;
    p.style.strokeDasharray = len; p.style.strokeDashoffset = len; p.style.transition = "stroke-dashoffset 1.2s cubic-bezier(.16,1,.3,1)";
    requestAnimationFrame(() => (p.style.strokeDashoffset = 0));
    const last = pts[pts.length - 1];
    ends.push({ y: last[1], name: sr.name, color: sr.color, x: last[0] });
  });
  ends.sort((a, b) => a.y - b.y).forEach((e, i, arr) => { if (i && e.y - arr[i - 1].y < 14) e.y = arr[i - 1].y + 14; add(s, "circle", { cx: e.x, cy: e.y, r: 3.5, fill: e.color }); add(s, "text", { x: e.x + 8, y: e.y + 4, class: "lbl" }, e.name); });
  const cross = add(s, "line", { y1: m.t, y2: H - m.b, stroke: css("--ink-3") || "#888", "stroke-dasharray": "3 3", opacity: 0 });
  const hit = add(s, "rect", { x: m.l, y: m.t, width: W - m.l - m.r, height: H - m.t - m.b, class: "hit" });
  hit.addEventListener("mousemove", (e) => {
    const r = s.getBoundingClientRect(); const px = ((e.clientX - r.left) / r.width) * W;
    const i = Math.max(0, Math.min(x.length - 1, Math.round(((px - m.l) / (W - m.l - m.r)) * (x.length - 1))));
    cross.setAttribute("x1", X(i)); cross.setAttribute("x2", X(i)); cross.setAttribute("opacity", 1);
    tip(`<b>${esc(xFmt(x[i]))}</b><br>` + series.map((sr) => `<span style="color:${sr.color}">●</span> ${esc(sr.name)} : <b>${yFmt(sr.values[i] ?? 0)}</b>`).join("<br>"), e);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("opacity", 0); tip(null); });
}

/* Barres horizontales : extrémité arrondie, IC optionnel, seuil optionnel, valeurs directes */
export function barH(el, { rows, max, fmt: f = (v) => fmt(v), threshold, thresholdLabel, labelW = 210, rowH = 34, unit = "" }) {
  const W = width(el), m = { l: labelW, r: 70, t: 8, b: threshold != null ? 26 : 8 };
  const H = m.t + m.b + rows.length * rowH;
  const s = svg(el, W, H);
  const vmax = max ?? nice(Math.max(...rows.map((r) => r.ci ? r.ci[1] : r.value), threshold || 0, 1e-9) * 1.05);
  const X = (v) => m.l + (Math.max(0, v) / vmax) * (W - m.l - m.r);
  rows.forEach((r, i) => {
    const y = m.t + i * rowH + rowH / 2;
    add(s, "text", { x: m.l - 12, y: y + 4, "text-anchor": "end", class: "lbl", "font-weight": r.hl ? 600 : 400 }, r.label);
    add(s, "line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: css("--rule") || "#ccc" });
    const b = add(s, "rect", { x: m.l, y: y - 6, height: 12, rx: 4, width: 0, fill: r.color || "#999" });
    requestAnimationFrame(() => { b.style.transition = "width .9s cubic-bezier(.16,1,.3,1)"; b.setAttribute("width", Math.max(2, X(r.value) - m.l)); });
    if (r.ci) { add(s, "line", { x1: X(r.ci[0]), x2: X(r.ci[1]), y1: y, y2: y, stroke: css("--ink") || "#222", "stroke-width": 1.5 }); [r.ci[0], r.ci[1]].forEach((c) => add(s, "line", { x1: X(c), x2: X(c), y1: y - 5, y2: y + 5, stroke: css("--ink") || "#222", "stroke-width": 1.5 })); }
    add(s, "text", { x: X(r.ci ? r.ci[1] : r.value) + 8, y: y + 4, class: "val" }, f(r.value) + unit);
    const hit = add(s, "rect", { x: 0, y: y - rowH / 2, width: W, height: rowH, class: "hit" });
    bindTip(hit, `<b>${esc(r.label)}</b><br>${f(r.value)}${unit}${r.ci ? `<br>IC95 [${f(r.ci[0])} ; ${f(r.ci[1])}]` : ""}${r.note ? "<br>" + esc(r.note) : ""}`);
  });
  if (threshold != null) {
    add(s, "line", { x1: X(threshold), x2: X(threshold), y1: m.t - 4, y2: H - m.b + 4, stroke: css("--s2") || "#c60", "stroke-dasharray": "4 3", "stroke-width": 1.5 });
    add(s, "text", { x: X(threshold), y: H - 6, "text-anchor": "middle", fill: css("--s2") }, thresholdLabel || f(threshold));
  }
}

/* Haltères : A vs B pour chaque métrique (échelle propre à chaque ligne, valeurs affichées) */
export function dumbbell(el, { rows, names, colors, rowH = 46 }) {
  const W = width(el), m = { l: 130, r: 30, t: 10, b: 10 };
  const H = m.t + m.b + rows.length * rowH;
  const s = svg(el, W, H);
  rows.forEach((r, i) => {
    const y = m.t + i * rowH + rowH / 2;
    const vmax = r.max ?? nice(Math.max(r.a, r.b) * 1.15);
    const X = (v) => m.l + (v / vmax) * (W - m.l - m.r);
    add(s, "text", { x: m.l - 14, y: y + 4, "text-anchor": "end", class: "lbl" }, r.label);
    add(s, "line", { x1: m.l, x2: W - m.r, y1: y, y2: y, stroke: css("--rule") });
    add(s, "line", { x1: X(r.a), x2: X(r.b), y1: y, y2: y, stroke: css("--ink-3"), "stroke-width": 2 });
    [[r.a, colors[0], names[0]], [r.b, colors[1], names[1]]].forEach(([v, c, n], k) => {
      const dot = add(s, "circle", { cx: X(v), cy: y, r: 7, fill: c, stroke: css("--paper") || "#fff", "stroke-width": 2 });
      add(s, "text", { x: X(v), y: y + (k ? 22 : -12), "text-anchor": "middle", class: "val" }, fmt(v));
      bindTip(dot, `<b>${esc(r.label)}</b><br><span style="color:${c}">●</span> ${esc(n)} : <b>${fmt(v, 4)}</b>`);
    });
  });
}

/* Petites courbes λ (une métrique par graphique : jamais de double axe) */
export function lambdaCurve(el, { points, val, metric, color, current, height = 200, label }) {
  const W = width(el, 280), H = height, m = { l: 44, r: 16, t: 20, b: 30 };
  const s = svg(el, W, H);
  const vals = points.map((p) => p[metric]).concat(val ? val.map((p) => p[metric]) : []);
  const lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * .25 || .05;
  const y0 = lo - pad, y1 = hi + pad;
  const X = (l) => m.l + l * (W - m.l - m.r), Y = (v) => H - m.b - ((v - y0) / (y1 - y0)) * (H - m.t - m.b);
  const g = add(s, "g", { class: "grid" });
  for (let k = 0; k <= 3; k++) { const v = y0 + ((y1 - y0) * k) / 3; add(g, "line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }); add(s, "text", { x: m.l - 6, y: Y(v) + 3, "text-anchor": "end" }, fmt(v, 2)); }
  [0, .25, .5, .75, 1].forEach((l) => add(s, "text", { x: X(l), y: H - 10, "text-anchor": "middle" }, String(l).replace(".", ",")));
  add(s, "text", { x: m.l, y: 11, class: "lbl" }, label || metric);
  const path = (arr, dash) => add(s, "path", { d: arr.map((p, i) => (i ? "L" : "M") + X(p["λ"]) + "," + Y(p[metric])).join(""), fill: "none", stroke: color, "stroke-width": 2, "stroke-dasharray": dash || "" });
  if (val) path(val, "4 4");
  path(points);
  points.forEach((p) => { const c = add(s, "circle", { cx: X(p["λ"]), cy: Y(p[metric]), r: 4, fill: color }); bindTip(c, `λ = ${p["λ"]}<br>${metric} (test) : <b>${fmt(p[metric], 4)}</b>`); });
  // interpolation au λ courant
  const sorted = [...points].sort((a, b) => a["λ"] - b["λ"]);
  let v = sorted[0][metric];
  for (let i = 0; i < sorted.length - 1; i++) if (current >= sorted[i]["λ"] && current <= sorted[i + 1]["λ"]) { const t = (current - sorted[i]["λ"]) / (sorted[i + 1]["λ"] - sorted[i]["λ"]); v = sorted[i][metric] + t * (sorted[i + 1][metric] - sorted[i][metric]); }
  if (current < sorted[0]["λ"]) v = sorted[0][metric];
  add(s, "line", { x1: X(current), x2: X(current), y1: m.t, y2: H - m.b, stroke: css("--ink"), "stroke-width": 1, "stroke-dasharray": "2 3" });
  add(s, "circle", { cx: X(current), cy: Y(v), r: 6, fill: "none", stroke: css("--ink"), "stroke-width": 2 });
  add(s, "text", { x: Math.min(X(current) + 8, W - 60), y: Y(v) - 8, class: "val" }, fmt(v, 3));
  return v;
}

/* Nuage de points en bandes (A/B) : chaque point = un étudiant, moyenne marquée */
export function strip(el, { groups, fmt: f = (v) => fmt(v), max }) {
  const W = width(el), rowH = 70, m = { l: 150, r: 30, t: 10, b: 26 };
  const H = m.t + m.b + groups.length * rowH;
  const s = svg(el, W, H);
  const all = groups.flatMap((g) => g.values);
  const vmax = max ?? nice(Math.max(...all, 1e-9) * 1.05);
  const X = (v) => m.l + (v / vmax) * (W - m.l - m.r);
  const g0 = add(s, "g", { class: "grid" });
  for (let k = 0; k <= 4; k++) { const v = (vmax * k) / 4; add(g0, "line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b }); add(s, "text", { x: X(v), y: H - 8, "text-anchor": "middle" }, f(v)); }
  groups.forEach((g, i) => {
    const y = m.t + i * rowH + rowH / 2;
    add(s, "text", { x: m.l - 14, y: y + 4, "text-anchor": "end", class: "lbl" }, `${g.name} (n=${g.values.length})`);
    g.values.forEach((v, j) => { const jit = ((j * 37) % 17) - 8; const c = add(s, "circle", { cx: X(v), cy: y + jit, r: 4.5, fill: g.color, "fill-opacity": .55, stroke: g.color }); bindTip(c, `${esc(g.name)} · étudiant ${j + 1}<br><b>${f(v)}</b>`); });
    if (g.values.length) {
      const mean = g.values.reduce((a, b) => a + b, 0) / g.values.length;
      add(s, "line", { x1: X(mean), x2: X(mean), y1: y - 22, y2: y + 22, stroke: css("--ink"), "stroke-width": 2.5, "stroke-linecap": "round" });
      add(s, "text", { x: X(mean) + 6, y: y - 16, class: "val" }, "moy. " + f(mean));
    }
  });
}

/* Jauge semi-circulaire : P95 vs seuil */
export function gauge(el, { value, target = 100, max = 150, label = "P95" }) {
  const W = 300, H = 180, cx = 150, cy = 150, R = 118;
  const s = svg(el, W, H);
  const A = (v) => Math.PI * (1 - Math.min(v, max) / max);
  const arc = (v0, v1, color, w) => { const a0 = A(v0), a1 = A(v1); add(s, "path", { d: `M${cx + R * Math.cos(a0)},${cy - R * Math.sin(a0)} A${R},${R} 0 0 1 ${cx + R * Math.cos(a1)},${cy - R * Math.sin(a1)}`, fill: "none", stroke: color, "stroke-width": w, "stroke-linecap": "round" }); };
  arc(0, max, css("--rule") || "#333", 12);
  if (value != null) arc(0, Math.max(value, .5), value <= target ? css("--s1") : css("--s2"), 12);
  const at = A(target);
  add(s, "line", { x1: cx + (R - 16) * Math.cos(at), y1: cy - (R - 16) * Math.sin(at), x2: cx + (R + 16) * Math.cos(at), y2: cy - (R + 16) * Math.sin(at), stroke: css("--ink"), "stroke-width": 2 });
  add(s, "text", { x: cx + (R + 26) * Math.cos(at), y: cy - (R + 26) * Math.sin(at), "text-anchor": "middle" }, target + " ms");
  add(s, "text", { x: cx, y: cy - 22, "text-anchor": "middle", style: "font: 300 44px Fraunces, serif; fill: var(--ink)" }, value == null ? "—" : value.toFixed(value < 10 ? 2 : 1).replace(".", ","));
  add(s, "text", { x: cx, y: cy - 2, "text-anchor": "middle" }, label + " · ms");
}

/* Diagramme en forêt : estimations et IC, ligne zéro, contrôle négatif mis en valeur */
export function forest(el, { rows, fmtv = (v) => (v >= 0 ? "+" : "") + fmt(v, 3) }) {
  const W = width(el), rowH = 34, m = { l: 150, r: 150, t: 10, b: 28 };
  const H = m.t + m.b + rows.length * rowH;
  const s = svg(el, W, H);
  const lo = Math.min(0, ...rows.map((r) => r.lo)), hi = Math.max(...rows.map((r) => r.hi)) * 1.08;
  const X = (v) => m.l + ((v - lo) / (hi - lo)) * (W - m.l - m.r);
  const g = add(s, "g", { class: "grid" });
  for (let k = 0; k <= 4; k++) { const v = lo + ((hi - lo) * k) / 4; add(g, "line", { x1: X(v), x2: X(v), y1: m.t, y2: H - m.b }); add(s, "text", { x: X(v), y: H - 8, "text-anchor": "middle" }, fmtv(v)); }
  add(s, "line", { x1: X(0), x2: X(0), y1: m.t, y2: H - m.b, stroke: css("--ink"), "stroke-width": 1 });
  rows.forEach((r, i) => {
    const y = m.t + i * rowH + rowH / 2;
    add(s, "text", { x: m.l - 12, y: y + 4, "text-anchor": "end", class: "lbl", "font-weight": r.hl ? 600 : 400 }, r.label);
    add(s, "line", { x1: X(r.lo), x2: X(r.hi), y1: y, y2: y, stroke: r.color, "stroke-width": 2 });
    const d = add(s, "rect", { x: X(r.est) - 6, y: y - 6, width: 12, height: 12, rx: r.hl ? 2 : 6, fill: r.color });
    add(s, "text", { x: W - m.r + 12, y: y + 4, class: "val" }, `${fmtv(r.est)} [${fmtv(r.lo)} ; ${fmtv(r.hi)}]`);
    bindTip(d, `<b>${esc(r.label)}</b><br>ATT ${fmtv(r.est)}<br>IC95 [${fmtv(r.lo)} ; ${fmtv(r.hi)}]${r.note ? "<br>" + esc(r.note) : ""}`);
  });
}

/* Histogramme de latence */
export function histogram(el, { labels, counts, color, thresholdIndex }) {
  const W = width(el), H = 220, m = { l: 40, r: 12, t: 16, b: 30 };
  const s = svg(el, W, H);
  const max = nice(Math.max(...counts, 1));
  const bw = (W - m.l - m.r) / labels.length;
  const Y = (v) => H - m.b - (v / max) * (H - m.t - m.b);
  const g = add(s, "g", { class: "grid" });
  for (let k = 0; k <= 4; k++) { const v = (max * k) / 4; add(g, "line", { x1: m.l, x2: W - m.r, y1: Y(v), y2: Y(v) }); add(s, "text", { x: m.l - 6, y: Y(v) + 3, "text-anchor": "end" }, Math.round(v)); }
  labels.forEach((l, i) => {
    const x = m.l + i * bw + 2;
    const over = thresholdIndex != null && i >= thresholdIndex;
    const r = add(s, "rect", { x, y: Y(counts[i]), width: bw - 4, height: H - m.b - Y(counts[i]), rx: 4, fill: over ? css("--s2") : color });
    add(s, "text", { x: x + bw / 2 - 2, y: H - 10, "text-anchor": "middle" }, l);
    if (counts[i]) add(s, "text", { x: x + bw / 2 - 2, y: Y(counts[i]) - 6, "text-anchor": "middle", class: "val" }, counts[i]);
    bindTip(r, `${l} ms : <b>${counts[i]}</b> requêtes`);
  });
}

/* Barres groupées de parts (exposition par catégorie, deux groupes) */
export function shares(el, { categories, groups, labelFmt = (c) => c }) {
  const W = width(el), rowH = 40, m = { l: 160, r: 60, t: 6, b: 6 };
  const H = m.t + m.b + categories.length * rowH;
  const s = svg(el, W, H);
  const max = nice(Math.max(...groups.flatMap((g) => categories.map((c) => g.shares[c] || 0)), .01));
  const X = (v) => m.l + (v / max) * (W - m.l - m.r);
  categories.forEach((c, i) => {
    const y0 = m.t + i * rowH;
    add(s, "text", { x: m.l - 12, y: y0 + rowH / 2 + 4, "text-anchor": "end", class: "lbl" }, labelFmt(c));
    groups.forEach((g, k) => {
      const v = g.shares[c] || 0, y = y0 + 9 + k * 12;
      const r = add(s, "rect", { x: m.l, y, height: 9, rx: 3, width: Math.max(1.5, X(v) - m.l), fill: g.color });
      add(s, "text", { x: X(v) + 6, y: y + 8, class: "val", style: "font-size:10px" }, (100 * v).toFixed(0) + " %");
      bindTip(r, `<b>${esc(labelFmt(c))}</b><br><span style="color:${g.color}">●</span> ${esc(g.name)} : <b>${(100 * v).toFixed(1)} %</b>`);
    });
  });
}

/* Cernes de croissance (progression étudiante par thème) */
export function growthRings(el, { themes, colors }) {
  const W = 420, H = 420, cx = 210, cy = 210;
  const s = svg(el, W, H);
  const n = themes.length, R0 = 46, step = (180 - R0) / n;
  add(s, "circle", { cx, cy, r: 30, fill: "#183D32" });
  add(s, "text", { x: cx, y: cy + 5, "text-anchor": "middle", style: "font: 500 13px var(--mono); fill: #F6F4EC" }, themes.reduce((a, t) => a + t.opened, 0));
  themes.forEach((t, i) => {
    const r = R0 + i * step + step / 2;
    add(s, "circle", { cx, cy, r, fill: "none", stroke: "rgba(37,43,39,.08)", "stroke-width": step - 5 });
    const share = t.total ? t.opened / t.total : 0, done = t.total ? t.completed / t.total : 0;
    const arc = (frac, color, w, op = 1) => {
      if (frac <= 0) return null;
      const a = Math.min(frac, .9999) * 2 * Math.PI - Math.PI / 2, st = -Math.PI / 2;
      const large = frac > .5 ? 1 : 0;
      return add(s, "path", { d: `M${cx + r * Math.cos(st)},${cy + r * Math.sin(st)} A${r},${r} 0 ${large} 1 ${cx + r * Math.cos(a)},${cy + r * Math.sin(a)}`, fill: "none", stroke: color, "stroke-width": w, "stroke-linecap": "round", opacity: op });
    };
    arc(share, colors[i % colors.length], step - 7, .35);
    const p = arc(done, colors[i % colors.length], step - 7);
    const hit = add(s, "circle", { cx, cy, r, fill: "none", stroke: "transparent", "stroke-width": step - 2, style: "cursor:pointer" });
    bindTip(hit, `<b>${esc(t.label)}</b><br>${t.opened}/${t.total} consultées · ${t.completed} terminées${t.quiz != null ? `<br>dernier quiz : ${t.quiz} %` : ""}`);
    if (p) { const len = p.getTotalLength(); p.style.strokeDasharray = len; p.style.strokeDashoffset = len; p.style.transition = `stroke-dashoffset 1.4s ${i * .08}s cubic-bezier(.16,1,.3,1)`; requestAnimationFrame(() => (p.style.strokeDashoffset = 0)); }
  });
}

/* Racines XAI : contributions signées autour de zéro */
export function roots(contrib, { light = true } = {}) {
  const max = Math.max(1, ...Object.values(contrib).map(Math.abs));
  const lab = { POP: "Popularité récente", CBF: "Similarité contenu", NCF: "NCF (w = 0)" };
  const col = { POP: light ? "var(--s1)" : "#8FD3B4", CBF: light ? "var(--s3)" : "#BDB8F5", NCF: "var(--ink-3)" };
  return Object.entries(contrib).map(([k, v]) => {
    const w = (Math.abs(v) / max) * 50, left = v >= 0 ? 50 : 50 - w;
    return `<div class="roots-row"><span>${lab[k]}</span><span class="track"><i class="bar" style="left:${left}%;width:${w}%;background:${col[k]}"></i></span><span style="text-align:right">${v >= 0 ? "+" : ""}${v.toFixed(2).replace(".", ",")}</span></div>`;
  }).join("");
}
