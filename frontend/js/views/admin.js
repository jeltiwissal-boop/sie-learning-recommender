// Espace administrateur — six pages : vue d'ensemble, ressources, feedback, étudiants, recommandations, données.
// Données réelles et simulées restent séparées (sélecteur « Réelles / Simulées »), jamais additionnées.
// Les résultats scientifiques détaillés (métriques, A/B, causalité, dérive) restent dans le notebook, le rapport
// et l'API (/admin/metrics, /admin/performance…) : ils ne sont plus affichés ici.
import { api, session } from "../admin/session.js";
import { brand, footer, esc, $, $$, LANG, toast, modal } from "../ui.js";

const PAGES = [
  ["overview", "Vue d'ensemble"],
  ["resources", "Ressources"],
  ["feedback", "Feedback et qualité des ressources"],
  ["students", "Étudiants"],
  ["recommendations", "Recommandations"],
  ["privacy", "Données et confidentialité"],
];
const A = api; // appels authentifiés avec la session administrateur
const src = () => localStorage.getItem("oi.source") || "real";
const day = (ts) => (ts ? new Date(ts).toLocaleDateString("fr-FR", { day: "numeric", month: "short", year: "numeric" }) : "—");
const when = (ts) => (ts ? new Date(ts).toLocaleString("fr-FR", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "—");
const short = (pid) => esc(String(pid).slice(0, 12)) + "…";
const srcSwitch = () => `<div class="switch" role="group" aria-label="Source des données"><button data-s="real" class="${src() === "real" ? "on" : ""}">Données réelles</button><button data-s="synthetic" class="${src() === "synthetic" ? "on" : ""}">Données simulées</button></div>`;
const bindSwitch = (redraw) => $$(".switch [data-s]").forEach((b) => (b.onclick = () => { localStorage.setItem("oi.source", b.dataset.s); redraw(); }));
const synNote = () => (src() === "synthetic" ? `<p class="note">Données simulées : parcours générés pour tester la plateforme. Ce ne sont pas des étudiants réels.</p>` : "");

export async function adminLogin(root) {
  root.innerHTML = `<div class="gate"><aside class="side">${brand("/", "Retour à l'accueil")}<div><h2>Espace administrateur</h2><p>Réservé à l'administrateur de la plateforme. Les étudiants ont leur propre espace et leur propre compte.</p></div></aside>
    <main class="main"><h1>Connexion administrateur</h1>
    <form id="f"><div class="field"><label for="p">Mot de passe administrateur</label><input class="input" id="p" type="password" name="p" required autocomplete="current-password"></div>
    <p class="err" id="err"></p><button class="btn">Se connecter</button></form></main></div>`;
  $("#f").onsubmit = async (e) => {
    e.preventDefault();
    try { const r = await api("/auth/admin", { method: "POST", body: { password: new FormData(e.target).get("p") } }); session.set(r.token); location.hash = "#/overview"; }
    catch (err) { $("#err").textContent = err.message; }
  };
}

export async function admin(root, page = "overview") {
  if (page === "login") { session.clear(); return adminLogin(root); } // page de connexion : toute session ouverte est oubliée
  if (!session.get()) { location.hash = "#/login"; return; }
  try { await api("/auth/admin/session"); } // vérification côté serveur avant tout affichage
  catch { session.clear(); location.hash = "#/login"; return; }
  if (!PAGES.some(([k]) => k === page)) page = "overview";
  const title = PAGES.find(([k]) => k === page)[1];
  root.innerHTML = `<div class="shell">
    <aside class="side-nav">${brand("#/overview", "Espace administrateur")}
      <nav>${PAGES.map(([k, l]) => `<a href="#/${k}" class="${k === page ? "on" : ""}">${l}</a>`).join("")}</nav>
      <a href="#/login" id="alogout" class="logout">Se déconnecter</a></aside>
    <main class="page"><h1 class="page-title">${title}</h1><div id="sec" class="loading">Chargement…</div>${footer()}</main></div>`;
  $("#alogout").onclick = async (e) => {
    e.preventDefault();
    try { await api("/auth/admin/logout", { method: "POST" }); } catch { /* déjà fermée */ }
    session.clear(); location.hash = "#/login"; toast("Vous êtes déconnecté de l'espace administrateur.");
  };
  const el = $("#sec");
  try { await VIEWS[page](el); el.classList.remove("loading"); }
  catch (e) {
    if (e.status === 401 || e.status === 403) { session.clear(); location.hash = "#/login"; return; }
    el.className = ""; el.innerHTML = `<p class="note">Erreur : ${esc(e.message)}</p>`;
  }
}

/* 1. Vue d'ensemble : quelques repères, rien de plus — actualisée automatiquement (S4.1, via /admin/pulse) */
let live = null;
function watch(el) {
  clearInterval(live);
  let fp = null;
  const tick = async () => {
    if (!["#/overview", "#/", ""].includes(location.hash)) return clearInterval(live);
    try {
      const p = await A(`/admin/pulse?source=${src()}`);
      if (fp !== null && p.fingerprint !== fp) await overview(el, true);
      fp = p.fingerprint;
    } catch { /* réseau : nouvel essai au prochain passage */ }
  };
  tick(); // empreinte de départ, lue dès l'affichage
  live = setInterval(tick, 5000);
}
async function overview(el, refresh = false) {
  const [o, h] = await Promise.all([A(`/admin/overview?source=${src()}`), api("/health")]);
  el.innerHTML = `${srcSwitch()}${synNote()}
    <div class="figures">
      <div><b>${o.participants}</b><span>comptes étudiants</span></div>
      <div><b>${o.active_7d}</b><span>actifs ces 7 derniers jours</span></div>
      <div><b>${o.interactions}</b><span>interactions enregistrées</span></div>
      <div><b>${o.catalog_size}</b><span>ressources au catalogue</span></div>
    </div>
    <section class="block"><h2 class="section-title">État de la plateforme</h2>
      <table class="tbl"><tbody>
        <tr><th>Moteur de recommandation</th><td>${h.status === "ok" ? "En service" : esc(h.status)}</td></tr>
        <tr><th>Version du modèle servie</th><td>${esc(h.model_version)}</td></tr>
        <tr><th>Dernière mise à jour du modèle</th><td>${o.last_etl ? `${when(o.last_etl.started)} (${o.last_etl.status === "success" ? "réussie" : esc(o.last_etl.status)})` : "aucune"}</td></tr>
        <tr><th>Base de données</th><td>${h.db === "ok" ? "Disponible" : esc(h.db)}</td></tr>
      </tbody></table>
      <p class="muted small">Cette page se met à jour automatiquement à chaque nouvelle activité · dernière mise à jour ${new Date().toLocaleTimeString("fr-FR")}.</p></section>
    ${o.participants === 0 && src() === "real" ? `<p class="muted">Aucun étudiant inscrit pour l'instant : les chiffres apparaîtront avec les premières inscriptions TN/TA.</p>` : ""}`;
  bindSwitch(() => overview(el));
  if (!refresh) watch(el);
}

/* 2. Ressources : consulter, ajouter, modifier, supprimer */
async function resources(el) {
  const r = await A("/admin/resources");
  let theme = "", q = "";
  const draw = () => {
    const rows = r.resources.filter((x) => (!theme || x.theme === theme) && (!q || x.title.toLowerCase().includes(q)));
    $("#rt").innerHTML = rows.map((x) => `<tr><td><span class="t" dir="auto">${esc(x.title)}</span><span class="meta">${esc(x.activity_type === "quiz" ? "Mini-quiz" : r.types[x.activity_type] || x.activity_type)} · <bdi>${LANG[x.lang] || x.lang}</bdi> · ${x.duration_min} min</span></td><td>${esc(r.themes[x.theme] || x.theme)}</td><td class="n">${x.students}</td>
      <td class="actions"><button class="linkbtn" data-edit="${x.id}">Modifier</button><button class="linkbtn del" data-del="${x.id}">Supprimer</button></td></tr>`).join("") || `<tr><td colspan="4" class="muted">Aucune ressource.</td></tr>`;
    $("#count").textContent = `${rows.length} ressource${rows.length > 1 ? "s" : ""}`;
    $$("[data-edit]").forEach((b) => (b.onclick = () => form(r.resources.find((x) => x.id === +b.dataset.edit))));
    $$("[data-del]").forEach((b) => (b.onclick = () => remove(r.resources.find((x) => x.id === +b.dataset.del))));
  };
  const reload = async () => { await resources(el); };
  const form = (x = null) => {
    const v = x || { title: "", description: "", theme: Object.keys(r.themes)[0], activity_type: "resource", lang: "fr", week: 1, duration_min: 15, url: "", content: "", source: "" };
    const isQuiz = v.activity_type === "quiz";
    const opt = (o, sel) => Object.entries(o).map(([k, l]) => `<option value="${k}" ${k === sel ? "selected" : ""}>${esc(l)}</option>`).join("");
    const m = modal(`<h3>${x ? "Modifier la ressource" : "Ajouter une ressource"}</h3>
      <form id="rf" class="form">
        <div class="field"><label for="f-title">Titre</label><input class="input" id="f-title" name="title" required minlength="3" maxlength="200" value="${esc(v.title)}"></div>
        <div class="field"><label for="f-desc">Description courte</label><textarea class="input" id="f-desc" name="description" rows="2" maxlength="1000">${esc(v.description || "")}</textarea></div>
        <div class="row">
          <div class="field"><label for="f-theme">Thème</label><select class="input" id="f-theme" name="theme">${opt(r.themes, v.theme)}</select></div>
          <div class="field"><label for="f-type">Type</label>${isQuiz ? `<input class="input" value="Mini-quiz" disabled><input type="hidden" name="activity_type" value="quiz">` : `<select class="input" id="f-type" name="activity_type">${opt(r.types, v.activity_type)}</select>`}</div>
        </div>
        <div class="row">
          <div class="field"><label for="f-lang">Langue</label><select class="input" id="f-lang" name="lang">${opt(LANG, v.lang)}</select></div>
          <div class="field"><label for="f-week">Semaine du cours</label><input class="input" id="f-week" name="week" type="number" min="1" max="20" value="${v.week}"></div>
          <div class="field"><label for="f-dur">Durée (min)</label><input class="input" id="f-dur" name="duration_min" type="number" min="1" max="600" value="${v.duration_min}"></div>
        </div>
        ${isQuiz ? `<p class="muted small">Les questions du mini-quiz sont conservées telles quelles.</p>` : `
        <div class="field"><label for="f-url">Adresse de la ressource (lien externe)</label><input class="input" id="f-url" name="url" type="url" placeholder="https://…" value="${esc(v.url || "")}"></div>
        <div class="field"><label for="f-content">ou contenu rédigé dans la plateforme</label><textarea class="input" id="f-content" name="content" rows="4">${esc(v.content || "")}</textarea></div>`}
        <div class="field"><label for="f-src">Source</label><input class="input" id="f-src" name="source" maxlength="120" value="${esc(v.source || "")}"></div>
        <p class="err" id="ferr"></p>
        <div class="row-btns"><button class="btn small" type="submit">Enregistrer</button><button class="btn ghost small" type="button" id="n">Annuler</button></div>
      </form>`);
    $("#n", m.el).onclick = m.close;
    $("#rf", m.el).onsubmit = async (e) => {
      e.preventDefault();
      const f = Object.fromEntries(new FormData(e.target));
      const body = { ...f, week: +f.week, duration_min: +f.duration_min, url: f.url || (x?.url && isQuiz ? x.url : null), content: f.content || (isQuiz ? x.content : null), source: f.source || null };
      try {
        await A(x ? `/admin/resources/${x.id}` : "/admin/resources", { method: x ? "PUT" : "POST", body });
        m.close(); toast(x ? "Ressource modifiée." : "Ressource ajoutée au catalogue."); reload();
      } catch (err) { $("#ferr", m.el).textContent = err.message; }
    };
  };
  const remove = (x) => {
    const m = modal(`<h3>Supprimer « ${esc(x.title)} » ?</h3><p class="muted">Elle disparaît du catalogue et ne sera plus recommandée.${x.students ? ` ${x.students} étudiant${x.students > 1 ? "s l'ont" : " l'a"} déjà consultée : leur historique est conservé.` : ""}</p>
      <div class="row-btns"><button class="btn danger small" id="y">Supprimer</button><button class="btn ghost small" id="n">Annuler</button></div>`);
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => {
      try { await A(`/admin/resources/${x.id}`, { method: "DELETE" }); m.close(); toast("Ressource supprimée."); reload(); }
      catch (err) { m.close(); toast(err.message); }
    };
  };
  el.innerHTML = `<div class="toolbar">
      <input class="input" id="q" type="search" placeholder="Rechercher un titre" aria-label="Rechercher un titre">
      <select class="input" id="th" aria-label="Filtrer par thème"><option value="">Tous les thèmes</option>${Object.entries(r.themes).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>
      <span class="muted" id="count"></span>
      <button class="btn small" id="add">Ajouter une ressource</button></div>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Ressource</th><th>Thème</th><th class="n" title="Nombre d'étudiants réels l'ayant ouverte">Étudiants</th><th></th></tr></thead><tbody id="rt"></tbody></table></div>
    <p class="muted small">Toute modification est prise en compte immédiatement par le moteur. Une ressource ajoutée n'a pas encore de popularité : elle est d'abord proposée selon son thème, son type et sa langue.</p>`;
  $("#q").oninput = (e) => { q = e.target.value.trim().toLowerCase(); draw(); };
  $("#th").onchange = (e) => { theme = e.target.value; draw(); };
  $("#add").onclick = () => form();
  draw();
}

/* Feedback et qualité des ressources : consultation seule des retours réellement enregistrés (base lue en mode=ro) */
async function feedback(el) {
  const r = await A(`/admin/feedback?source=${src()}`);
  const pct = (n, p) => (p == null ? "—" : `${n} · ${String(p).replace(".", ",")} %`);
  const num = (v, d = 1) => (v == null ? "—" : Number(v).toLocaleString("fr-FR", { maximumFractionDigits: d }));
  el.innerHTML = `${srcSwitch()}${synNote()}
    <div class="figures">
      <div><b>${r.feedback_total}</b><span>retours enregistrés</span></div>
      <div><b>${r.with_feedback}</b><span>ressources avec au moins un retour</span></div>
      <div><b>${r.without_feedback}</b><span>ressources sans retour</span></div>
    </div>
    <p class="muted small">Consultation seule : rien n'est modifié. Note moyenne et votes : dernier avis de chaque étudiant sur la ressource. Mini-quiz : moyenne de toutes les tentatives (sur 100). Retours : toutes les notes, tous les votes et toutes les tentatives de quiz enregistrés, changements d'avis compris. « — » : aucun retour de ce type.</p>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Ressource</th><th class="n">Note moyenne</th><th class="n">Utile</th><th class="n">Pas utile</th><th class="n">Score moyen des quiz</th><th class="n">Retours</th></tr></thead>
    <tbody>${r.resources.map((x) => `<tr><td><span class="t" dir="auto">${esc(x.title)}</span>${x.type ? `<span class="meta">${esc(x.type)}</span>` : ""}</td>
      <td class="n">${x.rating_n ? `${num(x.rating_avg, 2)} ★ <span class="muted small">(${x.rating_n} note${x.rating_n > 1 ? "s" : ""})</span>` : "—"}</td>
      <td class="n">${pct(x.useful_n, x.useful_pct)}</td><td class="n">${pct(x.not_useful_n, x.not_useful_pct)}</td>
      <td class="n">${x.quiz_n ? `${num(x.quiz_avg)} / 100 <span class="muted small">(${x.quiz_n} tentative${x.quiz_n > 1 ? "s" : ""})</span>` : "—"}</td>
      <td class="n"><b>${x.feedback_total}</b></td></tr>`).join("") || `<tr><td colspan="6" class="muted">Aucun retour pour l'instant : les notes, votes et mini-quiz des étudiants apparaîtront ici.</td></tr>`}</tbody></table></div>`;
  bindSwitch(() => feedback(el));
}

/* 3. Étudiants : identifiant choisi (si l'étudiant l'a accepté), alias, pseudonyme ; jamais de mot de passe */
async function students(el) {
  const r = await A(`/admin/students?source=${src()}`);
  el.innerHTML = `${srcSwitch()}${synNote()}
    <p class="muted">${r.total} compte${r.total > 1 ? "s" : ""}. L'identifiant choisi n'apparaît que si l'étudiant a accepté qu'il soit visible (notice 2.0) ; sinon, il reste sous son alias et son pseudonyme. Les mots de passe ne sont pas consultables.</p>
    <div class="tbl-wrap"><table class="tbl"><thead><tr><th>Identifiant</th><th>Alias</th><th>Pseudonyme</th><th>Cohorte</th><th>Inscription</th><th>Consentement</th><th class="n">Ressources ouvertes</th><th>Dernière activité</th></tr></thead>
    <tbody>${r.students.map((s) => `<tr><td>${s.display_name ? `<b>${esc(s.display_name)}</b>` : `<span class="muted">non communiqué</span>`}</td><td>${esc(s.alias)}</td><td class="mono">${short(s.pseudo_id)}</td><td>${esc(s.cohort || (s.onboarded ? "—" : "préférences non remplies"))}</td><td>${day(s.created_at)}</td><td>v${esc(s.consent_version)} · ${day(s.consent_ts)}</td><td class="n">${s.consulted}</td><td>${s.last_activity ? when(s.last_activity) : "—"}</td></tr>`).join("") || `<tr><td colspan="8" class="muted">Aucun compte.</td></tr>`}</tbody></table></div>`;
  bindSwitch(() => students(el));
}

/* 4. Recommandations : le moteur fonctionne-t-il ? que sert-il ? */
async function recommendations(el) {
  const [h, e, x] = await Promise.all([api("/health"), A("/admin/etl"), A(`/admin/logs?source=${src()}&kind=exposures&limit=200`)]);
  const lists = [];
  for (const row of x.rows) {
    let l = lists.find((y) => y.rec_id === row.rec_id);
    if (!l) { if (lists.length === 6) continue; l = { rec_id: row.rec_id, ts: row.ts, pid: row.pseudo_id, version: row.model_version, items: [] }; lists.push(l); }
    l.items.push(row);
  }
  const p95 = h.recommend_p95_ms;
  el.innerHTML = `
    <section class="block"><h2 class="section-title">État du moteur</h2>
      <table class="tbl"><tbody>
        <tr><th>Statut</th><td>${h.status === "ok" ? "En service" : esc(h.status)}</td></tr>
        <tr><th>Version servie</th><td>${esc(h.model_version)}</td></tr>
        <tr><th>Temps de réponse (95 % des requêtes)</th><td>${p95 != null ? `${Math.round(p95)} ms ${p95 <= 100 ? "· objectif de 100 ms respecté" : "· au-dessus de l'objectif de 100 ms"}` : "pas encore de requête"}</td></tr>
        <tr><th>Ressources au catalogue</th><td>${h.catalog_size}</td></tr>
      </tbody></table></section>
    <section class="block"><div class="section-head"><h2 class="section-title">Dernières recommandations servies</h2>${srcSwitch()}</div>${synNote()}
      ${lists.length ? `<ul class="plain">${lists.map((l) => `<li><p class="meta">${when(l.ts)} · étudiant ${short(l.pid)} · ${l.items.length} ressources · ${esc(l.version)}</p><p>${l.items.sort((a, b) => a.rank - b.rank).slice(0, 3).map((i) => `${i.rank}. <bdi>${esc(i.title || "ressource supprimée")}</bdi>`).join(" &nbsp;·&nbsp; ")}${l.items.length > 3 ? " …" : ""}</p></li>`).join("")}</ul>`
      : `<p class="muted">Aucune recommandation servie pour l'instant.</p>`}</section>
    <section class="block"><h2 class="section-title">Mise à jour du modèle</h2>
      <p>Le modèle est réentraîné automatiquement à partir des nouvelles interactions, puis contrôlé avant d'être servi. Vous pouvez aussi lancer une mise à jour maintenant.</p>
      <button class="btn small" id="run">Mettre à jour maintenant</button>
      <div class="tbl-wrap" style="margin-top:18px"><table class="tbl"><thead><tr><th>Version</th><th>Créée</th><th>Données</th><th>Contrôle</th><th></th></tr></thead><tbody>
        ${e.versions.slice(0, 8).map((v) => `<tr><td class="mono">${esc(v.version)}</td><td>${when(v.created)}</td><td>${esc(v.trained_on)}</td><td>${esc(v.validation?.decision || "—")}</td><td>${v.active ? "<b>servie</b>" : `<button class="btn ghost small" data-v="${esc(v.version)}">Servir cette version</button>`}</td></tr>`).join("") || `<tr><td colspan="5" class="muted">Aucune version entraînée : la version initiale est servie.</td></tr>`}
      </tbody></table></div></section>
    <section class="block"><h2 class="section-title">Données de démonstration</h2>
      <p class="muted">Pour tester la plateforme sans étudiants : génère des parcours simulés, toujours marqués comme tels et jamais comptés avec les données réelles.</p>
      <div class="row-btns"><button class="btn ghost small" id="sim">Générer des parcours simulés</button><button class="btn ghost small" id="purge">Supprimer les données simulées</button></div>
      <p class="muted small" id="simres"></p></section>`;
  bindSwitch(() => recommendations(el));
  $$("[data-v]").forEach((b) => (b.onclick = async () => { await A("/admin/model/activate", { method: "POST", body: { version: b.dataset.v } }); toast(`Version ${b.dataset.v} servie.`); recommendations(el); }));
  $("#run").onclick = async () => {
    $("#run").disabled = true; $("#run").textContent = "Mise à jour…";
    const r = await A("/admin/etl/run", { method: "POST", body: { include_synthetic: false } });
    toast(r.status === "busy" ? "Une mise à jour est déjà en cours." : `Version ${r.model_version} créée${r.promoted ? " et servie" : " (non servie : contrôle non concluant)"}.`, 5000);
    recommendations(el);
  };
  $("#sim").onclick = async () => { $("#simres").textContent = "Génération…"; const s = await A("/admin/simulate", { method: "POST", body: { n_users: 24, days: 10 } }); $("#simres").textContent = `${s.synthetic_users} parcours simulés créés.`; };
  $("#purge").onclick = async () => { const s = await A("/admin/simulate", { method: "DELETE" }); $("#simres").textContent = `${s.rows_deleted} lignes simulées supprimées.`; };
}

/* 5. Données et confidentialité : consentements et effacements (Loi 09-08) */
async function privacy(el) {
  const [p, pol] = await Promise.all([A("/admin/privacy"), api("/policy")]);
  el.innerHTML = `
    <section class="block"><h2 class="section-title">Consentement</h2>
      <p>Version en vigueur de la notice : <b>${esc(p.policy_version)}</b>. Aucun compte ne peut être créé sans consentement.</p>
      <table class="tbl"><thead><tr><th>Version acceptée</th><th class="n">Comptes réels</th></tr></thead><tbody>${p.consents.map((c) => `<tr><td>${esc(c.version)}${c.version === p.policy_version ? " (en vigueur)" : ""}</td><td class="n">${c.n}</td></tr>`).join("") || `<tr><td colspan="2" class="muted">Aucun compte.</td></tr>`}</tbody></table>
      ${p.outdated_consents ? `<p class="note">${p.outdated_consents} compte(s) ont accepté une version antérieure de la notice.</p>` : ""}</section>
    <section class="block"><h2 class="section-title">Demandes d'effacement</h2>
      <p class="muted">Chaque étudiant efface lui-même son historique ou son compte depuis « Mes données » ; l'effacement est immédiat. Ce registre ne garde que la date et la portée, sans identifier l'étudiant.</p>
      <table class="tbl"><thead><tr><th>Date</th><th>Portée</th><th class="n">Lignes supprimées</th></tr></thead><tbody>${p.erasures.map((x) => `<tr><td>${when(x.ts)}</td><td>${x.scope === "account" ? "Compte supprimé" : "Historique effacé"}</td><td class="n">${x.rows_deleted}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">Aucune demande.</td></tr>`}</tbody></table></section>
    <section class="block"><h2 class="section-title">Cadre</h2>
      <p>Loi n° 09-08 · autorité de contrôle : ${esc(pol.authority)}. Les identifiants de connexion sont pseudonymisés ; l'export et l'effacement sont accessibles à chaque étudiant.</p></section>
    <section class="block" id="bk"><h2 class="section-title">Gestion des sauvegardes de la base de données</h2><p class="muted">Chargement de l'état…</p></section>`;
  await backups($("#bk")).catch((e) => { if (e.status === 401) throw e; $("#bk").innerHTML += `<p class="note">État des sauvegardes indisponible : ${esc(e.message)}</p>`; });
}

/* Sauvegardes : copie cohérente de la base active + récupération depuis Backblaze B2 (sans jamais écraser la base) */
const size = (n) => (n == null ? "—" : n < 1024 ? `${n} o` : n < 1048576 ? `${(n / 1024).toFixed(1).replace(".", ",")} Ko` : `${(n / 1048576).toFixed(2).replace(".", ",")} Mo`);
async function saveFile(path, body) {
  const res = await A(path, { method: "POST", body, raw: true });
  if (!res.ok) {
    let d = null; try { d = await res.json(); } catch { /* vide */ }
    if (res.status === 401) { session.clear(); location.hash = "#/login"; }
    throw new Error(d?.detail || res.statusText);
  }
  const blob = await res.blob();
  const name = /filename="?([^";]+)"?/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "learnify_backup.db";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  return { name, size: blob.size, integrity: res.headers.get("X-Backup-Integrity") };
}
async function backups(el) {
  const s = await A("/admin/backup/status");
  const db = s.database, ls = s.litestream;
  const gen = ls.generation ? ` · génération ${esc(ls.generation)}` : "";
  const lastWal = ls.last_local_wal_utc ? ` · dernière copie locale du WAL par Litestream : ${when(ls.last_local_wal_utc)}` : "";
  const repl = {
    active: `<b>Active</b> : processus Litestream en cours${gen}${lastWal}. L'envoi vers Backblaze B2 se confirme avec « Vérifier maintenant ».`,
    non_configuree: `<b>Non configurée</b> — sans les variables LITESTREAM_*, la base est perdue à chaque redémarrage de Render`,
    non_detectee: `<b>Non détectée</b> : aucun processus Litestream trouvé sur le serveur (consulter les logs Render)`,
  }[ls.state] || `<b>Non vérifié</b> : l'état du processus n'a pas pu être déterminé depuis l'application. Consulter les logs Render ou « Vérifier maintenant ».`;
  el.innerHTML = `<h2 class="section-title">Gestion des sauvegardes de la base de données</h2>
    <table class="tbl"><tbody>
      <tr><th>Base de données active</th><td>${db.exists ? `${size(db.size_bytes)} (+ ${size(db.wal_bytes)} en attente dans le journal) · contrôle rapide : ${db.quick_check === "ok" ? "ok" : esc(db.quick_check)}` : "introuvable"}</td></tr>
      <tr><th>Réplication Litestream</th><td>${repl}</td></tr>
      <tr><th>Sauvegarde Backblaze B2</th><td id="b2s">${s.replica_check_available ? `non vérifiée · <button class="btn ghost small" id="b2chk">Vérifier maintenant</button>` : "indisponible (Litestream non configuré)"}</td></tr>
      ${ls.bucket ? `<tr><th>Emplacement</th><td class="mono">${esc(ls.bucket)} · ${esc(ls.endpoint_host || "")}</td></tr>` : ""}
    </tbody></table>
    <h3>Télécharger une sauvegarde</h3>
    <p class="muted">Crée une copie cohérente de la base en service (sans l'interrompre), vérifie son intégrité, puis la télécharge sur cet appareil. Le fichier contient les comptes pseudonymisés et les empreintes des mots de passe (jamais les mots de passe) : conservez-le en lieu sûr et ne le partagez pas.</p>
    <button class="btn small" id="bkdl">Télécharger une sauvegarde</button> <span class="muted small" id="bkres"></span>
    <h3>Récupérer une sauvegarde depuis Backblaze B2</h3>
    <p class="muted">Reconstruit la base à partir de Backblaze B2 dans un fichier séparé, vérifié, que vous pouvez télécharger. <b>La base en service n'est jamais modifiée.</b> La remettre en production demande une opération hors ligne avec redémarrage du service (voir la procédure dans la documentation).</p>
    <div class="row-btns"><label class="small" for="b2ts">État à une date (facultatif)</label><input class="input" id="b2ts" type="datetime-local" step="1" style="max-width:240px">
      <button class="btn ghost small" id="b2r" ${s.replica_check_available ? "" : "disabled"}>Récupérer depuis B2</button></div>
    <div id="b2res" class="muted small"></div>`;
  $("#bkdl").onclick = async () => {
    const b = $("#bkdl"); b.disabled = true; $("#bkres").textContent = "Création de la copie…";
    try { const f = await saveFile("/admin/backup/download"); $("#bkres").textContent = `${f.name} · ${size(f.size)} · intégrité : ${f.integrity}`; toast("Sauvegarde téléchargée."); }
    catch (e) { $("#bkres").textContent = `Échec : ${e.message}`; toast("La sauvegarde a échoué."); }
    finally { b.disabled = false; }
  };
  $("#b2chk")?.addEventListener("click", async () => {
    $("#b2s").textContent = "Interrogation de Backblaze B2…";
    try {
      const r = await A("/admin/backup/replica?refresh=true");
      $("#b2s").textContent = r.available ? `disponible · dernière sauvegarde connue : ${when(r.last_backup_utc)} · ${r.generations.length} génération(s) · vérifié ${when(r.checked_utc)}` : "aucune sauvegarde trouvée sur B2";
    } catch (e) { $("#b2s").textContent = `vérification impossible : ${e.message}`; }
  });
  $("#b2r").onclick = () => {
    const v = $("#b2ts").value, ts = v ? new Date(v).toISOString().replace(/\.\d{3}Z$/, "Z") : null;
    const m = modal(`<h3>Récupérer une sauvegarde depuis Backblaze B2 ?</h3>
      <p>La base sera reconstruite ${ts ? `dans son état du <b>${esc(new Date(v).toLocaleString("fr-FR"))}</b>` : "dans son dernier état sauvegardé"}, dans un <b>fichier séparé</b>. La base en service n'est pas modifiée ni arrêtée.</p>
      <p class="muted">Conseil : téléchargez d'abord une sauvegarde de la base active.</p>
      <div class="row-btns"><button class="btn small" id="y">Je confirme la récupération</button><button class="btn ghost small" id="n">Annuler</button></div>`);
    $("#n", m.el).onclick = m.close;
    $("#y", m.el).onclick = async () => {
      m.close(); $("#b2r").disabled = true; $("#b2res").textContent = "Récupération depuis Backblaze B2…";
      try {
        const r = await A("/admin/backup/b2/restore", { method: "POST", body: { confirm: true, timestamp: ts } });
        const c = r.counts || {};
        $("#b2res").innerHTML = `Fichier récupéré et vérifié : <b>${esc(r.filename)}</b> · ${size(r.size_bytes)} · intégrité : ${esc(r.integrity)} · ${c.users ?? 0} compte(s), ${c.events ?? 0} interaction(s), ${c.request_log ?? 0} ligne(s) de journal. Base active non modifiée.
          <br><button class="btn small" id="b2dl">Télécharger le fichier récupéré</button>`;
        $("#b2dl").onclick = async () => {
          try { const f = await saveFile(`/admin/backup/b2/download/${encodeURIComponent(r.download_token)}`); toast(`${f.name} téléchargé.`); $("#b2dl").remove(); }
          catch (e) { toast(e.message); }
        };
      } catch (e) { $("#b2res").textContent = `Échec : ${e.message}`; }
      finally { $("#b2r").disabled = false; }
    };
  };
}

const VIEWS = { overview, resources, feedback, students, recommendations, privacy };
