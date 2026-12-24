// Page d'accueil publique : une phrase, deux boutons, trois étapes.
import { session } from "../api.js";
import { brand, APP_NAME } from "../ui.js";

export async function landing(root) {
  const s = session.get();
  root.innerHTML = `
  <div class="landing">
    <header class="top">${brand()}
      <nav>${s ? `<a class="btn small" href="#/app">Mon espace</a>` : `<a class="btn ghost small" href="#/login">Se connecter</a>`}</nav>
    </header>
    <main class="hero">
      <p class="eyebrow">Master 2 Systèmes Intelligents pour l'Éducation · ENS Meknès</p>
      <h1>Trouve plus vite les bonnes ressources du cours.</h1>
      <p class="lede">${APP_NAME} te propose les ressources du module que tu n'as pas encore ouvertes, selon tes centres d'intérêt et ce que consultent les autres étudiants. Chaque proposition dit pourquoi elle t'est faite.</p>
      <div class="cta">${s ? `<a class="btn" href="#/app">Accéder à mon espace</a>` : `<a class="btn" href="#/join">Créer mon compte</a><a class="btn ghost" href="#/login">J'ai déjà un compte</a>`}</div>
    </main>
    <ol class="steps-intro">
      <li><span>1</span><div><b>Tu choisis tes thèmes</b><p>Ta cohorte (TN ou TA) et 3 à 5 thèmes qui t'intéressent.</p></div></li>
      <li><span>2</span><div><b>Tu reçois tes recommandations</b><p>Une courte liste, avec la raison de chaque choix.</p></div></li>
      <li><span>3</span><div><b>Tu gardes la main sur tes données</b><p>Consentement explicite, export et suppression à tout moment.</p></div></li>
    </ol>
    <footer class="foot">
      <span>Mini-projet M2 SIE · ENS Meknès, Université Moulay Ismaïl · 2026–2027</span>
      <a href="#/admin">Espace enseignant</a>
    </footer>
  </div>`;
}
