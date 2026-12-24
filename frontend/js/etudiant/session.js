// Session de l'ESPACE ÉTUDIANT uniquement (jamais lue par l'espace administrateur).
import { request } from "../api.js";

const KEY = "learnify.etudiant";
["oi.session", "oi.admin"].forEach((k) => localStorage.removeItem(k)); // anciens emplacements (version précédente)

export const session = {
  get: () => JSON.parse(localStorage.getItem(KEY) || "null"),
  set: (s) => localStorage.setItem(KEY, JSON.stringify(s)),
  clear: () => localStorage.removeItem(KEY),
};

export const api = (path, opts = {}) => request(path, { ...opts, token: session.get()?.token });

// Envoi fiable à la fermeture d'onglet (temps de consultation)
export function beacon(path, body) {
  const tok = session.get()?.token;
  fetch(path, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json", Authorization: "Bearer " + tok }, body: JSON.stringify(body) }).catch(() => {});
}
