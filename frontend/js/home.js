// Point d'entrée de l'ACCUEIL (/) : présente les deux espaces, sans charger ni l'un ni l'autre.
// Les anciens liens à hachage (/#/login, /#/admin/…) sont redirigés vers l'espace correspondant.
import { landing } from "./views/landing.js";

const legacy = (location.hash || "").replace(/^#\/?/, "");
const [top, sub] = legacy.split("/");
if (top === "admin") location.replace("/administration#/" + (sub && sub !== "login" ? sub : "login"));
else if (["login", "join", "onboarding", "app"].includes(top)) location.replace("/etudiant#/" + legacy);
else landing(document.getElementById("app"));
