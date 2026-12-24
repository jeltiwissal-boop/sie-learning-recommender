import { api, session } from "../etudiant/session.js";
import { brand, esc, $, $$, LANG, toast } from "../ui.js";

const side = (title, text) => `
  <aside class="side">
    ${brand("/", "Retour à l'accueil")}
    <div><h2>${title}</h2><p>${text}</p></div>
  </aside>`;

export async function join(root) {
  const pol = await api("/policy");
  let step = 1;
  const render = () => {
    root.innerHTML = `<div class="gate">${side("Créer ton compte", "Avant de commencer, voici ce que la plateforme enregistre et comment tu gardes la main sur tes données.")}
    <main class="main">
      <div class="steps"><i class="on"></i><i class="${step > 1 ? "on" : ""}"></i><i></i></div>
      ${step === 1 ? `
        <p class="step-label">Étape 1 sur 3 · Consentement</p>
        <h1>Avant de commencer</h1>
        <div class="consent">
          <h4>Finalité</h4><p>${esc(pol.purpose)}</p>
          <h4>Données collectées (minimisation)</h4><ul>${pol.collected.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>Jamais collectées</h4><ul>${pol.never_collected.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>Étude pédagogique</h4><p>${esc(pol.ab_test)}</p>
          <h4>Tes droits</h4><ul>${pol.rights.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
          <h4>Conservation & autorité</h4><p>${esc(pol.retention)}. Autorité de contrôle : ${esc(pol.authority)}.</p>
        </div>
        <label class="check"><input type="checkbox" id="ok"><span>J'ai lu ces informations et je consens librement au traitement décrit. Je sais que je peux retirer ce consentement et supprimer mes données à tout moment.</span></label>
        <div style="display:flex;gap:12px"><button class="btn" id="next" disabled>J'accepte et je continue</button><a class="btn ghost" href="/">Je refuse</a></div>`
      : `
        <p class="step-label">Étape 2 sur 3 · Compte</p>
        <h1>Choisis un identifiant</h1>
        <p class="muted">E-mail universitaire ou pseudo. Il n'est jamais enregistré en clair ; dans la plateforme, tu apparais sous un alias.</p>
        <form id="f" style="margin-top:22px">
          <div class="field"><label>Identifiant</label><input class="input" name="identifier" autocomplete="username" required minlength="3"></div>
          <div class="field"><label>Mot de passe (8 caractères min.)</label><input class="input" type="password" name="password" autocomplete="new-password" required minlength="8"></div>
          <p class="err" id="err"></p>
          <button class="btn">Créer mon compte</button>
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
  root.innerHTML = `<div class="gate">${side("Espace étudiant", "Tes recommandations tiennent compte de tes dernières consultations.")}
    <main class="main"><h1>Connexion étudiant</h1>
      <form id="f" style="margin-top:20px">
        <div class="field"><label>Identifiant</label><input class="input" name="identifier" autocomplete="username" required></div>
        <div class="field"><label>Mot de passe</label><input class="input" type="password" name="password" autocomplete="current-password" required></div>
        <p class="err" id="err"></p>
        <div style="display:flex;gap:12px;align-items:center"><button class="btn">Se connecter</button><a href="#/join" class="muted">Créer un compte</a></div>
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
  const st = { cohort: me.cohort, themes: new Set(me.onboarding?.themes || []), formats: new Set(me.onboarding?.formats || []), langs: new Set(me.onboarding?.langs || ["fr"]) };
  root.innerHTML = `<div class="gate">${side("Tes préférences", "Tant que tu n'as rien consulté, tes recommandations reposent sur ces réponses. Ensuite, elles tiennent compte de tes consultations.")}
  <main class="main" style="max-width:860px">
    <div class="steps"><i class="on"></i><i class="on"></i><i class="on"></i></div>
    <p class="step-label">Étape 3 sur 3 · Préférences</p>
    <h1>Bienvenue, ${esc(me.alias)}</h1>
    <div class="field"><label>Ta cohorte</label>
      <div class="cohort-pick">
        <div class="cohort ${st.cohort === "TN" ? "on" : ""}" data-c="TN"><b>TN</b><span class="muted">Temps Normal</span></div>
        <div class="cohort ${st.cohort === "TA" ? "on" : ""}" data-c="TA"><b>TA</b><span class="muted">Temps Aménagé</span></div>
      </div></div>
    <div class="field"><label>Thèmes qui t'intéressent (3 à 5)</label><div class="pebbles" id="th">${Object.entries(themes).map(([k, v]) => `<span class="pebble ${st.themes.has(k) ? "on" : ""}" data-k="${k}">${esc(v)}</span>`).join("")}</div></div>
    <div class="field"><label>Formats préférés (facultatif)</label><div class="pebbles" id="fo">${Object.entries(FORMATS).map(([k, v]) => `<span class="pebble ${st.formats.has(k) ? "on" : ""}" data-k="${k}">${v}</span>`).join("")}</div></div>
    <div class="field"><label>Langues de lecture</label><div class="pebbles" id="la">${Object.entries(LANG).map(([k, v]) => `<span class="pebble ${st.langs.has(k) ? "on" : ""}" data-k="${k}">${v}</span>`).join("")}</div></div>
    <p class="err" id="err"></p>
    <button class="btn" id="go">Voir mes recommandations</button>
  </main></div>`;
  $$(".cohort").forEach((c) => (c.onclick = () => { st.cohort = c.dataset.c; $$(".cohort").forEach((x) => x.classList.toggle("on", x === c)); }));
  const multi = (id, set, max) => $$(`#${id} .pebble`).forEach((p) => (p.onclick = () => {
    const k = p.dataset.k;
    if (set.has(k)) set.delete(k); else { if (max && set.size >= max) return toast(`${max} au maximum`); set.add(k); }
    p.classList.toggle("on", set.has(k));
  }));
  multi("th", st.themes, 5); multi("fo", st.formats); multi("la", st.langs);
  $("#go").onclick = async () => {
    if (!st.cohort) return ($("#err").textContent = "Indique ta cohorte (TN ou TA).");
    if (st.themes.size < 3) return ($("#err").textContent = "Choisis au moins 3 thèmes.");
    try {
      const u = await api("/me/onboarding", { method: "PUT", body: { cohort: st.cohort, themes: [...st.themes], formats: [...st.formats], langs: [...st.langs] } });
      session.set({ ...session.get(), user: u });
      location.hash = "#/app";
    } catch (e) { $("#err").textContent = e.message; }
  };
}
