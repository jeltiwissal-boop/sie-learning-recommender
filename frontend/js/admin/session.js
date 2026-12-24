// Session de l'ESPACE ADMINISTRATEUR uniquement (jamais lue par l'espace étudiant).
// Gardée pour l'onglet ouvert seulement (sessionStorage) ; le serveur la vérifie et peut la révoquer.
import { request } from "../api.js";

const KEY = "learnify.admin";
localStorage.removeItem("oi.admin"); sessionStorage.removeItem("oi.admin"); // anciens emplacements

export const session = {
  get: () => sessionStorage.getItem(KEY),
  set: (t) => sessionStorage.setItem(KEY, t),
  clear: () => sessionStorage.removeItem(KEY),
};

// Session expirée ou révoquée pendant l'utilisation : retour à la page de connexion administrateur.
export const api = (path, opts = {}) => request(path, {
  ...opts, token: session.get(),
  onUnauthorized: () => { session.clear(); if (location.hash !== "#/login") location.hash = "#/login"; },
});
