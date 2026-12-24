// Client HTTP commun, SANS ÉTAT : il ne lit aucune session. Chaque espace (étudiant, administrateur)
// fournit son propre jeton via son module de session (js/etudiant/session.js, js/admin/session.js).
export async function request(path, { method = "GET", body, token, raw = false, onUnauthorized } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined, keepalive: method !== "GET" });
  if (raw) return res;
  let data = null;
  try { data = await res.json(); } catch { /* vide */ }
  if (!res.ok) {
    if (res.status === 401 && token && onUnauthorized) onUnauthorized();
    const msg = Array.isArray(data?.detail) ? data.detail.map((d) => d.msg).join(" · ") : (data?.detail || res.statusText);
    const err = new Error(msg); err.status = res.status; throw err;
  }
  return data;
}
