// Primitives d'interface : marque, icônes, toasts, fenêtre de confirmation.
export const $ = (s, r = document) => r.querySelector(s);
export const $$ = (s, r = document) => [...r.querySelectorAll(s)];
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

// Nom de la plateforme : à changer ici seulement (et dans index.html pour l'onglet du navigateur).
export const APP_NAME = "Learnify";
// Logo : un carré bleu et une liste classée (la première ligne, mise en avant, est la ressource recommandée).
export const MARK = `<svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="10" fill="#2251CC"/><circle cx="12" cy="13" r="3" fill="#fff"/><rect x="18" y="11" width="13" height="4" rx="2" fill="#fff"/><rect x="9" y="19" width="22" height="3" rx="1.5" fill="#fff" opacity=".55"/><rect x="9" y="26" width="16" height="3" rx="1.5" fill="#fff" opacity=".55"/></svg>`;
export const brand = (href = "#/", sub = "Ressources recommandées · M2 SIE") =>
  `<a class="brand" href="${href}">${MARK}<span><b>${APP_NAME}</b><small>${sub}</small></span></a>`;

export const ICON = {
  arrow: `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg>`,
  star: `<svg viewBox="0 0 24 24"><path fill="currentColor" d="M12 2.8c.5 0 .9.3 1.1.7l2.2 4.6 5 .7c1 .1 1.4 1.3.7 2l-3.6 3.6.9 5c.2 1-.9 1.7-1.7 1.2L12 18.3l-4.6 2.4c-.9.5-1.9-.3-1.7-1.2l.9-5-3.6-3.6c-.7-.7-.3-1.9.7-2l5-.7 2.2-4.6c.2-.4.6-.6 1.1-.6z"/></svg>`,
};
// Pied de page : membres du projet (liens fournis par l'équipe) et formation.
const LINKEDIN = `<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path fill="currentColor" d="M20.45 20.45h-3.56v-5.57c0-1.33-.02-3.04-1.85-3.04-1.85 0-2.14 1.45-2.14 2.94v5.67H9.35V9h3.41v1.56h.05c.48-.9 1.64-1.85 3.37-1.85 3.6 0 4.27 2.37 4.27 5.46v6.28zM5.34 7.43a2.06 2.06 0 1 1 0-4.13 2.06 2.06 0 0 1 0 4.13zM7.12 20.45H3.56V9h3.56v11.45zM22.22 0H1.77C.79 0 0 .77 0 1.73v20.54C0 23.23.79 24 1.77 24h20.45c.98 0 1.78-.77 1.78-1.73V1.73C24 .77 23.2 0 22.22 0z"/></svg>`;
const MEMBERS = [
  ["Outmane Houmri", "https://www.linkedin.com/in/outmane-houmri-93999036a"],
  ["Wissal Jelti", "https://www.linkedin.com/in/jelti-wissal-58b208387"],
];
export const footer = (extra = "") => `<footer class="site-foot">
  <div class="members"><span class="by">Réalisé par</span>${MEMBERS.map(([n, u]) => `<a href="${u}" target="_blank" rel="noopener noreferrer" aria-label="${n} sur LinkedIn (nouvel onglet)">${LINKEDIN}<span>${n}</span></a>`).join("")}</div>
  <p>Master 2 – Systèmes Intelligents pour l'Éducation (M2 SIE) · École Normale Supérieure de Meknès · Année universitaire 2026–2027</p>${extra}
</footer>`;

export const LANG = { fr: "Français", en: "English", ar: "العربية" };

export function toast(msg, t = 2600) {
  const el = $("#toast"); el.textContent = msg; el.classList.add("on");
  clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), t);
}

export function modal(html) {
  const wrap = document.createElement("div");
  wrap.innerHTML = `<div class="modal-scrim"></div><div class="modal-wrap" role="dialog" aria-modal="true"><div class="modal-box">${html}</div></div>`;
  document.body.appendChild(wrap);
  const onKey = (e) => { if (e.key === "Escape") close(); };
  const close = () => { wrap.remove(); removeEventListener("keydown", onKey); };
  addEventListener("keydown", onKey);
  wrap.querySelector(".modal-scrim").onclick = close;
  wrap.querySelector("input, select, textarea")?.focus();
  return { el: wrap, close };
}
