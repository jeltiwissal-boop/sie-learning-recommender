// Page d'accueil publique : une phrase et deux accès distincts, chacun vers son propre espace (URL séparées).
// Elle ne lit aucune session : chaque espace gère seul son authentification.
import { brand, footer, APP_NAME } from "../ui.js";

export async function landing(root) {
  root.innerHTML = `
  <div class="landing">
    <header class="top">${brand("/")}</header>
    <main class="hero">
      <p class="eyebrow">Master 2 Systèmes Intelligents pour l'Éducation · ENS Meknès</p>
      <h1>Trouve plus vite les bonnes ressources du cours.</h1>
      <p class="lede">${APP_NAME} propose à chaque étudiant les ressources du module qu'il n'a pas encore ouvertes, selon ses centres d'intérêt et ce que consultent les autres étudiants. Chaque proposition dit pourquoi elle est faite.</p>
    </main>
    <section class="spaces" aria-labelledby="choose">
      <h2 id="choose">Choisis ton espace</h2>
      <div class="space-grid">
        <div class="space">
          <h3>Espace étudiant</h3>
          <p>Reçois tes recommandations, consulte le catalogue et gère tes données.</p>
          <div class="cta"><a class="btn" href="/etudiant">Se connecter</a><a class="btn ghost" href="/etudiant#/join">Créer un compte</a></div>
        </div>
        <div class="space">
          <h3>Espace administrateur</h3>
          <p>Gère les ressources, suis les comptes étudiants et le moteur de recommandation.</p>
          <div class="cta"><a class="btn" href="/administration#/login">Connexion administrateur</a></div>
        </div>
      </div>
    </section>
    <ol class="steps-intro">
      <li><span>1</span><div><b>Tu choisis tes thèmes</b><p>Ta cohorte (TN ou TA) et 3 à 5 thèmes qui t'intéressent.</p></div></li>
      <li><span>2</span><div><b>Tu reçois tes recommandations</b><p>Une courte liste, avec la raison de chaque choix.</p></div></li>
      <li><span>3</span><div><b>Tu gardes la main sur tes données</b><p>Consentement explicite, export et suppression à tout moment.</p></div></li>
    </ol>
    ${footer()}
  </div>`;
}
