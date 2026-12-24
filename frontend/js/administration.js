// Point d'entrée de l'ESPACE ADMINISTRATEUR (/administration) : sa propre page de connexion (mot de passe
// administrateur), sa propre session vérifiée par le serveur, sa propre navigation.
// Aucun code de l'espace étudiant n'est chargé ici.
import { admin } from "./views/admin.js";
import { session } from "./admin/session.js";

const root = document.getElementById("app");
const escHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function route() {
  const [page] = (location.hash || "").replace(/^#\/?/, "").split("/").filter(Boolean);
  if (!page) { location.replace(session.get() ? "#/overview" : "#/login"); return; }
  try { await admin(root, page); }
  catch (e) {
    console.error(e);
    root.innerHTML = `<div class="page"><h1 class="page-title">Une erreur est survenue</h1><p class="muted">${escHtml(e.message || e)}</p><a class="btn" href="#/overview">Retour</a></div>`;
  } finally {
    window.scrollTo({ top: 0 });
  }
}
window.addEventListener("hashchange", route);
route();
