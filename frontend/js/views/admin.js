// OBSERVATOIRE — centre de pilotage administrateur (données réelles ou simulées, jamais mélangées).
import { api, session } from "../api.js";
import { brand, esc, $, $$, fmt, pct, ms, fmtP, toast } from "../ui.js";
import { lineChart, barH, dumbbell, lambdaCurve, strip, gauge, forest, histogram, shares } from "../charts.js";

const S1 = "#3FAE82", S2 = "#DB8546", S3 = "#8A8DE6", OTHER = "#5D6E64";
const SECTIONS = [
  ["Pilotage", [["overview", "Vue d'ensemble"]]],
  ["Modèle", [["performance", "Performance du modèle"], ["baseline", "Baseline vs Hybride"], ["diversity", "Couverture · Nouveauté · ILD"], ["mmr", "MMR Control Center"], ["causal", "Causalité & carte du modèle"]]],
  ["Terrain M2", [["impact", "Impact éducatif"], ["cohorts", "TN vs TA · équité"], ["ab", "A/B Testing"]]],
  ["Production", [["api", "API Monitoring"], ["logs", "Journal des interactions"], ["etl", "ETL & versions"], ["drift", "Dérive"]]],
];
const FLAT = SECTIONS.flatMap(([, s]) => s);
// Sections rechargées par le pouls (les autres ont leur propre rafraîchissement ou une interaction en cours)
const LIVE = new Set(["performance", "baseline", "diversity", "impact", "cohorts", "ab", "etl", "drift"]);
const busy = () => { const a = document.activeElement; return a && ["INPUT", "SELECT", "TEXTAREA"].includes(a.tagName); };
let timers = [];
const every = (fn, t) => timers.push(setInterval(fn, t));
export const stopTimers = () => { timers.forEach(clearInterval); timers = []; };
const src = () => localStorage.getItem("oi.source") || "real";
const A = (p, o = {}) => api(p, { ...o, admin: true });
const head = (key, title, desc, aside = "") => {
  const n = FLAT.findIndex(([k]) => k === key) + 1;
  return `<div class="sec-head"><div><div class="n">${String(n).padStart(2, "0")} — ${esc(FLAT[n - 1][1].toUpperCase())}</div><h1>${title}</h1>${desc ? `<p>${desc}</p>` : ""}</div><div>${aside}</div></div>`;
};
const srcNotice = () => src() === "synthetic"
  ? `<div class="notice">Vous consultez les <b>données simulées</b> (agents synthétiques, <span class="mono">is_synthetic = 1</span>). Elles testent la boucle de production et ne constituent pas une participation étudiante.</div>`
  : "";
const empty = (msg) => `<div class="panel" style="text-align:center;padding:44px"><h3 style="margin-bottom:8px">Pas encore de données ${src() === "real" ? "terrain" : "simulées"}</h3><p class="muted" style="max-width:40em;margin:0 auto">${msg}</p></div>`;

export async function adminLogin(root) {
  document.body.classList.add("dark");
  root.innerHTML = `<div class="obs"><div class="admin-login"><div class="box">
    ${brand("#/", "Observatoire").replace("<b>", '<b style="color:var(--ink)">')}
    <h1 style="font-size:52px;margin:40px 0 10px;color:var(--ink)">L'<em style="color:#8FD3B4">observatoire</em>.</h1>
    <p class="muted">Pilotage du modèle, terrain TN/TA, production. Accès réservé à l'équipe projet.</p>
    <form id="f" style="margin-top:26px"><div class="field"><label style="color:var(--ink-3)">Mot de passe administrateur</label><input class="input" type="password" name="p" style="background:rgba(241,238,228,.05);color:var(--ink);border-color:var(--rule)" required></div>
    <p class="err" id="err" style="color:#F09A8A"></p><button class="btn">Entrer <span class="arrow">→</span></button></form></div></div></div>`;
  $("#f").onsubmit = async (e) => {
    e.preventDefault();
    try { const r = await api("/auth/admin", { method: "POST", body: { password: new FormData(e.target).get("p") } }); session.setAdmin(r.token); location.hash = "#/admin/overview"; }
    catch (err) { $("#err").textContent = err.message; }
  };
}

export async function admin(root, section = "overview") {
  if (!session.admin()) return adminLogin(root);
  stopTimers();
  document.body.classList.add("dark");
  if (!$(".obs-shell")) {
    root.innerHTML = `<div class="obs"><div class="obs-shell">
      <aside class="toc">${brand("#/", "Observatoire").replace("<b>", '<b style="color:var(--ink)">')}
        ${SECTIONS.map(([g, items]) => `<div class="grp">${g}</div><ol>${items.map(([k, l]) => `<li><a href="#/admin/${k}" data-k="${k}"><i>${String(FLAT.findIndex(([x]) => x === k) + 1).padStart(2, "0")}</i>${l}</a></li>`).join("")}</ol>`).join("")}
        <div class="grp">Session</div><ol><li><a href="#/" id="alogout"><i>↩</i>Quitter</a></li></ol>
      </aside>
      <main class="obs-main">
        <div class="obs-top">
          <div class="seg" id="src"><button data-s="real">Réel · TN/TA</button><button data-s="synthetic" class="syn">Simulé · agents</button></div>
          <div style="display:flex;gap:14px;align-items:center;flex-wrap:wrap"><span class="live"><span class="pulse"></span>temps réel</span><span class="chip" id="beat" title="Activité des 5 dernières minutes (source affichée)">…</span><span class="chip" id="ver">…</span><span class="chip" id="lat">…</span></div>
        </div>
        <div id="sec"></div>
      </main></div></div>`;
    $("#alogout").onclick = () => { session.clearAdmin(); stopTimers(); };
    $$("#src button").forEach((b) => (b.onclick = () => { localStorage.setItem("oi.source", b.dataset.s); admin(root, location.hash.split("/")[2] || "overview"); }));
  }
  $$("#src button").forEach((b) => b.classList.toggle("on", b.dataset.s === src()));
  $$(".toc a[data-k]").forEach((a) => a.classList.toggle("on", a.dataset.k === section));
  const topbar = async () => { try { const h = await api("/health"); $("#ver").textContent = `${h.model_version} · λ ${String(h.lambda).replace(".", ",")}`; $("#lat").textContent = `P95 /recommend ${h.recommend_p95_ms != null ? ms(h.recommend_p95_ms) : "—"}`; } catch { } };
  topbar(); every(topbar, 8000);
  // Pouls temps réel : la section affichée se recharge dès qu'une donnée change (interaction, exposition, ETL, version, λ)
  let fp = null;
  const beat = async () => {
    try {
      const p = await A(`/admin/pulse?source=${src()}`);
      const ago = p.last_event_ts ? Math.max(0, Math.round((Date.parse(p.server_time) - Date.parse(p.last_event_ts)) / 1000)) : null;
      $("#beat").textContent = ago == null ? "aucune interaction" : `${p.events_last_5min} évén. / 5 min · ${p.active_users_15min} actif${p.active_users_15min > 1 ? "s" : ""} · dernier il y a ${ago < 90 ? ago + " s" : ago < 5400 ? Math.round(ago / 60) + " min" : Math.round(ago / 3600) + " h"}`;
      if (fp !== null && p.fingerprint !== fp && LIVE.has(section) && !busy()) {
        const y = window.scrollY;
        await VIEWS[section](el);
        window.scrollTo({ top: y });
      }
      fp = p.fingerprint;
    } catch { /* réseau : on réessaie au prochain battement */ }
  };
  every(beat, 4000);
  const el = $("#sec");
  beat();
  el.innerHTML = `<div class="loading">Chargement…</div>`;
  window.scrollTo({ top: 0 });
  try { await (VIEWS[section] || VIEWS.overview)(el); }
  catch (e) { if (e.status === 401 || e.status === 403) { session.clearAdmin(); return adminLogin(root); } el.innerHTML = `<div class="notice">Erreur : ${esc(e.message)}</div>`; }
}

/* 01. Vue d'ensemble */
async function overview(el) {
  const render = async (first) => {
    const o = await A(`/admin/overview?source=${src()}`);
    const [ts0, ts1] = o.targets.students, [ti0, ti1] = o.targets.interactions;
    const wS = Math.min(100, (o.participants / ts1) * 100), wI = Math.min(100, (o.interactions / ti1) * 100);
    if (first) el.innerHTML = head("overview", `Vue d'ensemble <em>du terrain</em>`, "Participation authentique des cohortes M2 SIE, état du modèle servi et santé de l'API. Aucun chiffre n'est fabriqué : sans inscription, les compteurs restent à zéro.") + srcNotice() + `<div id="ov"></div>`;
    $("#ov").innerHTML = `
      <div class="grid g-12">
        <div class="panel kpi span-3 fade-in"><div class="kicker">Participants ${src() === "real" ? "réels" : "simulés"}</div><b>${o.participants}</b>
          <div class="foot">TN ${o.participants_by_cohort.TN || 0} · TA ${o.participants_by_cohort.TA || 0}${o.participants_by_cohort["—"] ? ` · sans cohorte ${o.participants_by_cohort["—"]}` : ""}</div>
          <div class="target"><i style="width:${wS}%"></i><u style="left:${(ts0 / ts1) * 100}%" data-l="${ts0}"></u><u style="left:100%" data-l="${ts1}"></u></div></div>
        <div class="panel kpi span-3 fade-in"><div class="kicker">Interactions</div><b>${o.interactions}</b>
          <div class="foot">notes, clics, complétions, quiz</div>
          <div class="target"><i style="width:${wI}%"></i><u style="left:${(ti0 / ti1) * 100}%" data-l="${ti0}"></u><u style="left:100%" data-l="${ti1}"></u></div></div>
        <div class="panel kpi span-3 fade-in"><div class="kicker">Actifs 7 jours</div><b>${o.active_7d}</b><div class="foot">${String(o.dwell_hours).replace(".", ",")} h de consultation mesurée · ${o.erasures} effacement${o.erasures > 1 ? "s" : ""} (Loi 09-08)</div></div>
        <div class="panel span-3 fade-in" style="padding:14px 18px"><div class="kicker">Latence /recommend</div><div id="g1"></div></div>
        <div class="panel span-8"><h3>Interactions quotidiennes par cohorte</h3><p class="desc">30 derniers jours · ouvertures, notes, avis, complétions et quiz.</p><div class="legend"><span><i style="background:${S1}"></i>TN</span><span><i style="background:${S2}"></i>TA</span></div><div id="tl"></div></div>
        <div class="panel span-4"><h3>Nature des interactions</h3><p class="desc">Signaux implicites et explicites collectés.</p><div id="types"></div></div>
        <div class="panel span-12"><div class="grid g-12" style="gap:0">
          ${[["Modèle servi", o.model_version], ["Feature store", o.feature_store_version], ["λ (MMR) en production", String(o.lambda).replace(".", ",")], ["Dernier ETL", o.last_etl ? `${o.last_etl.status} · ${new Date(o.last_etl.finished).toLocaleString("fr-FR")}` : "jamais"], ["Cache Top-K", `${o.cache.hits} hits / ${o.cache.misses} calculs`], ["Catalogue", `${o.catalog_size} ressources`]].map(([k, v]) => `<div class="span-4" style="padding:10px 6px"><div class="kicker">${k}</div><div class="mono" style="margin-top:6px;color:var(--ink)">${esc(v)}</div></div>`).join("")}
        </div></div>
      </div>`;
    gauge($("#g1"), { value: o.latency.p95_ms ?? null, target: o.latency_target_ms, label: "P95" });
    lineChart($("#tl"), { x: o.timeline.days, series: [{ name: "TN", color: S1, values: o.timeline.series.TN }, { name: "TA", color: S2, values: o.timeline.series.TA }], xFmt: (d) => d.slice(5).split("-").reverse().join("/"), yFmt: (v) => Math.round(v), height: 250 });
    const L = { open: "Ouvertures", rate: "Notes 1–5", useful: "Utile", not_useful: "Pas utile", complete: "Complétions", quiz_submit: "Mini-quiz" };
    barH($("#types"), { rows: Object.keys(L).map((k) => ({ label: L[k], value: o.interactions_by_type[k] || 0, color: S1 })), fmt: (v) => Math.round(v), labelW: 120, rowH: 32 });
  };
  await render(true);
  every(() => render(false).catch(() => {}), 6000);
}

/* 02. Performance du modèle */
const MET = ["Prec@10", "Recall@10", "nDCG@10", "HR@10", "MRR"];
async function perfView(el) {
  const p = await A(`/admin/performance?source=${src()}`);
  const T = p.offline.test_results;
  let metric = "nDCG@10";
  el.innerHTML = head("performance", `Performances <em>du modèle</em>`, `Benchmark hors ligne du notebook (OULAD, cohorte 2014J, T = 150, 1 500 inscriptions, un seul passage sur le test), puis métriques en ligne calculées sur les listes réellement servies.`)
    + `<div class="grid g-12">
      <div class="panel span-8"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><div><h3>Classement hors ligne</h3><p class="desc">Barres = moyenne · traits = IC bootstrap 95 % (nDCG). Choisissez la métrique.</p></div>
        <div class="seg" id="mseg">${MET.map((m) => `<button data-m="${m}">${m}</button>`).join("")}</div></div><div id="rank"></div></div>
      <div class="panel span-4"><h3>Protocole</h3><p class="desc">Sans fuite de données futures.</p>
        ${[["Cohorte de test", p.offline.protocol.eval_cohort], ["Validation / test", `T = ${p.offline.protocol.T_val} / ${p.offline.protocol.T_test}`], ["Inscriptions", `${p.offline.protocol.n_val} / ${p.offline.protocol.n_test}`], ["Cohortes causales", p.offline.protocol.causal_cohorts.join(", ")], ["Événements OULAD", p.offline.eda.n_events.toLocaleString("fr-FR")], ["Sparsité intra-cours", pct(p.offline.eda.sparsity_course_median, 1)], ["Gini des clics", fmt(p.offline.eda.gini, 3)], ["Poids (NCF, CBF, POP)", p.config.weights.join(" · ")]].map(([k, v]) => `<div class="stat-row"><span class="muted">${k}</span><b style="color:var(--ink)">${esc(v)}</b></div>`).join("")}</div>
      <div class="panel span-12"><h3>Tableau complet (test 2014J)</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Modèle</th>${MET.concat(["ILD", "Coverage", "Novelty"]).map((m) => `<th class="n">${m}</th>`).join("")}<th class="n">nDCG IC95</th></tr></thead>
        <tbody>${T.map((r) => `<tr class="${r["Modèle"].startsWith("Hybride final") ? "hl" : ""}"><td>${esc(r["Modèle"])}</td>${MET.concat(["ILD", "Coverage", "Novelty"]).map((m) => `<td class="n">${fmt(r[m], 4)}</td>`).join("")}<td class="n">${esc(r["nDCG IC95"])}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="panel span-6"><h3>Métriques en ligne par variante</h3><p class="desc">Vérité = ressources consultées dans les 7 jours suivant l'exposition (1 ouverture · 2 terminée/utile · 3 note ≥ 4). ${p.online.n_evaluable ?? 0} listes évaluables / ${p.online.n_lists} servies.</p><div id="online"></div></div>
      <div class="panel span-6"><h3>Démarrage à froid (hors ligne)</h3><p class="desc">Cold-start utilisateur : historique masqué, seul le cours est connu.</p><div id="cold"></div>
        <p class="desc" style="margin-top:14px">Cold-start item (T = 150) : CBF ${fmt(p.offline.cold_start_item[0]["CBF TF-IDF"], 3)} vs aléatoire ${fmt(p.offline.cold_start_item[0]["Aléatoire"], 3)} en nDCG@10 — le patron Switching est justifié.</p></div>
    </div>`;
  const draw = () => {
    $$("#mseg button").forEach((b) => b.classList.toggle("on", b.dataset.m === metric));
    const rows = [...T].sort((a, b) => b[metric] - a[metric]).map((r) => {
      const ci = metric === "nDCG@10" ? r["nDCG IC95"].replace(/[\[\]]/g, "").split(";").map((x) => parseFloat(x)) : null;
      return { label: r["Modèle"], value: r[metric], ci, color: r["Modèle"].startsWith("Hybride final") ? S1 : r["Modèle"].startsWith("Popularité récente") ? S2 : r["Modèle"].startsWith("Hybride") ? "#2E7F61" : OTHER, hl: r["Modèle"].startsWith("Hybride final") };
    });
    barH($("#rank"), { rows, fmt: (v) => fmt(v, 3), labelW: 220 });
  };
  $$("#mseg button").forEach((b) => (b.onclick = () => { metric = b.dataset.m; draw(); }));
  draw();
  const on = p.online.by_arm;
  if ((on.A?.n ?? 0) > 0 && (on.B?.n ?? 0) > 0) {
    const rows = ["Prec@K", "Recall@K", "nDCG@K", "HR@K", "MRR"].map((m) => ({ label: m, a: on.A?.[m] ?? 0, b: on.B?.[m] ?? 0, max: 1 }));
    $("#online").innerHTML = `<div class="legend"><span><i class="dot" style="background:${S2}"></i>A · popularité récente (n=${on.A?.n ?? 0})</span><span><i class="dot" style="background:${S1}"></i>B · hybride (n=${on.B?.n ?? 0})</span></div><div id="online-c"></div>`;
    dumbbell($("#online-c"), { rows, names: ["A", "B"], colors: [S2, S1] });
  } else if (Object.keys(on).length) {
    $("#online").innerHTML = `<p class="muted" style="margin-bottom:10px">Comparaison graphique masquée tant qu'une variante n'a aucune liste évaluable (n = 0) : on n'affiche pas de zéro fictif.</p><table class="tbl"><thead><tr><th></th><th class="n">A (n=${on.A?.n ?? 0})</th><th class="n">B (n=${on.B?.n ?? 0})</th></tr></thead><tbody>${["Prec@K", "Recall@K", "nDCG@K", "HR@K", "MRR"].map((m) => `<tr><td>${m}</td><td class="n">${on.A?.n ? fmt(on.A[m], 3) : "—"}</td><td class="n">${on.B?.n ? fmt(on.B[m], 3) : "—"}</td></tr>`).join("")}</tbody></table>`;
  } else $("#online").innerHTML = `<p class="muted">Aucune liste servie n'a encore été suivie d'une consultation. Ces métriques apparaîtront avec les premières interactions ${src() === "real" ? "réelles" : "simulées"}.</p>`;
  barH($("#cold"), { rows: p.offline.cold_start_user.map((r) => ({ label: r["Modèle"], value: r["nDCG@10"], color: r["Modèle"].startsWith("Hybride") ? S1 : r["Modèle"].startsWith("Popularité récente") ? S2 : OTHER })), fmt: (v) => fmt(v, 3), labelW: 220, rowH: 30 });
}

/* 03. Baseline vs Hybride */
async function baseline(el) {
  const off = await A("/admin/offline");
  const T = off.test_results, base = T.find((r) => r["Modèle"].startsWith("Popularité récente")), hyb = T.find((r) => r["Modèle"].startsWith("Hybride final")), h1 = T.find((r) => r["Modèle"].startsWith("Hybride sans"));
  let cmp = "final";
  el.innerHTML = head("baseline", `Baseline <em>vs</em> hybride`, `Comparaison directe à la meilleure baseline (popularité récente W = 7 j). L'hybride sans MMR la bat significativement ; l'hybride final échange 0,015 de nDCG contre +0,067 d'ILD et +0,045 de couverture.`)
    + `<div class="grid g-12">
      <div class="panel span-7"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px"><div><h3>Métrique par métrique</h3><p class="desc">Chaque ligne a sa propre échelle ; valeurs exactes affichées.</p></div><div class="seg" id="hseg"><button data-c="final">Hybride final λ=0,7</button><button data-c="nommr">Hybride λ=1</button></div></div>
        <div class="legend"><span><i class="dot" style="background:${S2}"></i>Popularité récente (W=7)</span><span><i class="dot" style="background:${S1}"></i><span id="hname"></span></span></div><div id="db"></div></div>
      <div class="panel span-5"><h3>Tests appariés (Wilcoxon, Holm)</h3><p class="desc">Δ nDCG@10 = A − B sur les 1 500 inscriptions de test.</p>
        <div class="tbl-wrap"><table class="tbl"><thead><tr><th>A vs B</th><th class="n">Δ</th><th class="n">p Holm</th></tr></thead><tbody>
        ${off.paired_tests.map((r) => `<tr><td>${esc(r.A.replace("Hybride ", "Hyb. "))}<br><span class="muted">vs ${esc(r.B)}</span></td><td class="n" style="color:${r.delta > 0 ? "#8FD3B4" : "#F0B27F"}">${r.delta > 0 ? "+" : ""}${fmt(r.delta, 4)}<br><span class="muted" style="font-size:11px">${esc(r.IC95)}</span></td><td class="n">${fmtP(r.p_holm)}</td></tr>`).join("")}</tbody></table></div></div>
      <div class="panel span-12"><h3>Étude d'ablation</h3><p class="desc">Chaque variante retire ou modifie une seule brique du système final.</p><div id="abl"></div></div>
    </div>`;
  const draw = () => {
    const H = cmp === "final" ? hyb : h1;
    $$("#hseg button").forEach((b) => b.classList.toggle("on", b.dataset.c === cmp));
    $("#hname").textContent = H["Modèle"];
    dumbbell($("#db"), { rows: ["Prec@10", "Recall@10", "nDCG@10", "HR@10", "MRR", "ILD", "Coverage", "Novelty"].map((m) => ({ label: m, a: base[m], b: H[m] })), names: [base["Modèle"], H["Modèle"]], colors: [S2, S1] });
  };
  $$("#hseg button").forEach((b) => (b.onclick = () => { cmp = b.dataset.c; draw(); }));
  draw();
  barH($("#abl"), { rows: off.ablation.map((r) => ({ label: r.Variante, value: r["nDCG@10"], color: r.Variante === "Hybride final" ? S1 : OTHER, hl: r.Variante === "Hybride final", note: r.delta != null ? `Δ ${fmt(r.delta, 4)} · p Holm ${fmtP(r.p_holm)} · ILD ${fmt(r.ILD, 3)} · Couv. ${fmt(r.Coverage, 3)}` : "référence" })), fmt: (v) => fmt(v, 4), labelW: 270, threshold: off.ablation[0]["nDCG@10"], thresholdLabel: "hybride final" });
}

/* 04. Diversité et couverture */
async function diversity(el) {
  const p = await A(`/admin/performance?source=${src()}`);
  const T = p.offline.test_results;
  let m = "ILD";
  el.innerHTML = head("diversity", `Couverture, nouveauté et <em>ILD</em>`, "Diversité intra-liste (ILD, cosinus TF-IDF), couverture du catalogue et nouveauté (−log₂ p(i)) : garde-fous contre la concentration des recommandations.")
    + srcNotice() + `<div class="grid g-12">
      <div class="panel span-7"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px"><div><h3>Hors ligne (OULAD, test)</h3><p class="desc">Choisissez l'indicateur.</p></div><div class="seg" id="dseg">${["ILD", "Coverage", "Novelty"].map((x) => `<button data-m="${x}">${x}</button>`).join("")}</div></div><div id="dv"></div></div>
      <div class="panel span-5"><h3>En ligne — listes servies</h3><p class="desc">Par variante, sur les expositions ${src() === "real" ? "réelles" : "simulées"} journalisées.</p><div id="live"></div></div>
      <div class="panel span-12"><h3>Exposition par catégorie (en ligne)</h3><p class="desc">Part des expositions par type, thème et langue, variante A vs B.</p><div class="seg" id="eseg" style="margin-bottom:12px"><button data-k="activity_type">Type</button><button data-k="theme">Thème</button><button data-k="lang">Langue</button></div><div class="legend"><span><i class="dot" style="background:${S2}"></i>A · popularité récente</span><span><i class="dot" style="background:${S1}"></i>B · hybride</span></div><div id="exp"></div></div>
    </div>`;
  const draw = () => { $$("#dseg button").forEach((b) => b.classList.toggle("on", b.dataset.m === m)); barH($("#dv"), { rows: [...T].sort((a, b) => b[m] - a[m]).map((r) => ({ label: r["Modèle"], value: r[m], color: r["Modèle"].startsWith("Hybride final") ? S1 : r["Modèle"].startsWith("Popularité récente") ? S2 : OTHER, hl: r["Modèle"].startsWith("Hybride final") })), fmt: (v) => fmt(v, 3), labelW: 220 }); };
  $$("#dseg button").forEach((b) => (b.onclick = () => { m = b.dataset.m; draw(); }));
  draw();
  const b = p.beyond.by_arm;
  if (!Object.keys(b).length) { $("#live").innerHTML = `<p class="muted">Aucune exposition journalisée.</p>`; $("#exp").innerHTML = `<p class="muted">—</p>`; return; }
  $("#live").innerHTML = `<table class="tbl"><thead><tr><th></th><th class="n">A</th><th class="n">B</th></tr></thead><tbody>${["ILD", "Coverage", "Novelty", "n_lists"].map((k) => `<tr><td>${k === "n_lists" ? "Listes" : k}</td><td class="n">${k === "n_lists" ? b.A?.[k] ?? 0 : fmt(b.A?.[k], 3)}</td><td class="n">${k === "n_lists" ? b.B?.[k] ?? 0 : fmt(b.B?.[k], 3)}</td></tr>`).join("")}</tbody></table>`;
  let key = "activity_type";
  const ex = p.beyond.exposure;
  const drawE = () => { $$("#eseg button").forEach((x) => x.classList.toggle("on", x.dataset.k === key)); const cats = [...new Set([...Object.keys(ex.A?.[key] || {}), ...Object.keys(ex.B?.[key] || {})])]; shares($("#exp"), { categories: cats, groups: [{ name: "A", color: S2, shares: ex.A?.[key] || {} }, { name: "B", color: S1, shares: ex.B?.[key] || {} }] }); };
  $$("#eseg button").forEach((x) => (x.onclick = () => { key = x.dataset.k; drawE(); }));
  drawE();
}

/* 05. MMR Control Center */
async function mmr(el) {
  const o = await A("/admin/offline");
  const h = await api("/health");
  let lam = h.lambda;
  el.innerHTML = head("mmr", `MMR <em>Control Center</em>.`, "Faites varier λ : le moteur recalcule en direct les listes (variante B) de toute la population sélectionnée, et les courbes du notebook situent ce choix sur le compromis pertinence / diversité.")
    + srcNotice() + `<div class="grid g-12">
      <div class="panel span-5"><div class="kicker">i* = argmax [ λ·s(i) − (1−λ)·max sim(i, j) ]</div>
        <div class="lambda-val" id="lv" style="margin-top:18px">0,70</div>
        <div class="slider-wrap"><input type="range" class="organic" id="lam" min="0" max="1" step="0.05" value="${lam}"></div>
        <div style="display:flex;justify-content:space-between" class="kicker"><span>diversité</span><span>pertinence</span></div>
        <div style="display:flex;gap:10px;margin-top:22px;flex-wrap:wrap"><button class="btn small" id="apply">Appliquer en production</button><button class="btn ghost small" id="reset">Revenir à 0,7 (validé)</button></div>
        <p class="desc" style="margin-top:14px" id="prod"></p></div>
      <div class="panel span-7"><h3>Effet en direct</h3><p class="desc" id="pop"></p><div class="grid g-12" id="kpis"></div></div>
      <div class="panel span-4"><h3>nDCG@10 vs λ</h3><p class="desc">Notebook · test (trait plein) et validation (pointillés).</p><div id="c1"></div></div>
      <div class="panel span-4"><h3>ILD vs λ</h3><p class="desc">Diversité intra-liste hors ligne.</p><div id="c2"></div></div>
      <div class="panel span-4"><h3>Coverage vs λ</h3><p class="desc">Couverture du catalogue hors ligne.</p><div id="c3"></div></div>
      <div class="panel span-6"><h3>Liste d'exemple au λ choisi</h3><p class="desc" id="sname"></p><div id="sample"></div></div>
      <div class="panel span-6"><h3>Types exposés au λ choisi</h3><p class="desc">Sur l'ensemble des listes recalculées.</p><div id="types"></div></div>
    </div>`;
  let seq = 0;
  const update = async () => {
    const my = ++seq;
    $("#lv").textContent = lam.toFixed(2).replace(".", ",");
    ["c1", "c2", "c3"].forEach((id, i) => lambdaCurve($("#" + id), { points: o.mmr_sensitivity_test, val: o.mmr_sensitivity_val, metric: ["nDCG@10", "ILD", "Coverage"][i], color: [S1, S3, S2][i], current: lam, label: ["nDCG@10", "ILD", "Coverage"][i] }));
    const r = await A(`/admin/mmr?lam=${lam}&source=${src()}`);
    if (my !== seq) return;
    $("#pop").textContent = `Population : ${r.population} — ${r.n_users} liste${r.n_users > 1 ? "s" : ""} recalculée${r.n_users > 1 ? "s" : ""}.`;
    const k = [["ILD", r.live.ILD, r.live_lambda1.ILD], ["Coverage", r.live.Coverage, r.live_lambda1.Coverage], ["Novelty", r.live.Novelty, r.live_lambda1.Novelty], ["Recouvrement λ=1", r.overlap_with_lambda1, 1]];
    $("#kpis").innerHTML = k.map(([n, v, ref]) => `<div class="span-6" style="padding:8px 0"><div class="kicker">${n}</div><div class="num" style="font-size:44px;color:var(--ink)">${fmt(v, 3)}</div><div class="muted" style="font-size:12.5px">${n.startsWith("Recouvrement") ? "part des items communs avec λ = 1" : `λ = 1 : ${fmt(ref, 3)} (${v >= ref ? "+" : ""}${fmt(v - ref, 3)})`}</div></div>`).join("")
      + (r.oulad_replay ? `<div class="span-12 muted" style="font-size:12.5px">Moteur OULAD exporté (200 inscriptions 2014J) : ILD ${fmt(r.oulad_replay.ILD, 3)} · ${r.oulad_replay.Coverage_items} ressources distinctes.</div>` : "");
    $("#sname").textContent = r.sample ? "Premier profil de la population" : "";
    $("#sample").innerHTML = r.sample ? `<table class="tbl"><tbody>${r.sample.map((s, i) => `<tr><td class="n" style="width:30px">${i + 1}</td><td style="color:var(--ink)">${esc(s.title)}</td><td>${esc(s.type)}</td><td>${esc(s.theme)}</td><td>${s.diversity_pick ? '<span class="chip ok">MMR</span>' : ""}</td></tr>`).join("")}</tbody></table>` : "";
    const ty = r.exposure.activity_type;
    barH($("#types"), { rows: Object.entries(ty).map(([t, v]) => ({ label: t, value: v, color: S3 })), fmt: (v) => (100 * v).toFixed(0) + " %", labelW: 110, rowH: 30 });
    $("#prod").textContent = `λ en production : ${String(r.production_lambda).replace(".", ",")}. Valeur validée par le notebook : 0,7 (plus petite valeur gardant ≥ 95 % du nDCG@10 de λ = 1).`;
  };
  let t;
  $("#lam").oninput = (e) => { lam = +e.target.value; $("#lv").textContent = lam.toFixed(2).replace(".", ","); clearTimeout(t); t = setTimeout(update, 160); };
  $("#apply").onclick = async () => { await A("/admin/mmr/apply", { method: "POST", body: { lam } }); toast(`λ = ${lam} appliqué en production (cache invalidé).`); update(); };
  $("#reset").onclick = async () => { lam = 0.7; $("#lam").value = 0.7; await A("/admin/mmr/apply", { method: "POST", body: { lam } }); toast("λ revenu à la valeur validée 0,7."); update(); };
  await update();
}

/* 06. Causalité */
async function causal(el) {
  const o = await A("/admin/offline");
  const c = o.causal;
  el.innerHTML = head("causal", `Analyse causale et <em>carte du modèle</em>`, "PSM 1:1 intra-cours (caliper 0,2σ), IPW Hájek, E-values, T-Learner et contrôle négatif. Selon la règle fixée avant estimation, la composante causale reste désactivée (η = 0).")
    + `<div class="grid g-12">
      <div class="panel span-8"><h3>ATT apparié par type de ressource</h3><p class="desc">Réussite finale, cohortes 2013B–2014B, IC bootstrap 95 %. Le carré orange est le placebo « homepage ».</p><div id="fp"></div></div>
      <div class="panel span-4"><h3>Décision</h3><div class="notice" style="margin-top:12px">${esc(c.decision)}</div>
        <div class="stat-row"><span class="muted">Contrôle négatif</span><b style="color:#F0B27F">+${fmt(c.negative_control.att, 3)}</b></div>
        <div class="stat-row"><span class="muted">E-values</span><b style="color:var(--ink)">${fmt(Math.min(...c.psm.map((r) => r.evalue)), 2)} – ${fmt(Math.max(...c.psm.map((r) => r.evalue)), 2)}</b></div>
        <div class="stat-row"><span class="muted">max|SMD| < 0,10</span><b style="color:var(--ink)">${c.psm.filter((r) => r.max_smd_apres < .1).length} / ${c.psm.length} types</b></div>
        <div class="stat-row"><span class="muted">η servi</span><b style="color:var(--ink)">${fmt(c.eta ?? 0, 2)}</b></div>
        ${c.sigma_c != null ? `<div class="stat-row"><span class="muted">σ<sub>c</sub> (validation)</span><b style="color:var(--ink)">${fmt(c.sigma_c, 4)}</b></div>` : ""}</div>
      ${c.criteria ? `<div class="panel span-12"><h3>Règle de validité pré-spécifiée, type par type</h3><p class="desc">${c.criteria_definition.map(esc).join(" · ")}. Une estimation n'est retenue que si les quatre critères sont vrais.</p><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Type</th><th class="n">(1) max|SMD|</th><th class="n">(2) appariés</th><th class="n">(3) ATT [IC95]</th><th class="n">(4) placebo</th><th class="n">IPW Hájek [IC95]</th><th class="n">ATT J60 [IC95]</th><th class="n">T-L. Q5 − Q1</th><th>Décision</th></tr></thead><tbody>${c.psm.map((r) => { const k = c.criteria.find((x) => x.type === r.type) || {}; const ok = (b) => `<span style="color:${b ? "#8FD3B4" : "#F0B27F"}">${b ? "✓" : "✗"}</span>`; return `<tr><td>${esc(r.type)}</td><td class="n">${fmt(r.max_smd_apres, 3)} ${ok(k.c1_smd_lt_0_10)}</td><td class="n">${pct(r.pct_apparies, 1)} ${ok(k.c2_matched_ge_90pct)}</td><td class="n">${fmt(r.att, 3)} [${fmt(r.ic95[0], 3)} ; ${fmt(r.ic95[1], 3)}] ${ok(k.c3_ci_excludes_0)}</td><td class="n">${ok(k.c4_negative_control_ns)}</td><td class="n">${fmt(r.att_ipw, 3)} [${fmt(r.ic95_ipw[0], 3)} ; ${fmt(r.ic95_ipw[1], 3)}]</td><td class="n">${esc(r.j60_att_ic95)}</td><td class="n">${fmt(r.tlearner_q5_q1, 3)} <span class="muted">${esc(r.tlearner_q5_q1_ic95)}</span></td><td>${esc(r.decision)}</td></tr>`; }).join("")}</tbody></table></div>
        <p class="desc" style="margin-top:10px">Contrôle négatif (visites homepage, sans effet plausible) : ATT ${fmt(c.negative_control.att, 3)} [${fmt(c.negative_control.ic95[0], 3)} ; ${fmt(c.negative_control.ic95[1], 3)}], max|SMD| ${fmt(c.negative_control.max_smd_apres, 3)} — un effet significatif signale un confondant latent (motivation, engagement) que l'appariement ne neutralise pas.</p></div>` : ""}
      ${c.eta_validation ? `<div class="panel span-12"><h3>Variante causale exploratoire (non servie)</h3><p class="desc">s = pertinence + η · c(u,i) / σ<sub>c</sub>, évaluée en validation puis en ablation test (η = ${fmt(c.eta_exploratory, 2)}). Ces chiffres décrivent le notebook ; ils n'activent rien.</p><div class="tbl-wrap"><table class="tbl"><thead><tr><th class="n">η</th><th class="n">nDCG@10 (val)</th><th class="n">HR@10 (val)</th><th class="n">ILD (val)</th></tr></thead><tbody>${c.eta_validation.map((r) => `<tr class="${r["η"] === 0 ? "hl" : ""}"><td class="n">${fmt(r["η"], 2)}</td><td class="n">${fmt(r["nDCG@10"], 4)}</td><td class="n">${fmt(r["HR@10"], 3)}</td><td class="n">${fmt(r.ILD, 3)}</td></tr>`).join("")}</tbody></table></div>
        <p class="desc" style="margin-top:10px">Ablation test : Δ nDCG@10 = ${fmt(c.exploratory_ablation.delta, 4)} ${esc(c.exploratory_ablation.IC95)}, p Holm ${fmtP(c.exploratory_ablation.p_holm)} — l'IC bootstrap de la différence moyenne inclut 0 : aucun gain démontré.</p></div>` : ""}
      ${o.unavailable?.length ? `<div class="panel span-12"><h3>Indicateurs indisponibles</h3><p class="desc">Non produits par le notebook : affichés comme tels, jamais estimés.</p><div class="tbl-wrap"><table class="tbl"><tbody>${o.unavailable.map((u) => `<tr><td style="width:340px;color:var(--ink)">${esc(u.metric)}</td><td>${esc(u.reason)}</td></tr>`).join("")}</tbody></table></div></div>` : ""}
      <div class="panel span-12"><h3>Carte du modèle</h3><div class="tbl-wrap"><table class="tbl"><tbody>
        ${[["Nom et version", "Hybride Piste 5 — oulad_t150_v1 (servi en ligne : m2sie_vN, hyperparamètres figés)"], ["Usage prévu", "Recommander 10 ressources non encore consultées comme aide à la navigation pédagogique"], ["Hors périmètre", "Évaluer ou noter un étudiant ; affirmer qu'une ressource « garantit la réussite »"], ["Données", "OULAD 2013–2014 (hors ligne) ; interactions M2 SIE TN/TA consenties et pseudonymisées (en ligne)"], ["Performances (test 2014J)", "nDCG@10 = 0,3490 · HR@10 = 0,9773 · ILD = 0,8565 · Coverage = 0,2623"], ["Équité", "Aucun écart d'Equal Opportunity significatif après Holm ; écart de longue traîne lié à l'âge, aussi présent sous popularité brute"], ["Limites", "Domaine OULAD (anglais) ≠ M2 SIE ; catalogue terrain réduit ; données terrain à interpréter séparément du benchmark"]].map(([k, v]) => `<tr><td style="width:220px;color:var(--ink)">${k}</td><td>${v}</td></tr>`).join("")}
      </tbody></table></div></div>
    </div>`;
  const rows = c.psm.map((r) => ({ label: r.type, est: r.att, lo: r.ic95[0], hi: r.ic95[1], color: S1, note: `SMD après ${fmt(r.max_smd_apres, 3)} · E-value ${fmt(r.evalue, 2)} · ${r.decision}` }));
  rows.push({ label: "homepage (placebo)", est: c.negative_control.att, lo: c.negative_control.ic95[0], hi: c.negative_control.ic95[1], color: S2, hl: true, note: "Contrôle négatif : effet significatif ⇒ confondant latent" });
  forest($("#fp"), { rows });
}

/* 07. Impact éducatif */
async function impact(el) {
  const r = await A(`/admin/impact?source=${src()}`);
  const I = r.impact.by_cohort;
  el.innerHTML = head("impact", `Impact <em>pédagogique</em>`, "Complétion des ressources recommandées, progression aux mini-quiz, diversité disciplinaire, satisfaction déclarée : indicateurs ventilés par cohorte avec détection du piège du clic.") + srcNotice()
    + (Object.keys(I).length ? `<div class="grid g-12" id="imp"></div>` : empty("Les indicateurs pédagogiques se calculent dès les premières consultations, notes et quiz des étudiants consentants."));
  if (!Object.keys(I).length) return;
  const M = [["completion_recommended", "Complétion des ressources recommandées", pct], ["quiz_mean", "Score moyen aux mini-quiz", (v) => fmt(v, 1)], ["quiz_progression", "Progression aux quiz (dernier − premier)", (v) => (v > 0 ? "+" : "") + fmt(v, 1)], ["themes_per_user", "Thèmes explorés par étudiant", (v) => fmt(v, 2)], ["satisfaction", "Satisfaction déclarée (1–5)", (v) => fmt(v, 2)], ["useful_share", "Part « utile »", pct], ["dwell_median_s", "Temps médian de consultation", (v) => fmt(v / 60, 1) + " min"]];
  $("#imp").innerHTML = M.map(([k, l, f]) => `<div class="panel span-4 kpi"><div class="kicker">${l}</div><div style="display:flex;gap:22px;align-items:baseline;margin-top:10px">${["TN", "TA"].map((c, i) => `<div><span class="kicker" style="color:${[S1, S2][i]}">${c}</span><div class="num" style="font-size:40px;color:var(--ink)">${I[c]?.[k] != null ? f(I[c][k]) : "—"}</div></div>`).join("")}<div><span class="kicker">Tous</span><div class="num" style="font-size:28px;color:var(--ink-2)">${I["Tous"]?.[k] != null ? f(I["Tous"][k]) : "—"}</div></div></div></div>`).join("")
    + `<div class="panel span-4 kpi"><div class="kicker">Piège du clic</div><b>${r.impact.click_trap.users}</b><div class="foot">étudiant(s) détecté(s) · règle du notebook : ${esc(r.impact.click_trap.rule)}. Leurs clics répétés reçoivent le poids minimal w = 1.</div></div>`;
}

/* 08. Équité TN vs TA */
async function cohorts(el) {
  const r = await A(`/admin/impact?source=${src()}`);
  const f = r.fairness;
  el.innerHTML = head("cohorts", `Équité <em>TN vs TA</em>`, "Equal opportunity (HR@K en ligne), statistical parity (part de longue traîne exposée) et exposition par langue et thème entre Temps Normal et Temps Aménagé.") + srcNotice()
    + `<div class="grid g-12">
      <div class="panel span-6"><h3>Equal opportunity — HR@K</h3><p class="desc">Par étudiant : part de ses listes contenant au moins une ressource ensuite consultée.</p><div id="eo"></div><p class="desc" id="eo_t" style="margin-top:10px"></p></div>
      <div class="panel span-6"><h3>Statistical parity — longue traîne</h3><p class="desc">Par étudiant : part de ses expositions hors des 20 % de ressources les plus consultées.</p><div id="lt"></div><p class="desc" id="lt_t" style="margin-top:10px"></p></div>
      <div class="panel span-12"><h3>Exposition par langue et par thème</h3><div class="seg" id="kseg" style="margin:8px 0 12px"><button data-k="lang">Langue</button><button data-k="theme">Thème</button><button data-k="activity_type">Type</button></div><div class="legend"><span><i class="dot" style="background:${S1}"></i>TN</span><span><i class="dot" style="background:${S2}"></i>TA</span></div><div id="ex"></div></div>
      <div class="panel span-12"><h3>Audit hors ligne (OULAD, hybride final)</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Attribut</th><th>Indicateur</th><th class="n">A</th><th class="n">B</th><th class="n">Écart</th><th class="n">p Holm</th></tr></thead><tbody>${r.offline_fairness.map((x) => `<tr class="${x.p_holm < .05 ? "hl" : ""}"><td>${esc(x.attribut)}</td><td>${esc(x.indicateur)}</td><td class="n">${fmt(x.A, 3)}</td><td class="n">${fmt(x.B, 3)}</td><td class="n">${fmt(x.ecart, 3)}</td><td class="n">${fmtP(x.p_holm)}</td></tr>`).join("")}</tbody></table></div></div>
    </div>`;
  const eo = f.equal_opportunity, lt = f.longtail;
  if (Object.keys(eo).length) barH($("#eo"), { rows: ["TN", "TA"].filter((c) => eo[c] != null).map((c, i) => ({ label: c, value: eo[c], color: c === "TN" ? S1 : S2 })), max: 1, fmt: (v) => pct(v, 1), labelW: 60 }); else $("#eo").innerHTML = `<p class="muted">Pas encore de liste évaluable.</p>`;
  if (Object.keys(lt).length) barH($("#lt"), { rows: ["TN", "TA"].filter((c) => lt[c] != null).map((c) => ({ label: c, value: lt[c], color: c === "TN" ? S1 : S2 })), max: 1, fmt: (v) => pct(v, 1), labelW: 60 }); else $("#lt").innerHTML = `<p class="muted">Aucune exposition.</p>`;
  const gapTxt = (t) => !t || t.gap == null ? `Écart TN − TA : effectifs insuffisants (TN ${t?.n_TN ?? 0}, TA ${t?.n_TA ?? 0} étudiants ; 2 minimum par cohorte).` : `Écart TN − TA = ${fmt(t.gap, 3)} [${fmt(t.ic95[0], 3)} ; ${fmt(t.ic95[1], 3)}], permutation p = ${fmtP(t.p_perm)} · ${t.n_TN} TN / ${t.n_TA} TA. ${t.p_perm < .05 ? "Écart significatif : à examiner." : "Pas d'écart significatif (ce n'est pas une preuve d'égalité)."}`;
  $("#eo_t").textContent = gapTxt(f.tests?.equal_opportunity);
  $("#lt_t").textContent = gapTxt(f.tests?.longtail);
  let key = "lang";
  const draw = () => { $$("#kseg button").forEach((b) => b.classList.toggle("on", b.dataset.k === key)); const E = f.exposure_by_cohort; if (!Object.keys(E).length) return ($("#ex").innerHTML = `<p class="muted">—</p>`); const cats = [...new Set([...Object.keys(E.TN?.[key] || {}), ...Object.keys(E.TA?.[key] || {})])]; shares($("#ex"), { categories: cats, groups: [{ name: "TN", color: S1, shares: E.TN?.[key] || {} }, { name: "TA", color: S2, shares: E.TA?.[key] || {} }], labelFmt: (c) => ({ fr: "Français", en: "Anglais", ar: "Arabe" }[c] || c) }); };
  $$("#kseg button").forEach((b) => (b.onclick = () => { key = b.dataset.k; draw(); }));
  draw();
}

/* 09. Test A/B */
async function ab(el) {
  const r = await A(`/admin/abtest?source=${src()}`);
  let m = 0;
  el.innerHTML = head("ab", `Test A/B <em>(variante A vs B)</em>`, `${esc(r.design)}. Unité statistique : l'étudiant. Test t de Welch, p-value et d de Cohen ; contrôle du déséquilibre d'échantillon (SRM).`) + srcNotice()
    + (r.metrics.length ? `<div class="grid g-12">
      <div class="panel kpi span-3"><div class="kicker">Variante A · baseline</div><b style="color:${S2}">${r.n.A}</b><div class="foot">popularité récente W = 7 j</div></div>
      <div class="panel kpi span-3"><div class="kicker">Variante B · hybride</div><b style="color:${S1}">${r.n.B}</b><div class="foot">CBF + popularité + MMR</div></div>
      <div class="panel kpi span-3"><div class="kicker">SRM (χ²)</div><b>${r.srm_p != null ? fmtP(r.srm_p) : "—"}</b><div class="foot">${r.srm_p != null && r.srm_p < .01 ? "déséquilibre suspect" : "répartition conforme"}</div></div>
      <div class="panel kpi span-3" id="verdict"></div>
      <div class="panel span-12"><div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:10px"><div><h3>Distribution par étudiant</h3><p class="desc">Chaque point est un étudiant ; le trait marque la moyenne.</p></div><div class="seg" id="mseg">${r.metrics.map((x, i) => `<button data-i="${i}">${esc(x.metric)}</button>`).join("")}</div></div><div id="st"></div></div>
      <div class="panel span-12"><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Métrique</th><th class="n">A</th><th class="n">B</th><th class="n">n A / B</th><th class="n">B − A [IC95 bootstrap]</th><th class="n">t</th><th class="n">p</th><th class="n">p Holm</th><th class="n">d de Cohen</th><th class="n">d détectable</th></tr></thead><tbody>${r.metrics.map((x) => `<tr class="${x.p_holm != null && x.p_holm < .05 ? "hl" : ""}"><td>${esc(x.metric)}</td><td class="n">${fmt(x.A_mean, 3)}</td><td class="n">${fmt(x.B_mean, 3)}</td><td class="n">${x.n_A} / ${x.n_B}</td><td class="n">${x.A_mean != null && x.B_mean != null ? fmt(x.B_mean - x.A_mean, 3) : "—"}${x.diff_ic95 ? ` <span class="muted">[${fmt(x.diff_ic95[0], 3)} ; ${fmt(x.diff_ic95[1], 3)}]</span>` : ""}</td><td class="n">${fmt(x.t, 2)}</td><td class="n">${fmtP(x.p)}</td><td class="n">${fmtP(x.p_holm)}</td><td class="n">${fmt(x.cohen_d, 2)}</td><td class="n">${x.mde_d != null ? "≥ " + fmt(x.mde_d, 2) : "—"}</td></tr>`).join("")}</tbody></table></div>
        <p class="desc" style="margin-top:12px">Lecture : « d détectable » est l'effet minimal détectable (α = 5 %, puissance 80 %) avec les effectifs actuels. Holm corrige la multiplicité des 4 métriques. Un résultat non significatif n'est pas une preuve d'équivalence.</p></div>
      <div class="panel span-12"><h3>Effet de la variante B par cohorte</h3><p class="desc">La variante hybride profite-t-elle autant aux étudiants TN qu'aux étudiants TA ? Différence B − A dans chaque cohorte, IC bootstrap 95 %.</p><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Métrique</th><th>Cohorte</th><th class="n">n A / B</th><th class="n">A</th><th class="n">B</th><th class="n">B − A [IC95]</th></tr></thead><tbody>${(r.by_cohort || []).map((x) => `<tr><td>${esc(x.metric)}</td><td><span style="color:${x.cohort === "TN" ? S1 : S2}">${x.cohort}</span></td><td class="n">${x.n_A} / ${x.n_B}</td><td class="n">${fmt(x.A_mean, 3)}</td><td class="n">${fmt(x.B_mean, 3)}</td><td class="n">${fmt(x.diff, 3)}${x.diff_ic95 ? ` <span class="muted">[${fmt(x.diff_ic95[0], 3)} ; ${fmt(x.diff_ic95[1], 3)}]</span>` : ""}</td></tr>`).join("")}</tbody></table></div>
        <p class="desc" style="margin-top:12px">Pourquoi un A/B et non un bandit : ${esc(r.why_not_bandit || "")}</p></div>
    </div>` : empty("L'A/B test démarre automatiquement : chaque étudiant est affecté à A ou B à l'inscription. Les statistiques apparaîtront dès les premières expositions."));
  if (!r.metrics.length) return;
  const draw = () => {
    const x = r.metrics[m];
    $$("#mseg button").forEach((b) => b.classList.toggle("on", +b.dataset.i === m));
    strip($("#st"), { groups: [{ name: "A · baseline", color: S2, values: x.A_values }, { name: "B · hybride", color: S1, values: x.B_values }], fmt: (v) => (x.metric === "Note moyenne" ? fmt(v, 2) : pct(v)), max: x.metric === "Note moyenne" ? 5 : 1 });
    const sig = x.p != null && x.p < .05;
    $("#verdict").innerHTML = `<div class="kicker">${esc(x.metric)}</div><b style="font-size:40px">${x.p != null ? "p = " + fmtP(x.p) : "—"}</b><div class="foot">${x.p == null ? "effectifs insuffisants" : sig ? `différence significative (α = 5 %), d = ${fmt(x.cohen_d, 2)}` : `non significatif, d = ${fmt(x.cohen_d, 2)}`}</div>`;
  };
  $$("#mseg button").forEach((b) => (b.onclick = () => { m = +b.dataset.i; draw(); }));
  draw();
}

/* 10. Monitoring API */
let lastLoad = "";
async function apiMon(el) {
  el.innerHTML = head("api", `Monitoring API <em>(&lt; 100 ms)</em>`, "Latence serveur par point d'accès (middleware), temps moteur seul, cache Top-K et test de charge HTTP depuis le navigateur.")
    + `<div class="grid g-12" id="am"></div>`;
  const render = async () => {
    const r = await A("/admin/api");
    const rec = r.recommend, E = r.endpoints;
    $("#am").innerHTML = `
      <div class="panel span-4" style="padding:14px 18px"><div class="kicker">/recommend · P95 serveur</div><div id="g"></div></div>
      <div class="panel kpi span-4"><div class="kicker">Moyenne /recommend</div><b>${rec.mean_ms != null ? fmt(rec.mean_ms, 2) : "—"}<small>ms</small></b><div class="foot">moteur seul : moy. ${ms(r.engine_only.mean_ms)} · P95 ${ms(r.engine_only.p95_ms)} · ${rec.n} requêtes</div></div>
      <div class="panel kpi span-4"><div class="kicker">Cache Top-K · ${esc(r.cache_scope || "")}</div><b>${r.cache.hits + r.cache.misses ? Math.round((100 * r.cache.hits) / (r.cache.hits + r.cache.misses)) : 0}<small>% hits</small></b><div class="foot">${r.cache.hits} hits · ${r.cache.misses} calculs · ${r.cache_size} entrées · ${r.requests_total} requêtes journalisées (tous workers), ${r.errors_total} erreurs 5xx</div></div>
      <div class="panel span-7"><h3>Distribution des latences /recommend</h3><p class="desc">En orange : au-delà du seuil de 100 ms.</p><div id="hist"></div></div>
      <div class="panel span-5"><h3>Test de charge</h3><p class="desc">Requêtes /recommend réelles (avec en-têtes d'authentification), 8 en parallèle, sur des étudiants ${src() === "real" ? "réels" : "simulés"} ou les profils OULAD si disponibles.</p>
        <div style="display:flex;gap:10px;align-items:center"><select class="input" id="n" style="width:110px;background:transparent;color:var(--ink)"><option>100</option><option selected>300</option><option>1000</option></select><button class="btn small" id="go">Lancer</button></div><div id="lt" style="margin-top:16px">${lastLoad}</div></div>
      <div class="panel span-12"><h3>Par point d'accès</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Route</th><th class="n">n</th><th class="n">moyenne</th><th class="n">P50</th><th class="n">P95</th><th class="n">P99</th><th class="n">max</th><th>vs 100 ms</th></tr></thead><tbody>
        ${Object.entries(E).sort((a, b) => b[1].n - a[1].n).map(([p, v]) => `<tr class="${p === "/recommend/{user_id}" ? "hl" : ""}"><td class="mono" style="font-size:12px">${esc(p)}</td><td class="n">${v.n}</td><td class="n">${fmt(v.mean_ms, 2)}</td><td class="n">${fmt(v.p50_ms, 2)}</td><td class="n">${fmt(v.p95_ms, 2)}</td><td class="n">${fmt(v.p99_ms, 2)}</td><td class="n">${fmt(v.max_ms, 1)}</td><td>${v.p95_ms < 100 ? '<span class="chip ok">sous le seuil</span>' : '<span class="chip warn">au-dessus</span>'}</td></tr>`).join("")}</tbody></table></div>
        <p class="desc" style="margin-top:12px">Référence notebook (en processus, 1 000 appels) : P95 ${ms(r.offline_inprocess["avec historique"].p95_ms)} avec historique, ${ms(r.offline_inprocess["cold-start"].p95_ms)} en cold-start. Les routes d'administration (ETL, simulation) ne sont pas soumises au seuil.</p></div>`;
    gauge($("#g"), { value: rec.p95_ms, target: r.target_ms, label: "P95" });
    if (rec.histogram.length) histogram($("#hist"), { labels: rec.bins, counts: rec.histogram, color: S1, thresholdIndex: 6 }); else $("#hist").innerHTML = `<p class="muted">Aucune requête /recommend encore.</p>`;
    $("#go").onclick = loadTest;
  };
  const loadTest = async () => {
    const N = +$("#n").value;
    $("#lt").innerHTML = `<p class="muted">Préparation…</p>`;
    const logs = await A(`/admin/logs?source=${src()}&kind=exposures&limit=500`);
    let ids = [...new Set(logs.rows.map((r) => r.pseudo_id))];
    const h = await api("/health");
    if (!ids.length && h.oulad_artifacts === "present") ids = Array.from({ length: 50 }, (_, i) => `oulad-${30000 + i}`);
    if (!ids.length) return ($("#lt").innerHTML = `<p class="muted">Aucun utilisateur disponible : générez des agents simulés (section ETL) ou attendez les premiers étudiants.</p>`);
    const times = [];
    let i = 0;
    const worker = async () => { while (i < N) { const id = ids[i++ % ids.length]; const t0 = performance.now(); await A(`/recommend/${id}?k=10`).catch(() => {}); times.push(performance.now() - t0); } };
    $("#lt").innerHTML = `<p class="muted">${N} requêtes en cours…</p>`;
    const T0 = performance.now();
    await Promise.all(Array.from({ length: 8 }, worker));
    const dur = (performance.now() - T0) / 1000;
    times.sort((a, b) => a - b);
    const mean = times.reduce((a, b) => a + b, 0) / times.length, p95 = times[Math.floor(.95 * (times.length - 1))];
    lastLoad = `<table class="tbl"><tbody><tr><td>Requêtes</td><td class="n">${times.length} en ${fmt(dur, 1)} s (${Math.round(times.length / dur)} req/s)</td></tr><tr><td>Aller-retour moyen</td><td class="n">${ms(mean)}</td></tr><tr class="hl"><td>Aller-retour P95</td><td class="n">${ms(p95)} ${p95 < 100 ? "✓" : "✗"}</td></tr></tbody></table><p class="desc" style="margin-top:8px">Mesuré le ${new Date().toLocaleTimeString("fr-FR")} · appels avec jeton administrateur, non journalisés comme expositions étudiantes.</p>`;
    $("#lt").innerHTML = lastLoad;
    setTimeout(render, 2500);
  };
  await render();
  every(() => { if (!document.activeElement || document.activeElement.id !== "n") render().catch(() => {}); }, 10000);
}

/* 11. Journal des traces */
async function logs(el) {
  let kind = "events", off = 0, et = "";
  el.innerHTML = head("logs", `Journal des <em>interactions et requêtes</em>`, "Traces horodatées des interactions, des expositions (version du modèle, λ, rang, score, latence) et des requêtes HTTP, avec identifiants pseudonymisés.") + srcNotice()
    + `<div class="panel"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-bottom:12px">
      <div class="seg" id="kseg"><button data-k="events">Interactions</button><button data-k="exposures">Expositions</button><button data-k="requests">Requêtes HTTP</button></div>
      <select class="input" id="et" style="width:200px;background:transparent;color:var(--ink)"><option value="">tous les événements</option>${["open", "close", "rate", "useful", "not_useful", "complete", "quiz_submit"].map((x) => `<option>${x}</option>`).join("")}</select></div>
      <div class="tbl-wrap logbox" id="lg"></div><div class="pager"><span id="pg"></span><button class="btn ghost small" id="prev">←</button><button class="btn ghost small" id="next">→</button></div></div>`;
  const render = async () => {
    $$("#kseg button").forEach((b) => b.classList.toggle("on", b.dataset.k === kind));
    $("#et").style.display = kind === "events" ? "" : "none";
    const r = await A(`/admin/logs?source=${src()}&kind=${kind}&limit=40&offset=${off}${et ? "&event_type=" + et : ""}`);
    const cols = kind === "events" ? ["ts", "pseudo_id", "cohort", "event_type", "title", "value", "dwell_sec", "rank", "rec_id"] : kind === "exposures" ? ["ts", "rec_id", "pseudo_id", "rank", "title", "score", "arm", "model_version", "lam", "latency_ms", "cache_hit"] : ["ts", "method", "path", "status", "ms"];
    $("#lg").innerHTML = r.rows.length ? `<table class="tbl"><thead><tr>${cols.map((c) => `<th>${c}</th>`).join("")}</tr></thead><tbody>${r.rows.map((x) => `<tr>${cols.map((c) => `<td class="${typeof x[c] === "number" ? "n" : ""}" style="${c === "title" ? "color:var(--ink);max-width:280px" : ""}">${c === "ts" ? esc(x[c].replace("T", " ").slice(0, 19)) : typeof x[c] === "number" && !Number.isInteger(x[c]) ? fmt(x[c], 2) : esc(x[c] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody></table>` : `<p class="muted">Aucune entrée.</p>`;
    $("#pg").textContent = `${off + 1}–${Math.min(off + 40, r.total)} sur ${r.total}`;
    $("#prev").disabled = off === 0; $("#next").disabled = off + 40 >= r.total;
  };
  $$("#kseg button").forEach((b) => (b.onclick = () => { kind = b.dataset.k; off = 0; render(); }));
  $("#et").onchange = (e) => { et = e.target.value; off = 0; render(); };
  $("#prev").onclick = () => { off = Math.max(0, off - 40); render(); };
  $("#next").onclick = () => { off += 40; render(); };
  await render();
  every(() => { if (off === 0) render().catch(() => {}); }, 5000);
}

/* 12. Pipeline ETL */
const valCell = (v) => {
  if (!v) return `<span class="muted">—</span>`;
  const cls = v.decision === "validée" ? "ok" : v.decision === "rejetée" ? "bad" : "";
  const d = v.delta_ndcg_vs_v0 != null ? `<br><span class="muted" style="font-size:11.5px">Δ nDCG vs v0 ${fmt(v.delta_ndcg_vs_v0, 3)} [${fmt(v.ic95_vs_v0[0], 3)} ; ${fmt(v.ic95_vs_v0[1], 3)}] · n = ${v.n_eval_users}</span>` : `<br><span class="muted" style="font-size:11.5px">n = ${v.n_eval_users} évaluable(s)</span>`;
  return `<span class="chip ${cls}" title="${esc(v.reason || "")}">${esc(v.decision)}</span>${d}`;
};
async function etl(el) {
  el.innerHTML = head("etl", `Pipeline ETL et <em>versions du modèle</em>`, "Les interactions alimentent l'entrepôt analytique, puis le réentraînement met à jour les composantes apprises du moteur (popularités, seuils du piège du clic) et publie une nouvelle version activable ou réversible. Hyperparamètres validés hors ligne figés.")
    + `<div class="grid g-12" id="et"></div>`;
  const render = async () => {
    const r = await A("/admin/etl");
    $("#et").innerHTML = `
      <div class="panel span-12"><div class="pipeline" id="pipe">${[["Extract", "événements OLTP > watermark"], ["Transform", "fact_interactions · agg_daily"], ["Load", "entrepôt analytique"], ["Retrain", "popularités · P75 / P95"], ["Validate", "backtest temporel"], ["Serve", "activée si non rejetée"]].map(([a, b]) => `<div class="st done"><b>${a}</b><span>${b}</span></div>`).join("")}</div>
        <div style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:18px"><button class="btn" id="run">Lancer un cycle ETL</button>
        <label class="check" style="margin:0;color:var(--ink-2);font-size:13.5px"><input type="checkbox" id="syn"> inclure les données simulées dans l'entraînement (démonstration — tracé dans la version)</label></div></div>
      <div class="panel kpi span-3"><div class="kicker">Version active</div><b style="font-size:40px">${esc(r.active)}</b><div class="foot">watermark : événement n° ${r.watermark}</div></div>
      <div class="panel kpi span-3"><div class="kicker">Événements (OLTP)</div><b>${r.warehouse.events}</b></div>
      <div class="panel kpi span-3"><div class="kicker">fact_interactions</div><b>${r.warehouse.fact_interactions}</b></div>
      <div class="panel kpi span-3"><div class="kicker">Artefacts OULAD</div><b style="font-size:30px">${r.oulad_artifacts ? "présents" : "absents"}</b><div class="foot">${r.oulad_artifacts ? "moteur du notebook servi sur /recommend/oulad-{reg}" : "à régénérer : python ml/build_artifacts.py"}</div></div>
      <div class="panel span-12"><h3>Versions du modèle</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Version</th><th>Créée</th><th>Entraînée sur</th><th class="n">lignes</th><th class="n">utilisateurs</th><th>Validation (backtest)</th><th></th></tr></thead><tbody>${r.versions.map((v) => `<tr class="${v.active ? "hl" : ""}"><td class="mono">${esc(v.version)}</td><td>${new Date(v.created).toLocaleString("fr-FR")}</td><td>${esc(v.trained_on)}</td><td class="n">${v.n_interactions}</td><td class="n">${v.n_users}</td><td>${valCell(v.validation)}</td><td>${v.active ? '<span class="chip ok">active</span>' : `<button class="btn ghost small" data-v="${esc(v.version)}">activer</button>`}</td></tr>`).join("") || `<tr><td colspan="7" class="muted">Aucune version : m2sie_v0 (instantané vide) est servie.</td></tr>`}</tbody></table></div></div>
      <div class="panel span-12"><h3>Historique des cycles</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Début</th><th>Statut</th><th class="n">extraits</th><th class="n">ms</th><th>Version · données · validation</th></tr></thead><tbody>${r.runs.map((x) => `<tr><td>${new Date(x.started).toLocaleString("fr-FR")} <span class="muted">${esc(x.trigger)}</span></td><td>${x.status === "success" ? '<span class="chip ok">succès</span>' : `<span class="chip bad">${esc(x.status)}</span>`}</td><td class="n">${x.rows_extracted ?? "—"}</td><td class="n">${x.duration_ms ? fmt(x.duration_ms, 0) : "—"}</td><td><span class="mono">${esc(x.model_version || "")}</span> ${esc(x.note || "")}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">Aucun cycle exécuté.</td></tr>`}</tbody></table></div></div>
      <div class="panel span-12"><h3>Agents synthétiques (option §3.2)</h3><p class="desc">Génèrent des parcours simulés marqués <span class="mono">is_synthetic = 1</span> pour tester la boucle (charge, A/B, ETL). Jamais comptés comme participation réelle ; visibles uniquement dans la vue « Simulé ».</p>
        <div style="display:flex;gap:10px;flex-wrap:wrap"><button class="btn copper small" id="sim">Générer 24 agents sur 10 jours</button><button class="btn ghost small" id="purge">Purger les données simulées</button></div><p class="desc" id="simres" style="margin-top:10px"></p></div>`;
    $$("[data-v]").forEach((b) => (b.onclick = async () => { await A("/admin/model/activate", { method: "POST", body: { version: b.dataset.v } }); toast(`Version ${b.dataset.v} activée.`); render(); }));
    $("#run").onclick = async () => {
      const st = $$("#pipe .st");
      st.forEach((s) => s.classList.remove("done"));
      for (let i = 0; i < st.length; i++) { st[i].classList.add("run"); await new Promise((r) => setTimeout(r, 260)); }
      const res = await A("/admin/etl/run", { method: "POST", body: { include_synthetic: $("#syn").checked } });
      st.forEach((s) => { s.classList.remove("run"); s.classList.add("done"); });
      toast(`ETL terminé : ${res.model_version} — validation « ${res.validation?.decision ?? "—"} »${res.promoted ? ", version activée" : ", version NON activée"} (${res.rows_extracted} événements extraits, ${fmt(res.duration_ms, 0)} ms).`, 5000);
      setTimeout(render, 600);
    };
    $("#sim").onclick = async () => { $("#simres").textContent = "Simulation en cours…"; const s = await A("/admin/simulate", { method: "POST", body: { n_users: 24, days: 10 } }); $("#simres").textContent = `${s.synthetic_users} agents, ${s.synthetic_events} événements simulés. ${s.warning}`; render(); };
    $("#purge").onclick = async () => { const s = await A("/admin/simulate", { method: "DELETE" }); $("#simres").textContent = `${s.rows_deleted} lignes simulées supprimées.`; render(); };
  };
  await render();
}

/* 13. Suivi de la dérive */
async function drift(el) {
  const r = await A(`/admin/drift?source=${src()}`);
  const badge = (s) => `<span class="chip ${s === "stable" ? "ok" : s === "alerte" ? "bad" : "warn"}">${esc(s)}</span>`;
  el.innerHTML = head("drift", `Suivi de la <em>dérive (PSI et KS)</em>`, `PSI (seuils 0,10 / 0,25) et test de Kolmogorov-Smirnov entre la fenêtre de référence (${esc(r.window.reference)}) et la fenêtre courante (${esc(r.window.current)}), calculés sur l'entrepôt après chaque ETL.`) + srcNotice()
    + `<div class="grid g-12">
      <div class="panel span-7"><h3>Indicateurs en ligne</h3><p class="desc">Feature, data et concept drift.</p><div id="pb"></div>
        <div class="tbl-wrap" style="margin-top:10px"><table class="tbl"><thead><tr><th>Indicateur</th><th class="n">PSI</th><th class="n">KS</th><th class="n">p KS</th><th class="n">n réf / cour.</th><th>Statut</th></tr></thead><tbody>${r.features.map((f) => `<tr><td>${esc(f.indicateur)}</td><td class="n">${fmt(f.psi, 3)}</td><td class="n">${fmt(f.ks, 3)}</td><td class="n">${fmtP(f.p_ks)}</td><td class="n">${f.n_ref} / ${f.n_cur}</td><td>${badge(f.statut)}</td></tr>`).join("")}
        <tr><td>Data drift : répartition des types consultés</td><td class="n">${fmt(r.type_mix.psi, 3)}</td><td class="n">—</td><td class="n">—</td><td class="n">${r.type_mix.n_ref} / ${r.type_mix.n_cur}</td><td>${badge(r.type_mix.psi == null ? "données insuffisantes" : r.type_mix.psi < .1 ? "stable" : r.type_mix.psi < .25 ? "à surveiller" : "alerte")}</td></tr></tbody></table></div></div>
      <div class="panel span-5"><h3>Référence hors ligne</h3><p class="desc">Notebook §12.2 : 2013B–2014B vs 2014J.</p><div id="off"></div><p class="desc" style="margin-top:10px">Concept drift (taux de réussite) : ${fmt(r.offline_concept.success_hist, 3)} → ${fmt(r.offline_concept.success_2014J, 3)}.</p></div>
      <div class="panel span-12"><h3>Répartition des types consultés</h3><div class="legend"><span><i class="dot" style="background:${S3}"></i>référence</span><span><i class="dot" style="background:${S1}"></i>fenêtre courante</span></div><div id="mix"></div></div>
      <div class="panel span-12"><h3>Dérive enregistrée à chaque version</h3><div class="tbl-wrap"><table class="tbl"><thead><tr><th>Version</th><th>Créée</th><th class="n">PSI temps</th><th class="n">PSI notes</th><th class="n">PSI ouvertures</th></tr></thead><tbody>${r.versions.map((v) => `<tr class="${v.active ? "hl" : ""}"><td class="mono">${esc(v.version)}</td><td>${new Date(v.created).toLocaleString("fr-FR")}</td>${["dwell_sec", "rating", "opens"].map((k) => `<td class="n">${fmt(v.drift?.[k]?.psi, 3)}</td>`).join("")}</tr>`).join("") || `<tr><td colspan="5" class="muted">Aucune version.</td></tr>`}</tbody></table></div></div>
    </div>`;
  const rows = r.features.filter((f) => f.psi != null).map((f) => ({ label: f.indicateur.split(" : ")[1], value: f.psi, color: f.psi < .1 ? S1 : f.psi < .25 ? S2 : "#E36C5A" }));
  if (rows.length) barH($("#pb"), { rows, threshold: .25, thresholdLabel: "alerte 0,25", fmt: (v) => fmt(v, 3), labelW: 200, max: Math.max(.3, ...rows.map((x) => x.value * 1.1)) });
  else $("#pb").innerHTML = `<p class="muted">PSI non calculable : il faut au moins 5 observations dans chaque fenêtre (référence antérieure à 7 jours et fenêtre courante). Lancez un cycle ETL après les premières interactions.</p>`;
  barH($("#off"), { rows: r.offline_reference.map((f) => ({ label: f.Indicateur.split(" : ")[1], value: f.PSI, color: S1 })), threshold: .1, thresholdLabel: "0,10", fmt: (v) => fmt(v, 3), labelW: 170, max: .3, rowH: 30 });
  const sh = (arr) => Object.fromEntries(r.type_mix.types.map((t, i) => [t, arr[i]]));
  if (r.type_mix.n_ref || r.type_mix.n_cur) shares($("#mix"), { categories: r.type_mix.types, groups: [{ name: "référence", color: S3, shares: sh(r.type_mix.reference) }, { name: "courante", color: S1, shares: sh(r.type_mix.current) }] });
  else $("#mix").innerHTML = `<p class="muted">Aucune consultation dans l'entrepôt.</p>`;
}

const VIEWS = { overview, performance: perfView, baseline, diversity, mmr, causal, impact, cohorts, ab, api: apiMon, logs, etl, drift };
