// Routeur à hachage — aucune étape de build, modules ES natifs.
import { landing } from "./views/landing.js";
import { join, login, onboarding } from "./views/access.js";
import { ecosystem, progress, history, catalog, data, closeDrawer } from "./views/student.js";
import { admin, stopTimers } from "./views/admin.js";

const root = document.getElementById("app");
let lastTop = null;

async function route() {
  const parts = (location.hash || "#/").replace(/^#\/?/, "").split("/").filter(Boolean);
  const [top, sub] = parts;
  const isAdmin = top === "admin";
  if (!isAdmin) { stopTimers(); document.body.classList.remove("dark"); }
  if (top !== "app") closeDrawer();
  // en quittant l'observatoire, on reconstruit entièrement la page
  if (lastTop === "admin" && !isAdmin) root.innerHTML = "";
  if (isAdmin && lastTop !== "admin") root.innerHTML = "";
  lastTop = top;
  try {
    switch (top) {
      case undefined: return await landing(root);
      case "join": return await join(root);
      case "login": return await login(root);
      case "onboarding": return await onboarding(root);
      case "app":
        closeDrawer();
        return await ({ progress, history, catalog, data }[sub] || ecosystem)(root);
      case "admin": return await admin(root, sub || "overview");
      default: location.hash = "#/";
    }
  } catch (e) {
    console.error(e);
    root.innerHTML = `<div class="gate" style="padding:80px"><div><h2>Une erreur est survenue</h2><p class="muted">${String(e.message || e)}</p><a class="btn" href="#/">Retour</a></div></div>`;
  } finally {
    window.scrollTo({ top: 0 });
  }
}
window.addEventListener("hashchange", route);
route();
// Les graphiques mesurent leur conteneur : on redessine après un redimensionnement significatif.
let lastW = innerWidth, rt;
addEventListener("resize", () => { clearTimeout(rt); rt = setTimeout(() => { if (Math.abs(innerWidth - lastW) > 80 && (location.hash || "").startsWith("#/admin")) { lastW = innerWidth; route(); } }, 350); });
