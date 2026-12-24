// Routeur à hachage — aucune étape de build, modules ES natifs.
import { landing } from "./views/landing.js";
import { join, login, onboarding } from "./views/access.js";
import { home, recos, history, catalog, data, closeDrawer } from "./views/student.js";
import { admin } from "./views/admin.js";

const root = document.getElementById("app");
const escHtml = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

async function route() {
  const [top, sub] = (location.hash || "#/").replace(/^#\/?/, "").split("/").filter(Boolean);
  closeDrawer();
  try {
    switch (top) {
      case undefined: return await landing(root);
      case "join": return await join(root);
      case "login": return await login(root);
      case "onboarding": return await onboarding(root);
      case "app": return await ({ recos, history, catalog, data }[sub] || home)(root); // ancienne page « progress » → accueil
      case "admin": return await admin(root, sub || "overview");
      default: location.hash = "#/";
    }
  } catch (e) {
    console.error(e);
    root.innerHTML = `<div class="page"><h1 class="page-title">Une erreur est survenue</h1><p class="muted">${escHtml(e.message || e)}</p><a class="btn" href="#/">Retour à l'accueil</a></div>`;
  } finally {
    window.scrollTo({ top: 0 });
  }
}
window.addEventListener("hashchange", route);
route();
