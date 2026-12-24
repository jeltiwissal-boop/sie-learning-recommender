import { api, beacon, session } from "../api.js";
import { brand, esc, $, $$, GLYPH, ICON, LANG, toast, fmt, modal } from "../ui.js";
import { growthRings, lineChart, roots } from "../charts.js";

const THEME_COLORS = ["#1E8060", "#CC6A28", "#6A5FC0", "#626D48", "#B77B53", "#183D32", "#8A9A7B", "#9C5B3B", "#4E6E8E"];
let current = null; // ressource ouverte : {id, t0, rec_id, rank}

function shell(root, active, inner) {
  const s = session.get();
  const nav = [["app", "Écosystème", ICON.eco], ["progress", "Progrès", ICON.rings], ["history", "Historique", ICON.history], ["catalog", "Catalogue", ICON.catalog], ["data", "Mes données", ICON.shield]];
  root.innerHTML = `<div class="shell">
    <aside class="rail">${brand("#/").replace(/<span>.*<\/span>/, "")}
      <nav>${nav.map(([k, l, i]) => `<a href="#/${k === "app" ? "app" : "app/" + k}" class="${active === k ? "on" : ""}">${i}<span>${l}</span></a>`).join("")}</nav>
      <a href="#/" id="logout" title="Déconnexion">${ICON.out}<span>Sortir</span></a>
    </aside>
    <main class="stage">${inner}</main>
  </div>
  <div class="scrim" id="scrim"></div><aside class="drawer" id="drawer"></aside>`;
  $("#logout").onclick = (e) => { e.preventDefault(); closeDrawer(); session.clear(); location.hash = "#/"; };
  $("#scrim").onclick = closeDrawer;
  return s;
}

function greet(alias, cohort, sub) {
  const h = new Date().getHours();
  const hello = h < 5 ? "Bonne nuit" : h < 12 ? "Bonjour" : h < 18 ? "Bel après-midi" : "Bonsoir";
  return `<div class="greet"><div><div class="kicker">${sub}</div><h1 style="margin-top:12px">${hello}, <em>${esc(alias)}</em>.</h1></div>
    <div style="display:flex;gap:8px;flex-wrap:wrap"><span class="chip forest">Cohorte ${esc(cohort || "—")}</span></div></div>`;
}

/* 01. Recommandations */
export async function ecosystem(root) {
  const s = session.get();
  if (!s) return (location.hash = "#/login");
  let me;
  try { me = await api("/me"); } catch (e) { session.clear(); return (location.hash = "#/login"); }
  if (!me.onboarding) return (location.hash = "#/onboarding");
  shell(root, "app", `${greet(me.alias, me.cohort, "Recommandations personnalisées")}<div id="eco" class="loading">Calcul des recommandations…</div>`);
  const [rec, prog] = await Promise.all([api(`/recommend/${me.user_id}?k=10`), api("/me/progress")]);
  const R = rec.recommendations;
  if (!R.length) {
    $("#eco").outerHTML = `<div class="empty"><h3>Tu as tout exploré.</h3><p>Toutes les ressources du catalogue ont été consultées. Réinitialise ton historique depuis « Mes données » pour recommencer.</p></div>`;
    return;
  }
  const lead = R[0];
  const lt = lead.teacher_view;
  $("#eco").className = "eco";
  $("#eco").innerHTML = `
    <section>
      <article class="lead fade-in" data-i="0">
        <span class="rk">01</span>
        <div class="kicker" style="color:var(--sage)">Recommandation principale · ${esc(lead.resource.type_label)} · ${esc(lead.resource.theme_label)}</div>
        <h2>${esc(lead.resource.title)}</h2>
        <p class="why">« ${esc(lead.student_explanation)} »</p>
        <div class="roots">${roots({ POP: lt.contrib_POP, CBF: lt.contrib_CBF }, { light: false })}</div>
        <div class="meta">${lead.details.map((d) => `<span class="chip">${esc(d)}</span>`).join("")}<span class="chip">${LANG[lead.resource.lang] || lead.resource.lang}</span><span class="chip">${lead.resource.duration_min} min</span></div>
      </article>
      <div class="kicker" style="margin:36px 0 4px;display:flex;justify-content:space-between"><span>Et ensuite — classées par le moteur, diversifiées par MMR</span><span>λ = ${String(rec.lambda).replace(".", ",")}</span></div>
      <div class="reclist">${R.slice(1).map((r, j) => `
        <div class="rec fade-in" data-i="${j + 1}" style="animation-delay:${j * .04}s">
          <span class="rk">${String(r.rank).padStart(2, "0")}</span>
          <span class="glyph">${GLYPH[r.resource.activity_type] || GLYPH.resource}</span>
          <div><h3>${esc(r.resource.title)}</h3>
            <div class="sub"><span>${esc(r.resource.type_label)}</span>·<span>${esc(r.resource.theme_label)}</span>·<span>${LANG[r.resource.lang]}</span>·<span>${r.resource.duration_min} min</span>${r.teacher_view.mmr_diversity_pick ? '<span class="chip sage">diversité</span>' : ""}</div>
            <div class="why">${esc(r.student_explanation)}</div></div>
          <span class="go">${ICON.arrow}</span>
        </div>`).join("")}</div>
    </section>
    <aside>
      <div class="aside-card"><div class="kicker">Avancement par thème</div><h4>${prog.themes_explored} thème${prog.themes_explored > 1 ? "s" : ""} exploré${prog.themes_explored > 1 ? "s" : ""}</h4>
        <div id="mini-rings"></div><a href="#/app/progress" class="muted" style="font-size:13px">Voir ma progression →</a></div>
      <div class="aside-card"><div class="kicker">Comment ces choix sont faits</div>
        <div class="stat-row"><span>Mode</span><b>${rec.cold_start ? "onboarding" : "historique"}</b></div>
        <div class="stat-row"><span>Ressources déjà vues</span><b>exclues</b></div>
        <div class="stat-row"><span>Diversification λ</span><b>${String(rec.lambda).replace(".", ",")}</b></div>
        <div class="stat-row"><span>Version du modèle</span><b>${esc(rec.model_version)}</b></div>
        <div class="stat-row"><span>Temps de calcul</span><b>${rec.latency_ms.toFixed(1).replace(".", ",")} ms</b></div>
        <p class="muted" style="font-size:12.5px;margin:12px 0 0">Les explications décrivent les signaux qui ont réellement pesé dans le score. Aucune ne promet un effet sur ta réussite : la composante causale n'a pas passé le contrôle négatif.</p></div>
    </aside>`;
  growthRings($("#mini-rings"), { themes: Object.values(prog.themes), colors: THEME_COLORS });
  $$("[data-i]").forEach((el) => (el.onclick = () => { const r = R[+el.dataset.i]; openDrawer(r.resource.id, { rec_id: rec.rec_id, rank: r.rank, rec: r }); }));
}

/* 02. Fiche ressource */
function sendClose() {
  if (!current) return;
  const dwell = Math.min((Date.now() - current.t0) / 1000, 6 * 3600);
  beacon("/feedback", { item_id: current.id, event_type: "close", dwell_sec: Math.round(dwell * 10) / 10, rec_id: current.rec_id, rank: current.rank });
  clearInterval(current.timer);
  current = null;
}
addEventListener("pagehide", sendClose);

export function closeDrawer() {
  sendClose();
  $("#drawer")?.classList.remove("on");
  $("#scrim")?.classList.remove("on");
  setTimeout(() => $("#scrim") && ($("#scrim").style.display = "none"), 400);
}

export async function openDrawer(id, { rec_id = null, rank = null, rec = null, onChange } = {}) {
  const r = await api(`/resources/${id}`);
  sendClose();
  await api("/feedback", { method: "POST", body: { item_id: id, event_type: "open", rec_id, rank } });
  current = { id, t0: Date.now(), rec_id, rank };
  const d = $("#drawer"), scrim = $("#scrim");
  scrim.style.display = "block";
  requestAnimationFrame(() => { scrim.classList.add("on"); d.classList.add("on"); });
  const body = r.quiz ? r.quiz.map((q, i) => `<div class="quiz-q" data-q="${i}"><p>${i + 1}. ${esc(q.q)}</p>${q.options.map((o, j) => `<label><input type="radio" name="q${i}" value="${j}"> ${esc(o)}</label>`).join("")}</div>`).join("") + `<button class="btn" id="qsub">Valider mes réponses</button><p id="qres" class="serif" style="font-size:22px;margin-top:16px"></p>`
    : r.content ? `<div class="prose">${r.content.split("\n\n").map((p) => `<p>${esc(p).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\*(.+?)\*/g, "<em>$1</em>")}</p>`).join("")}</div>`
    : `<p class="prose">${esc(r.description)}</p><p class="muted" style="font-size:14px">Source : ${esc(r.source || "—")}. La ressource s'ouvre dans un nouvel onglet ; le temps de consultation est mesuré jusqu'à la fermeture de ce panneau.</p><a class="btn copper" href="${esc(r.url)}" target="_blank" rel="noopener">Ouvrir la ressource <span class="arrow">↗</span></a>`;
  const tv = rec?.teacher_view;
  d.innerHTML = `
    <button class="close" aria-label="Fermer">×</button>
    <header><div class="kicker">${esc(r.type_label)} · ${esc(r.theme_label)} · ${LANG[r.lang]} · ${r.duration_min} min · ${esc(r.level)}</div>
      <h2>${esc(r.title)}</h2>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap"><span class="timer"><span class="pulse"></span><span id="clock">00:00</span> de consultation</span>${rank ? `<span class="chip">rang ${rank} · ${esc(tv?.arm === "A" ? "variante A" : "variante B")}</span>` : ""}</div>
    </header>
    <div class="body">${r.content || r.quiz ? `<p class="muted" style="margin-top:0">${esc(r.description)}</p>` : ""}${body}
      ${rec ? `<details style="margin-top:28px"><summary class="kicker" style="cursor:pointer">Pourquoi cette recommandation ? (XAI)</summary>
        <p class="serif" style="font-style:italic;font-size:18px;color:var(--ink-2)">« ${esc(rec.student_explanation)} »</p>
        ${roots({ POP: tv.contrib_POP, CBF: tv.contrib_CBF, NCF: tv.contrib_NCF })}
        <p class="muted" style="font-size:13px">Contributions = poids × score centré-réduit parmi tes candidats. Terme causal : ${tv.causal_term} (η = 0). Association liée au type sur OULAD : ${esc(tv.att_type)}.</p></details>` : ""}
    </div>
    <div class="feedback">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap">
        <div><div class="kicker" style="margin-bottom:6px">Ta note</div><div class="stars">${[1, 2, 3, 4, 5].map((n) => `<button class="star" data-n="${n}" aria-label="${n} étoile${n > 1 ? "s" : ""}">${ICON.star}</button>`).join("")}</div></div>
        <div><div class="kicker" style="margin-bottom:6px">Cette ressource t'a été…</div><div class="toggle-pair"><button data-u="useful">Utile</button><button data-u="not_useful" class="neg">Pas utile</button></div></div>
      </div>
      ${r.quiz ? "" : `<button class="btn ghost small" id="done" style="justify-self:start">✓ Marquer comme terminée</button>`}
    </div>`;
  const tick = () => { if (!current) return; const s = Math.floor((Date.now() - current.t0) / 1000); const c = $("#clock"); if (c) c.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`; };
  current.timer = setInterval(tick, 1000);
  d.querySelector(".close").onclick = () => { closeDrawer(); onChange?.(); };
  const fb = async (event_type, value) => { await api("/feedback", { method: "POST", body: { item_id: id, event_type, value, rec_id, rank } }); };
  $$(".star", d).forEach((b) => (b.onclick = async () => { const n = +b.dataset.n; $$(".star", d).forEach((x) => x.classList.toggle("on", +x.dataset.n <= n)); await fb("rate", n); toast(`Note ${n}/5 enregistrée — ton profil évolue.`); }));
  $$("[data-u]", d).forEach((b) => (b.onclick = async () => { $$("[data-u]", d).forEach((x) => x.classList.toggle("on", x === b)); await fb(b.dataset.u); toast(b.dataset.u === "useful" ? "Merci — ressource jugée utile." : "Noté — elle ne te sera plus reproposée."); }));
  const done = $("#done", d);
  if (done) done.onclick = async () => { await fb("complete"); done.textContent = "✓ Terminée"; done.disabled = true; toast("Ressource marquée comme terminée."); };
  const qs = $("#qsub", d);
  if (qs) qs.onclick = async () => {
    const answers = r.quiz.map((_, i) => { const c = d.querySelector(`input[name=q${i}]:checked`); return c ? +c.value : -1; });
    if (answers.includes(-1)) return toast("Réponds à toutes les questions.");
    const res = await api(`/quiz/${id}/submit`, { method: "POST", body: { answers, rec_id } });
    res.solution.forEach((sol, i) => $$(`[data-q="${i}"] label`, d).forEach((l, j) => { l.classList.toggle("ok", j === sol); l.classList.toggle("ko", j === answers[i] && j !== sol); }));
    $("#qres", d).innerHTML = `Score : <em>${res.score} %</em> — ${res.score >= 75 ? "belle maîtrise." : res.score >= 50 ? "c'est en bonne voie." : "à consolider : de nouvelles ressources du thème vont t'être proposées."}`;
    qs.disabled = true;
  };
}

/* 03. Progression */
export async function progress(root) {
  const me = await api("/me").catch(() => null);
  if (!me) return (location.hash = "#/login");
  shell(root, "progress", `${greet(me.alias, me.cohort, "Ta progression pédagogique")}<div id="pg" class="loading">…</div>`);
  const p = await api("/me/progress");
  const th = Object.entries(p.themes);
  $("#pg").className = "";
  $("#pg").innerHTML = `
    <div class="bigstats">
      <div><span class="kicker">Ressources consultées</span><b>${p.opened}</b><span class="muted">sur ${p.catalog_size}</span></div>
      <div><span class="kicker">Terminées</span><b>${p.completed}</b><span class="muted">dont ${p.quiz.length} quiz</span></div>
      <div><span class="kicker">Temps de consultation</span><b>${p.dwell_min.toFixed(0)}</b><span class="muted">minutes mesurées</span></div>
      <div><span class="kicker">Jours actifs</span><b>${p.active_days}</b><span class="muted">${p.ratings} évaluation${p.ratings > 1 ? "s" : ""}</span></div>
    </div>
    <div class="grid-2">
      <div><div class="kicker">Progression par thème</div><p class="muted" style="font-size:13.5px">Arc clair : part des ressources consultées · arc plein : part terminée.</p><div id="rings" style="max-width:520px"></div></div>
      <div><div class="theme-list">${th.map(([k, t], i) => `<div class="row"><span class="dot" style="color:${THEME_COLORS[i % 9]};width:12px;height:12px"></span><span>${esc(t.label)}</span><span class="mono" style="font-size:12.5px">${t.opened}/${t.total}${t.quiz != null ? ` · quiz ${t.quiz} %` : ""}</span></div>`).join("")}</div>
        <div class="kicker" style="margin-top:34px">Scores aux mini-quiz</div><div id="quizchart"></div></div>
    </div>`;
  growthRings($("#rings"), { themes: th.map(([, t]) => t), colors: THEME_COLORS });
  if (p.quiz.length) lineChart($("#quizchart"), { x: p.quiz.map((q, i) => `${i + 1}`), series: [{ name: "Score", color: "#1E8060", values: p.quiz.map((q) => q.score) }], yMax: 100, yFmt: (v) => Math.round(v) + "", xFmt: (v) => "quiz " + v, height: 220 });
  else $("#quizchart").innerHTML = `<p class="muted">Aucun mini-quiz réalisé pour l'instant. Ils apparaissent dans tes recommandations.</p>`;
}

/* ---------------------------------------------------------------- historique */
const EV = { open: "Consultée", close: "Fermée", complete: "Terminée", rate: "Notée", useful: "Jugée utile", not_useful: "Jugée non utile", quiz_submit: "Quiz réalisé" };
export async function history(root) {
  const me = await api("/me").catch(() => null);
  if (!me) return (location.hash = "#/login");
  shell(root, "history", `${greet(me.alias, me.cohort, "Ton historique, tel qu'il est enregistré")}<div id="hs"></div>`);
  const { events } = await api("/me/history");
  if (!events.length) return ($("#hs").innerHTML = `<div class="empty"><h3>Rien encore.</h3><p>Chaque consultation, note ou quiz apparaîtra ici, horodaté.</p></div>`);
  let html = "", day = "";
  for (const e of events) {
    const d = e.ts.slice(0, 10);
    if (d !== day) { day = d; html += `<div class="tl-day">${new Date(d).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" })}</div>`; }
    const extra = e.event_type === "rate" ? ` · ${e.value}/5` : e.event_type === "close" ? ` · ${Math.round(e.dwell_sec)} s` : e.event_type === "quiz_submit" ? ` · ${e.value} %` : "";
    html += `<div class="tl-ev"><span class="t">${e.ts.slice(11, 16)}</span><span><b style="font-weight:550">${EV[e.event_type] || e.event_type}</b>${extra} — <a href="#" data-id="${e.item_id}">${esc(e.title || e.item_id)}</a>${e.rec_id ? ' <span class="chip" style="font-size:10px">via recommandation</span>' : ""}</span></div>`;
  }
  $("#hs").innerHTML = `<div class="timeline">${html}</div>`;
  $$("[data-id]").forEach((a) => (a.onclick = (ev) => { ev.preventDefault(); openDrawer(+a.dataset.id); }));
}

/* ---------------------------------------------------------------- catalogue */
export async function catalog(root) {
  const me = await api("/me").catch(() => null);
  if (!me) return (location.hash = "#/login");
  shell(root, "catalog", `${greet(me.alias, me.cohort, "Le catalogue complet du cours")}<div id="ct"></div>`);
  const c = await api("/resources");
  const by = {};
  c.resources.forEach((r) => (by[r.theme] ||= []).push(r));
  $("#ct").innerHTML = Object.entries(by).map(([k, rs]) => `<div style="margin-bottom:40px"><h2 style="font-size:32px">${esc(c.themes[k])}</h2><div class="reclist">${rs.map((r) => `
    <div class="rec" data-id="${r.id}"><span class="rk" style="font-size:16px;font-family:var(--mono)">S${r.week}</span><span class="glyph">${GLYPH[r.activity_type] || GLYPH.resource}</span>
    <div><h3>${esc(r.title)}</h3><div class="sub"><span>${esc(r.type_label)}</span>·<span>${LANG[r.lang]}</span>·<span>${r.duration_min} min</span>·<span>${esc(r.source || "")}</span></div></div><span class="go">${ICON.arrow}</span></div>`).join("")}</div></div>`).join("");
  $$("[data-id]").forEach((a) => (a.onclick = () => openDrawer(+a.dataset.id)));
}

/* ---------------------------------------------------------------- données personnelles */
export async function data(root) {
  const me = await api("/me").catch(() => null);
  if (!me) return (location.hash = "#/login");
  const pol = await api("/policy");
  shell(root, "data", `${greet(me.alias, me.cohort, "Mes données · Loi 09-08")}
  <div class="grid-2">
    <div>
      <div class="aside-card"><div class="kicker">Ce que la plateforme sait de toi</div>
        <div class="stat-row"><span>Pseudonyme</span><b>${esc(me.user_id)}</b></div>
        <div class="stat-row"><span>Alias affiché</span><b>${esc(me.alias)}</b></div>
        <div class="stat-row"><span>Cohorte</span><b>${esc(me.cohort || "—")}</b></div>
        <div class="stat-row"><span>Consentement</span><b>v${esc(me.consent.version)} · ${new Date(me.consent.ts).toLocaleString("fr-FR")}</b></div>
        <div class="stat-row"><span>Thèmes déclarés</span><b>${(me.onboarding?.themes || []).length}</b></div>
        <p class="muted" style="font-size:13px;margin-bottom:0">Ton identifiant de connexion n'est stocké nulle part : seule son empreinte HMAC-SHA256 salée l'est.</p></div>
      <div class="aside-card"><div class="kicker">Droit d'accès</div><h4>Exporter toutes mes données</h4><p class="muted">Fichier JSON : profil, événements, recommandations reçues.</p><button class="btn ghost" id="exp">Télécharger mon export</button></div>
      <div class="aside-card"><div class="kicker">Préférences</div><h4>Refaire le questionnaire</h4><p class="muted">Modifie tes thèmes, formats et langues.</p><a class="btn ghost" href="#/onboarding">Mettre à jour</a></div>
    </div>
    <div>
      <div class="danger-zone"><div class="kicker" style="color:#8E3B2E">Droit à l'effacement</div>
        <h3 style="font-size:28px;margin:10px 0">Réinitialiser mon historique</h3>
        <p class="muted">Supprime immédiatement consultations, notes, quiz, recommandations reçues et agrégats analytiques. Ton compte et tes préférences sont conservés ; le cache Top-K est invalidé.</p>
        <button class="btn ghost" id="reset">Réinitialiser mon historique</button>
        <hr style="border:0;border-top:1px solid var(--rule);margin:26px 0">
        <h3 style="font-size:28px;margin:10px 0">Supprimer mon compte</h3>
        <p class="muted">Retrait du consentement : suppression en cascade de toutes tes données. Action irréversible.</p>
        <button class="btn danger" id="del">Supprimer définitivement</button></div>
      <p class="muted" style="font-size:13px;margin-top:20px">Autorité de contrôle : ${esc(pol.authority)}.</p>
    </div>
  </div>`);
  $("#exp").onclick = async () => {
    const d = await api("/me/export");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }));
    a.download = `organic-intelligence-export-${me.user_id}.json`; a.click();
  };
  $("#reset").onclick = () => {
    const m = modal(`<div class="kicker">Confirmation</div><h3 style="font-size:28px;margin:10px 0 14px">Effacer tout ton historique ?</h3><p class="muted">Tes recommandations repartiront de ton profil d'onboarding.</p><div style="display:flex;gap:10px;margin-top:20px"><button class="btn danger" id="y">Oui, effacer</button><button class="btn ghost" id="n">Annuler</button></div>`);
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => { const r = await api("/me/reset-history", { method: "POST" }); m.close(); toast(`Historique effacé (${r.rows_deleted} lignes).`); };
  };
  $("#del").onclick = () => {
    const m = modal(`<div class="kicker">Action irréversible</div><h3 style="font-size:28px;margin:10px 0 14px">Supprimer ton compte</h3><p class="muted">Tape <b>SUPPRIMER</b> pour confirmer.</p><input class="input" id="cf"><div style="display:flex;gap:10px;margin-top:20px"><button class="btn danger" id="y" disabled>Supprimer</button><button class="btn ghost" id="n">Annuler</button></div>`);
    $("#cf", m.el).oninput = (e) => ($("#y", m.el).disabled = e.target.value !== "SUPPRIMER");
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => { await api("/me", { method: "DELETE" }); m.close(); session.clear(); toast("Compte et données supprimés."); location.hash = "#/"; };
  };
}
