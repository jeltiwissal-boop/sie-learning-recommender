import { api, session } from "../api.js";
import { brand, esc, $, $$, LANG, toast, blobPath } from "../ui.js";

const side = (title, text) => `
  <aside class="side">
    ${brand("#/", "Retour à l'accueil").replace('class="brand"', 'class="brand" style="color:var(--ivory)"').replace("<b>", '<b style="color:var(--ivory)">')}
    <svg viewBox="0 0 400 400" style="position:absolute;right:-90px;top:20%;width:460px;opacity:.16">${[0, 1, 2, 3, 4, 5].map((i) => `<path d="${blobPath(200, 200, 50 + i * 28, .18, 5 + i)}" fill="none" stroke="#F6F4EC" stroke-width="1.2"/>`).join("")}</svg>
    <div><h2>${title}</h2><p style="margin-top:18px">${text}</p></div>
    <div class="kicker" style="color:var(--sage)">Loi n° 09-08 · CNDP · pseudonymisation HMAC-SHA256</div>
  </aside>`;

export async function join(root) {
  const pol = await api("/policy");
  let step = 1;
  const render = () => {
    root.innerHTML = `<div class="gate">${side("Ton parcours, <em>tes données</em>, tes règles.", "Avant toute chose, voici précisément ce que la plateforme collecte, pourquoi, et comment tu gardes la main.")}
    <main class="main">
      <div class="steps"><i class="on"></i><i class="${step > 1 ? "on" : ""}"></i><i></i></div>
      ${step === 1 ? `
        <div class="kicker">Étape 1 / 3 · consentement éclairé · version ${esc(pol.version)}</div>
        <h1>Avant de commencer, <em>lis ceci.</em></h1>
        <div class="consent">
          <h4>Finalité</h4><p>${esc(pol.purpose)}</p>
          <h4>Données collectées (minimisation)</h4><ul>${pol.collected.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>Jamais collectées</h4><ul>${pol.never_collected.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>A/B test académique</h4><p>${esc(pol.ab_test)}</p>
          <h4>Tes droits</h4><ul>${pol.rights.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>Conservation & autorité</h4><p>${esc(pol.retention)}. Autorité de contrôle : ${esc(pol.authority)}.</p>
        </div>
        <label class="check"><input type="checkbox" id="ok"><span>J'ai lu ces informations et je consens librement au traitement décrit. Je sais que je peux retirer ce consentement et supprimer mes données à tout moment.</span></label>
        <div style="display:flex;gap:12px"><button class="btn" id="next" disabled>Je consens et je continue <span class="arrow">→</span></button><a class="btn ghost" href="#/">Je refuse</a></div>`
      : `
        <div class="kicker">Étape 2 / 3 · compte pseudonymisé</div>
        <h1>Choisis un <em>identifiant</em>.</h1>
        <p class="muted" style="margin-top:-4px">E-mail universitaire ou pseudo : il ne sera <b>jamais stocké en clair</b>, seulement son empreinte HMAC-SHA256 (<span class="mono">stu_…</span>). Tu apparaîtras sous un alias végétal.</p>
        <form id="f" style="margin-top:22px">
          <div class="field"><label>Identifiant</label><input class="input" name="identifier" autocomplete="username" required minlength="3"></div>
          <div class="field"><label>Mot de passe (8 caractères min.)</label><input class="input" type="password" name="password" autocomplete="new-password" required minlength="8"></div>
          <p class="err" id="err"></p>
          <button class="btn">Créer mon espace <span class="arrow">→</span></button>
        </form>`}
    </main></div>`;
    if (step === 1) {
      $("#ok").onchange = (e) => ($("#next").disabled = !e.target.checked);
      $("#next").onclick = () => { step = 2; render(); };
    } else {
      $("#f").onsubmit = async (e) => {
        e.preventDefault();
        const fd = new FormData(e.target);
        try {
          const r = await api("/auth/register", { method: "POST", body: { identifier: fd.get("identifier"), password: fd.get("password"), consent: { accepted: true, policy_version: pol.version } } });
          session.set({ token: r.token, user: r.user });
          location.hash = "#/onboarding";
        } catch (err) { $("#err").textContent = err.message; }
      };
    }
  };
  render();
}

export function login(root) {
  root.innerHTML = `<div class="gate">${side("Connexion à <em>l'espace étudiant</em>.", "Vos recommandations s'actualisent à partir de vos consultations et de la popularité récente du cours.")}
    <main class="main"><div class="kicker">Connexion</div><h1>Reprendre <em>ton parcours</em>.</h1>
      <form id="f" style="margin-top:20px">
        <div class="field"><label>Identifiant</label><input class="input" name="identifier" autocomplete="username" required></div>
        <div class="field"><label>Mot de passe</label><input class="input" type="password" name="password" autocomplete="current-password" required></div>
        <p class="err" id="err"></p>
        <div style="display:flex;gap:12px;align-items:center"><button class="btn">Se connecter <span class="arrow">→</span></button><a href="#/join" class="muted">Pas encore de compte ?</a></div>
      </form></main></div>`;
  $("#f").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      const r = await api("/auth/login", { method: "POST", body: { identifier: fd.get("identifier"), password: fd.get("password") } });
      session.set({ token: r.token, user: r.user });
      location.hash = r.user.onboarding ? "#/app" : "#/onboarding";
    } catch (err) { $("#err").textContent = err.message; }
  };
}

const FORMATS = { cours: "Cours", documents: "Articles & documents", liens: "Liens, docs & dépôts", fiches: "Fiches de synthèse", quiz: "Mini-quiz" };
export async function onboarding(root) {
  if (!session.get()) { location.hash = "#/join"; return; }
  const [{ themes }, me] = await Promise.all([api("/resources"), api("/me")]);
  const st = { cohort: me.cohort, themes: new Set(me.onboarding?.themes || []), formats: new Set(me.onboarding?.formats || []), langs: new Set(me.onboarding?.langs || ["fr"]), level: me.onboarding?.level || "intermédiaire" };
  root.innerHTML = `<div class="gate">${side("Configuration <em>initiale du profil</em>.", "Sans historique, le moteur bascule (patron Switching) sur ce questionnaire d'onboarding pour calculer vos premières recommandations, avant d'intégrer vos interactions.")}
  <main class="main" style="max-width:860px">
    <div class="steps"><i class="on"></i><i class="on"></i><i class="on"></i></div>
    <div class="kicker">Étape 3 / 3 · questionnaire initial (anti cold-start)</div>
    <h1>Bienvenue, <em>${esc(me.alias)}</em>.</h1>
    <div class="field"><label>Ta cohorte</label>
      <div class="cohort-pick">
        <div class="cohort ${st.cohort === "TN" ? "on" : ""}" data-c="TN"><b>TN</b><span class="muted">Temps Normal</span></div>
        <div class="cohort ${st.cohort === "TA" ? "on" : ""}" data-c="TA"><b>TA</b><span class="muted">Temps Aménagé</span></div>
      </div></div>
    <div class="field"><label>Thèmes qui t'intéressent ou que tu dois consolider — 3 à 5</label><div class="pebbles" id="th">${Object.entries(themes).map(([k, v]) => `<span class="pebble ${st.themes.has(k) ? "on" : ""}" data-k="${k}">${esc(v)}</span>`).join("")}</div></div>
    <div class="field"><label>Formats préférés</label><div class="pebbles" id="fo">${Object.entries(FORMATS).map(([k, v]) => `<span class="pebble ${st.formats.has(k) ? "on" : ""}" data-k="${k}">${v}</span>`).join("")}</div></div>
    <div class="field"><label>Langues de lecture</label><div class="pebbles" id="la">${Object.entries(LANG).map(([k, v]) => `<span class="pebble ${st.langs.has(k) ? "on" : ""}" data-k="${k}">${v}</span>`).join("")}</div></div>
    <div class="field"><label>Niveau ressenti en systèmes de recommandation</label><div class="pebbles" id="lv">${["débutant", "intermédiaire", "avancé"].map((v) => `<span class="pebble ${st.level === v ? "on" : ""}" data-k="${v}">${v}</span>`).join("")}</div></div>
    <p class="err" id="err"></p>
    <button class="btn" id="go">Faire pousser mes recommandations <span class="arrow">→</span></button>
  </main></div>`;
  $$(".cohort").forEach((c) => (c.onclick = () => { st.cohort = c.dataset.c; $$(".cohort").forEach((x) => x.classList.toggle("on", x === c)); }));
  const multi = (id, set, max) => $$(`#${id} .pebble`).forEach((p) => (p.onclick = () => {
    const k = p.dataset.k;
    if (set.has(k)) set.delete(k); else { if (max && set.size >= max) return toast(`${max} au maximum`); set.add(k); }
    p.classList.toggle("on", set.has(k));
  }));
  multi("th", st.themes, 5); multi("fo", st.formats); multi("la", st.langs);
  $$("#lv .pebble").forEach((p) => (p.onclick = () => { st.level = p.dataset.k; $$("#lv .pebble").forEach((x) => x.classList.toggle("on", x === p)); }));
  $("#go").onclick = async () => {
    if (!st.cohort) return ($("#err").textContent = "Indique ta cohorte (TN ou TA).");
    if (st.themes.size < 3) return ($("#err").textContent = "Choisis au moins 3 thèmes.");
    try {
      const u = await api("/me/onboarding", { method: "PUT", body: { cohort: st.cohort, themes: [...st.themes], formats: [...st.formats], langs: [...st.langs], level: st.level } });
      session.set({ ...session.get(), user: u });
      location.hash = "#/app";
    } catch (e) { $("#err").textContent = e.message; }
  };
}
