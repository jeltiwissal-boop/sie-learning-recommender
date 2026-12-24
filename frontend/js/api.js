// Client HTTP minimal : jeton porteur stocké localement (pseudonyme uniquement, jamais d'identifiant brut).
const KEY = "oi.session", AKEY = "oi.admin";
export const session = {
  get: () => JSON.parse(localStorage.getItem(KEY) || "null"),
  set: (s) => localStorage.setItem(KEY, JSON.stringify(s)),
  clear: () => localStorage.removeItem(KEY),
  admin: () => localStorage.getItem(AKEY),
  setAdmin: (t) => localStorage.setItem(AKEY, t),
  clearAdmin: () => localStorage.removeItem(AKEY),
};
export async function api(path, { method = "GET", body, admin = false, raw = false } = {}) {
  const headers = { "Content-Type": "application/json" };
  const tok = admin ? session.admin() : session.get()?.token;
  if (tok) headers.Authorization = "Bearer " + tok;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined, keepalive: method !== "GET" });
  if (raw) return res;
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) {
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
