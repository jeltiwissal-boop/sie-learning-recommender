// Client HTTP minimal : jeton porteur stocké localement (pseudonyme uniquement, jamais d'identifiant brut).
const KEY = "oi.session", AKEY = "oi.admin";
export const session = {
  get: () => JSON.parse(localStorage.getItem(KEY) || "null"),
  set: (s) => localStorage.setItem(KEY, JSON.stringify(s)),
  clear: () => localStorage.removeItem(KEY),
  // Jeton administrateur : gardé pour l'onglet ouvert seulement (sessionStorage), jamais d'un jour à l'autre.
  admin: () => sessionStorage.getItem(AKEY),
  setAdmin: (t) => sessionStorage.setItem(AKEY, t),
  clearAdmin: () => sessionStorage.removeItem(AKEY),
};
localStorage.removeItem(AKEY); // ancien emplacement : on efface tout jeton administrateur resté dans le navigateur
export async function api(path, { method = "GET", body, admin = false, raw = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  const tok = admin ? session.admin() : session.get()?.token;
  if (tok) headers.Authorization = "Bearer " + tok;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined, keepalive: method !== "GET" });
  if (raw) return res;
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) {
    // session administrateur expirée, révoquée ou absente : on oublie le jeton et on redemande le mot de passe
    if (admin && res.status === 401) { session.clearAdmin(); if (location.hash.startsWith("#/admin")) location.hash = "#/admin/login"; }
    const msg = Array.isArray(data?.detail) ? data.detail.map(d => d.msg).join(" · ") : (data?.detail || res.statusText);
    const err = new Error(msg); err.status = res.status; throw err;
  }
  return data;
}
// Envoi fiable à la fermeture d'onglet (temps de consultation)
export function beacon(path, body) {
  const tok = session.get()?.token;
  fetch(path, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json", Authorization: "Bearer " + tok }, body: JSON.stringify(body) }).catch(() => {});
}
