// Point d'entrée de l'ESPACE ÉTUDIANT (/etudiant) : sa propre connexion, sa propre session, sa propre navigation.
// Aucun code de l'espace administrateur n'est chargé ici.
import { join, login, onboarding, consent } from "./views/access.js";
import { home, recos, history, catalog, data, closeDrawer } from "./views/student.js";
import { session } from "./etudiant/session.js";

const root = document.getElementById("app");
const escHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function route() {
  const [top, sub] = (location.hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  closeDrawer();
  try {
    switch (top) {
      case undefined: location.replace(session.get() ? "#/app" : "#/login"); return; // /etudiant : espace ou connexion
      case "join": return await join(root);
      case "login": return await login(root);
      case "onboarding": return await onboarding(root);
      case "consent": return await consent(root);
      case "app": return await ({ recos, history, catalog, data }[sub] || home)(root);
      default: location.hash = session.get() ? "#/app" : "#/login";
    }
  } catch (e) {
    console.error(e);
    root.innerHTML = `<div class="page"><h1 class="page-title">Une erreur est survenue</h1><p class="muted">${escHtml(e.message || e)}</p><a class="btn" href="#/app">Retour à mon espace</a></div>`;
  } finally {
    window.scrollTo({ top: 0 });
  }
}
window.addEventListener("hashchange", route);
route();
