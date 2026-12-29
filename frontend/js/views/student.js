// Espace étudiant — cinq pages simples : Accueil, Mes recommandations, Catalogue, Mon historique, Mes données.
// Les recommandations viennent toujours du moteur (/recommend) ; les explications reprennent les signaux
// qui ont réellement compté dans le score (popularité récente, proximité de contenu, diversité).
import { api, beacon, session } from "../etudiant/session.js";
import { brand, footer, esc, $, $$, LANG, ICON, toast, modal } from "../ui.js";

let current = null; // ressource ouverte : {id, t0, rec_id, rank}

const NAV = [
  ["app", "Accueil"],
  ["recos", "Mes recommandations"],
  ["catalog", "Catalogue"],
  ["history", "Mon historique"],
  ["data", "Mes données"],
];

function shell(root, active, title, inner) {
  root.innerHTML = `<div class="shell">
    <aside class="side-nav">
      ${brand("#/app", "M2 SIE · ENS Meknès")}
      <nav>${NAV.map(([k, l]) => `<a href="#/${k === "app" ? "app" : "app/" + k}" class="${active === k ? "on" : ""}">${l}</a>`).join("")}</nav>
      <a href="#/login" id="logout" class="logout">Se déconnecter</a>
    </aside>
    <main class="page"><h1 class="page-title">${title}</h1>${inner}${footer()}</main>
  </div>
  <div class="scrim" id="scrim"></div><aside class="drawer" id="drawer"></aside>`;
  $("#logout").onclick = (e) => { e.preventDefault(); closeDrawer(); session.clear(); location.hash = "#/login"; toast("Tu es déconnecté."); };
  $("#scrim").onclick = closeDrawer;
}

async function currentUser() {
  if (!session.get()) { location.hash = "#/login"; return null; }
  try {
    const me = await api("/me");
    if (me.consent.outdated) { location.hash = "#/consent"; return null; }  // nouvelle notice à lire avant tout
    if (!me.onboarding) { location.hash = "#/onboarding"; return null; }
    return me;
  } catch (e) { session.clear(); location.hash = "#/login"; return null; }
}

/* Raison courte, déduite des contributions réellement calculées par le moteur. */
function shortReason(r, cold) {
  const tv = r.teacher_view || {};
  if (tv.mmr_diversity_pick) return "Pour varier tes lectures";
  const pop = tv.contrib_POP || 0, cbf = tv.contrib_CBF || 0;
  if (pop <= 0 && cbf <= 0) return "Recommandé pour toi";
  if (pop >= cbf) return "Populaire dans ton cours";
  return cold ? "En lien avec tes centres d'intérêt" : "Proche de ce que tu consultes";
}
/* Phrase complète du moteur, sans le préfixe « Type : ». */
const fullReason = (r) => {
  const s = (r.student_explanation || "").replace(/^[^:]+ :\s*/, "");
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "";
};
const meta = (res) => [res.type_label, res.theme_label, LANG[res.lang] || res.lang, `${res.duration_min} min`].filter(Boolean).map((x) => `<bdi>${esc(x)}</bdi>`).join(" · ");

function recItem(r, i, cold) {
  return `<li class="item" data-i="${i}" tabindex="0">
    <div><h3 dir="auto">${esc(r.resource.title)}</h3>
      <p class="meta">${meta(r.resource)}</p>
      <p class="reason"><span class="tag">${shortReason(r, cold)}</span></p></div>
    <span class="go" aria-hidden="true">${ICON.arrow}</span></li>`;
}

function bindRecs(list, rec) {
  $$("[data-i]").forEach((el) => {
    const open = () => { const r = list[+el.dataset.i]; openDrawer(r.resource.id, { rec_id: rec.rec_id, rank: r.rank, rec: r, cold: rec.cold_start }); };
    el.onclick = open;
    el.onkeydown = (e) => { if (e.key === "Enter") open(); };
  });
}

/* 1. Accueil */
export async function home(root) {
  const me = await currentUser();
  if (!me) return;
  shell(root, "app", me.display_name ? `Bonjour, ${esc(me.display_name)}` : "Bonjour", `<p class="intro">Voici quelques ressources choisies pour toi. Clique sur l'une d'elles pour l'ouvrir.</p><div id="home" class="loading">Chargement…</div>`);
  const [rec, hist, prog] = await Promise.all([api(`/recommend/${me.user_id}?k=10`), api("/me/history"), api("/me/progress")]);
  const R = rec.recommendations;
  const seen = [], ids = new Set();
  for (const e of hist.events) if (e.event_type === "open" && !ids.has(e.item_id) && e.title) { ids.add(e.item_id); seen.push(e); if (seen.length === 3) break; }
  $("#home").className = "";
  $("#home").innerHTML = `
    <section><h2 class="section-title">Continuer mon apprentissage</h2>
      ${R.length ? `<ul class="list">${R.slice(0, 3).map((r, i) => recItem(r, i, rec.cold_start)).join("")}</ul>
      <a class="link" href="#/app/recos">Voir toutes mes recommandations →</a>`
      : `<p class="muted">Tu as consulté toutes les ressources du catalogue.</p>`}
    </section>
    ${seen.length ? `<section><h2 class="section-title">Récemment consulté</h2><ul class="list compact">${seen.map((e) => `
      <li class="item" data-id="${e.item_id}" tabindex="0"><div><h3>${esc(e.title)}</h3></div><span class="go" aria-hidden="true">${ICON.arrow}</span></li>`).join("")}</ul></section>` : ""}
    <p class="muted small">Tu as consulté ${prog.opened} ressource${prog.opened > 1 ? "s" : ""} sur ${prog.catalog_size}.</p>`;
  bindRecs(R, rec);
  $$("[data-id]").forEach((a) => (a.onclick = () => openDrawer(+a.dataset.id)));
}

/* 2. Mes recommandations */
export async function recos(root) {
  const me = await currentUser();
  if (!me) return;
  shell(root, "recos", "Mes recommandations", `<p class="intro">Des ressources que tu n'as pas encore ouvertes, choisies à partir de tes choix de départ et de ce que consultent les étudiants de ton cours. Elles évoluent au fil de tes consultations.</p><div id="recs" class="loading">Chargement…</div>`);
  const rec = await api(`/recommend/${me.user_id}?k=10`);
  const R = rec.recommendations;
  if (!rec.cold_start) $(".intro").textContent = "Des ressources que tu n'as pas encore ouvertes, choisies à partir de ce que tu as déjà consulté et de ce que consultent les étudiants de ton cours. Elles évoluent au fil de tes consultations.";
  $("#recs").className = "";
  $("#recs").innerHTML = R.length ? `<ul class="list">${R.map((r, i) => recItem(r, i, rec.cold_start)).join("")}</ul>`
    : `<div class="empty"><h3>Tu as tout exploré.</h3><p>Pour recommencer, tu peux effacer ton historique depuis « Mes données ».</p></div>`;
  bindRecs(R, rec);
}

/* 3. Catalogue : par thème, filtrable par type */
export async function catalog(root) {
  const me = await currentUser();
  if (!me) return;
  shell(root, "catalog", "Catalogue", `<div id="ct" class="loading">Chargement…</div>`);
  const c = await api("/resources");
  const types = [...new Map(c.resources.map((r) => [r.activity_type, r.type_label])).entries()];
  let filter = "";
  const draw = () => {
    const by = {};
    c.resources.filter((r) => !filter || r.activity_type === filter).forEach((r) => (by[r.theme] ||= []).push(r));
    $("#ct-list").innerHTML = Object.entries(by).map(([k, rs]) => `<section><h2 class="section-title">${esc(c.themes[k])}</h2>
      <ul class="list compact">${rs.map((r) => `<li class="item" data-id="${r.id}" tabindex="0"><div><h3 dir="auto">${esc(r.title)}</h3><p class="meta">${esc(r.type_label)} · <bdi>${LANG[r.lang] || r.lang}</bdi> · ${r.duration_min} min</p></div><span class="go" aria-hidden="true">${ICON.arrow}</span></li>`).join("")}</ul></section>`).join("");
    $$("#ct-list [data-id]").forEach((a) => { a.onclick = () => openDrawer(+a.dataset.id); a.onkeydown = (e) => { if (e.key === "Enter") openDrawer(+a.dataset.id); }; });
  };
  $("#ct").className = "";
  $("#ct").innerHTML = `<div class="filters" role="group" aria-label="Filtrer par type"><button class="on" data-t="">Tout</button>${types.map(([k, l]) => `<button data-t="${k}">${esc(l)}</button>`).join("")}</div><div id="ct-list"></div>`;
  $$(".filters button").forEach((b) => (b.onclick = () => { filter = b.dataset.t; $$(".filters button").forEach((x) => x.classList.toggle("on", x === b)); draw(); }));
  draw();
}

/* 4. Mon historique : une ligne par ressource consultée */
export async function history(root) {
  const me = await currentUser();
  if (!me) return;
  shell(root, "history", "Mon historique", `<div id="hs" class="loading">Chargement…</div>`);
  const { events } = await api("/me/history");
  const byItem = new Map();
  for (const e of events) { // du plus récent au plus ancien
    if (!e.title) continue;
    const it = byItem.get(e.item_id) || { id: e.item_id, title: e.title, last: e.ts, rating: null, done: false, useful: null };
    if (e.event_type === "rate" && it.rating == null) it.rating = e.value;
    if (e.event_type === "complete" || e.event_type === "quiz_submit") it.done = true;
    if ((e.event_type === "useful" || e.event_type === "not_useful") && it.useful == null) it.useful = e.event_type === "useful";
    byItem.set(e.item_id, it);
  }
  const items = [...byItem.values()];
  $("#hs").className = "";
  if (!items.length) return ($("#hs").innerHTML = `<div class="empty"><h3>Aucune ressource consultée pour l'instant.</h3><p>Les ressources que tu ouvres apparaîtront ici.</p></div>`);
  $("#hs").innerHTML = `<ul class="list compact">${items.map((it) => `<li class="item" data-id="${it.id}" tabindex="0"><div><h3>${esc(it.title)}</h3>
    <p class="meta">Consultée le ${new Date(it.last).toLocaleDateString("fr-FR", { day: "numeric", month: "long" })}${it.done ? " · terminée" : ""}${it.rating != null ? ` · ta note : ${it.rating}/5` : ""}${it.useful === true ? " · utile" : it.useful === false ? " · pas utile" : ""}</p></div>
    <span class="go" aria-hidden="true">${ICON.arrow}</span></li>`).join("")}</ul>`;
  $$("[data-id]").forEach((a) => (a.onclick = () => openDrawer(+a.dataset.id)));
}

/* 5. Mes données : préférences, consentement, export, effacement */
export async function data(root) {
  const me = await currentUser();
  if (!me) return;
  const [pol, res] = await Promise.all([api("/policy"), api("/resources")]);
  const themes = (me.onboarding?.themes || []).map((t) => res.themes[t] || t);
  shell(root, "data", "Mes données", `
    <section class="block"><h2 class="section-title">Mes préférences</h2>
      <p>Cohorte : <b>${esc(me.cohort || "—")}</b></p>
      <p>Thèmes choisis : ${themes.length ? themes.map(esc).join(", ") : "aucun"}</p>
      <a class="btn ghost small" href="#/onboarding">Modifier mes préférences</a></section>
    <section class="block"><h2 class="section-title">Mon consentement</h2>
      <p>Accepté le ${new Date(me.consent.ts).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })} (version ${esc(me.consent.version)}).</p>
      ${me.display_name
        ? `<p>Identifiant visible par l'administrateur : <b>${esc(me.display_name)}</b>.</p><button class="btn ghost small" id="hide">Ne plus l'afficher (revenir à mon pseudonyme)</button>`
        : `<p>Ton identifiant n'est pas enregistré en clair : l'administrateur te voit sous le pseudonyme « ${esc(me.alias)} ».</p><a class="btn ghost small" href="#/consent">Afficher mon identifiant</a>`}
      <p class="muted small">Loi n° 09-08 · autorité de contrôle : ${esc(pol.authority)}.</p></section>
    <section class="block"><h2 class="section-title">Télécharger mes données</h2>
      <p>Un fichier contenant ton profil, tes consultations et les recommandations reçues.</p>
      <button class="btn ghost small" id="exp">Télécharger</button></section>
    <section class="block danger"><h2 class="section-title">Effacer mes données</h2>
      <p>Effacer mon historique : tes consultations et tes notes sont supprimées, ton compte est conservé.</p>
      <button class="btn ghost small" id="reset">Effacer mon historique</button>
      <p style="margin-top:22px">Supprimer mon compte : toutes tes données sont supprimées définitivement.</p>
      <button class="btn danger small" id="del">Supprimer mon compte</button></section>`);
  if ($("#hide")) $("#hide").onclick = async () => {
    const u = await api("/me/consent", { method: "POST", body: { policy_version: pol.version, share_identifier: false } });
    session.set({ ...session.get(), user: u }); toast("Ton identifiant n'est plus enregistré."); data(root);
  };
  $("#exp").onclick = async () => {
    const d = await api("/me/export");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }));
    a.download = `mes-donnees-${me.alias}.json`; a.click();
  };
  $("#reset").onclick = () => {
    const m = modal(`<h3>Effacer ton historique ?</h3><p class="muted">Tes recommandations repartiront de tes préférences.</p><div class="row-btns"><button class="btn danger small" id="y">Oui, effacer</button><button class="btn ghost small" id="n">Annuler</button></div>`);
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => { await api("/me/reset-history", { method: "POST" }); m.close(); toast("Historique effacé."); };
  };
  $("#del").onclick = () => {
    const m = modal(`<h3>Supprimer ton compte</h3><p class="muted">Cette action est définitive. Tape <b>SUPPRIMER</b> pour confirmer.</p><input class="input" id="cf" aria-label="Confirmation"><div class="row-btns"><button class="btn danger small" id="y" disabled>Supprimer</button><button class="btn ghost small" id="n">Annuler</button></div>`);
    $("#cf", m.el).oninput = (e) => ($("#y", m.el).disabled = e.target.value !== "SUPPRIMER");
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => { await api("/me", { method: "DELETE" }); m.close(); session.clear(); toast("Compte et données supprimés."); location.href = "/"; };
  };
}

/* Fiche ressource (panneau latéral) */
function sendClose() {
  if (!current) return;
  const dwell = Math.min((Date.now() - current.t0) / 1000, 6 * 3600);
  beacon("/feedback", { item_id: current.id, event_type: "close", dwell_sec: Math.round(dwell * 10) / 10, rec_id: current.rec_id, rank: current.rank });
  current = null;
}
addEventListener("pagehide", sendClose);

export function closeDrawer() {
  sendClose();
  $("#drawer")?.classList.remove("on");
  const s = $("#scrim");
  if (s) { s.classList.remove("on"); s.style.display = "none"; }
}

export async function openDrawer(id, { rec_id = null, rank = null, rec = null, cold = false } = {}) {
  const r = await api(`/resources/${id}`);
  sendClose();
  await api("/feedback", { method: "POST", body: { item_id: id, event_type: "open", rec_id, rank } });
  current = { id, t0: Date.now(), rec_id, rank };
  const d = $("#drawer"), scrim = $("#scrim");
  scrim.style.display = "block";
  requestAnimationFrame(() => { scrim.classList.add("on"); d.classList.add("on"); });
  const body = r.quiz ? r.quiz.map((q, i) => `<div class="quiz-q" data-q="${i}"><p>${i + 1}. ${esc(q.q)}</p>${q.options.map((o, j) => `<label><input type="radio" name="q${i}" value="${j}"> ${esc(o)}</label>`).join("")}</div>`).join("") + `<button class="btn small" id="qsub">Valider mes réponses</button><p id="qres"></p>`
    : r.content ? `<div class="prose">${r.content.split("\n\n").map((p) => `<p>${esc(p).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/\*(.+?)\*/g, "<em>$1</em>")}</p>`).join("")}</div>`
    : `<p class="prose">${esc(r.description)}</p><a class="btn small" href="${esc(r.url)}" target="_blank" rel="noopener">Ouvrir la ressource ↗</a>`;
  d.innerHTML = `
    <button class="close" aria-label="Fermer">×</button>
    <header><p class="meta">${meta(r)}</p><h2>${esc(r.title)}</h2>
      ${rec ? `<p class="reason"><span class="tag">${shortReason(rec, cold)}</span> ${esc(fullReason(rec))}</p>` : ""}</header>
    <div class="body">${r.content || r.quiz ? `<p class="muted">${esc(r.description)}</p>` : ""}${body}</div>
    <div class="feedback">
      <div><span class="label">Ta note</span><div class="stars">${[1, 2, 3, 4, 5].map((n) => `<button class="star" data-n="${n}" aria-label="${n} sur 5">${ICON.star}</button>`).join("")}</div></div>
      <div><span class="label">Cette ressource t'a été</span><div class="toggle-pair"><button data-u="useful">Utile</button><button data-u="not_useful" class="neg">Pas utile</button></div></div>
      ${r.quiz ? "" : `<button class="btn ghost small" id="done">Marquer comme terminée</button>`}
    </div>`;
  d.querySelector(".close").onclick = closeDrawer;
  const fb = (event_type, value) => api("/feedback", { method: "POST", body: { item_id: id, event_type, value, rec_id, rank } });
  $$(".star", d).forEach((b) => (b.onclick = async () => { const n = +b.dataset.n; $$(".star", d).forEach((x) => x.classList.toggle("on", +x.dataset.n <= n)); await fb("rate", n); toast(`Note ${n}/5 enregistrée.`); }));
  $$("[data-u]", d).forEach((b) => (b.onclick = async () => { $$("[data-u]", d).forEach((x) => x.classList.toggle("on", x === b)); await fb(b.dataset.u); toast(b.dataset.u === "useful" ? "Merci pour ton avis." : "Elle ne te sera plus proposée."); }));
  const done = $("#done", d);
  if (done) done.onclick = async () => { await fb("complete"); done.textContent = "Terminée"; done.disabled = true; };
  const qs = $("#qsub", d);
  if (qs) qs.onclick = async () => {
    const answers = r.quiz.map((_, i) => { const c = d.querySelector(`input[name=q${i}]:checked`); return c ? +c.value : -1; });
    if (answers.includes(-1)) return toast("Réponds à toutes les questions.");
    const res = await api(`/quiz/${id}/submit`, { method: "POST", body: { answers, rec_id } });
    res.solution.forEach((sol, i) => $$(`[data-q="${i}"] label`, d).forEach((l, j) => { l.classList.toggle("ok", j === sol); l.classList.toggle("ko", j === answers[i] && j !== sol); }));
    const ok = res.correct.reduce((a, b) => a + b, 0);
    $("#qres", d).textContent = `${ok} bonne${ok > 1 ? "s" : ""} réponse${ok > 1 ? "s" : ""} sur ${r.quiz.length}.`;
    qs.disabled = true;
  };
}
