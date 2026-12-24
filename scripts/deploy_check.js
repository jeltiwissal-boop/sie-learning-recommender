// Vérification de bout en bout d'un déploiement (local, Docker ou Render) avec un vrai navigateur.
//   BASE=https://sie-learning-recommender-xxx.onrender.com ADMIN_PASSWORD=... node scripts/deploy_check.js
// Le compte de test créé est SUPPRIMÉ à la fin (droit à l'effacement) : aucune donnée de test ne reste en base.
// Aucune simulation n'est lancée : les données réelles TN/TA ne sont jamais mélangées à des données de test.
const { chromium, devices } = require("playwright");

const BASE = (process.env.BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
const ADMIN_PW = process.env.ADMIN_PASSWORD || "";
const SHOTS = process.env.SHOTS || "";
const results = [];
const ok = (name, cond, detail = "") => { results.push({ name, ok: !!cond, detail }); console.log(`${cond ? "PASS" : "FAIL"}  ${name}${detail ? "  — " + detail : ""}`); };

(async () => {
  const br = await chromium.launch();
  const ctx = await br.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const pg = await ctx.newPage();
  const errs = [];
  pg.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
  pg.on("pageerror", (e) => errs.push("PAGEERR " + e.message));
  const shot = async (n) => { if (SHOTS) await pg.screenshot({ path: `${SHOTS}/${n}.png`, fullPage: true }); };
  const noCrash = async () => !(await pg.content()).includes("Une erreur est survenue");

  // 0. Santé + démarrage à froid
  const t0 = Date.now();
  const h = await pg.request.get(BASE + "/health", { timeout: 120000 });
  ok("GET /health", h.status() === 200, `${h.status()} en ${((Date.now() - t0) / 1000).toFixed(1)} s · ${JSON.stringify(await h.json())}`);

  // 1. Accueil
  await pg.goto(BASE + "/#/", { waitUntil: "networkidle" });
  ok("Page d'accueil", (await pg.title()).includes("Learnify") && (await pg.locator("h1").count()) > 0, await pg.title());
  await shot("01_accueil");

  // 2. Inscription avec consentement
  const ident = `verif-deploiement-${Date.now()}`, pw = "motdepasse-verif-1";
  await pg.goto(BASE + "/etudiant#/join"); await pg.waitForSelector("#ok");
  await pg.check("#ok"); await pg.click("#next");
  await pg.fill("form input[name=identifier]", ident); await pg.fill("form input[name=password]", pw);
  await pg.click("form button"); await pg.waitForURL(/#\/onboarding/, { timeout: 30000 });
  ok("Inscription (consentement Loi 09-08)", pg.url().includes("#/onboarding"));

  // 3. Onboarding → recommandations
  await pg.click('.cohort[data-c="TN"]');
  for (const t of (await pg.$$("#th .pebble")).slice(0, 3)) await t.click();
  await pg.click("#go"); await pg.waitForURL(/#\/app/, { timeout: 30000 });
  await pg.waitForSelector("[data-i]", { timeout: 60000 });
  const nRec = await pg.locator("[data-i]").count();
  ok("Recommandations affichées (accueil : 3 premières)", nRec >= 3, `${nRec} sur l'accueil`);
  await shot("02_recommandations");

  // 4. Fiche ressource + feedback
  const first = pg.locator("[data-i]").first();
  const itemId = await first.getAttribute("data-i");
  await first.click(); await pg.waitForSelector("#drawer.open, .drawer.open", { timeout: 15000 }).catch(() => {});
  await pg.waitForTimeout(1500);
  const stars = await pg.$$(".star"); if (stars.length >= 4) await stars[3].click();
  const useful = await pg.$('[data-u="useful"]'); if (useful) await useful.click();
  await pg.waitForTimeout(800);
  ok("Fiche ressource + note + « utile »", stars.length >= 4 && !!useful, `ressource ${itemId}`);
  await shot("03_fiche");
  await pg.click(".drawer .close").catch(() => {});

  // 5. Navigation étudiant
  for (const [s, label] of [["recos", "Mes recommandations"], ["history", "Mon historique"], ["catalog", "Catalogue"], ["data", "Mes données"]]) {
    await pg.goto(BASE + "/etudiant#/app/" + s); await pg.waitForTimeout(1500);
    let detail = "";
    if (s === "history") { const txt = await pg.locator("#hs").innerText(); detail = txt.length > 20 ? "consultation enregistrée" : "vide"; ok(label, txt.length > 20 && await noCrash(), detail); }
    else if (s === "recos") { await pg.waitForSelector("#recs [data-i]", { timeout: 20000 }).catch(() => {}); const n = await pg.locator("#recs [data-i]").count(); ok(label, n >= 5 && await noCrash(), `${n} recommandations`); }
    else if (s === "catalog") { await pg.waitForSelector("#ct [data-id]", { timeout: 20000 }).catch(() => {}); const n = await pg.locator("#ct [data-id]").count(); ok(label, n > 0 && await noCrash(), `${n} ressources`); }
    else ok(label, await noCrash());
    await shot("04_" + s);
  }

  // 6. Export des données personnelles (droit d'accès)
  const [dl] = await Promise.all([pg.waitForEvent("download", { timeout: 20000 }), pg.click("#exp")]);
  const path = await dl.path(); const exp = JSON.parse(require("fs").readFileSync(path, "utf8"));
  const raw = JSON.stringify(exp);
  ok("Export JSON des données", raw.length > 50, `${Object.keys(exp).join(", ")}`);
  ok("Export sans identifiant brut (pseudonymisation)", !raw.includes(ident));

  // 7. Déconnexion / reconnexion
  await pg.click("#logout"); await pg.waitForTimeout(800);
  await pg.goto(BASE + "/etudiant#/login"); await pg.waitForSelector("form input[name=identifier]");
  await pg.fill("form input[name=identifier]", ident); await pg.fill("form input[name=password]", pw);
  await pg.click("form button"); await pg.waitForURL(/#\/app/, { timeout: 30000 });
  await pg.waitForSelector("[data-i]", { timeout: 60000 }).catch(() => {});
  ok("Déconnexion puis connexion", pg.url().includes("#/app") && (await pg.locator("[data-i]").count()) > 0);

  // 8. Suppression définitive du compte (droit à l'effacement)
  await pg.goto(BASE + "/etudiant#/app/data"); await pg.waitForSelector("#del");
  await pg.click("#del"); await pg.fill("#cf", "SUPPRIMER"); await pg.click("#y"); await pg.waitForTimeout(1500);
  const relog = await pg.request.post(BASE + "/auth/login", { data: { identifier: ident, password: pw } });
  ok("Suppression du compte (connexion ensuite refusée)", relog.status() === 401 || relog.status() === 404, `HTTP ${relog.status()}`);

  // 9. Latence vue du navigateur (réseau compris)
  const lat = await pg.evaluate(async () => { const t = []; for (let i = 0; i < 20; i++) { const s = performance.now(); await fetch("/health"); t.push(performance.now() - s); } t.sort((a, b) => a - b); return { p50: t[10], p95: t[18] }; });
  ok("Aller-retour HTTP depuis le navigateur", true, `P50 ${lat.p50.toFixed(0)} ms · P95 ${lat.p95.toFixed(0)} ms (réseau inclus)`);

  // 10. Espace administrateur (lecture seule : aucune ressource n'est modifiée)
  if (ADMIN_PW) {
    await pg.goto(BASE + "/administration#/login"); await pg.waitForSelector("input[name=p]");
    await pg.fill("input[name=p]", ADMIN_PW); await pg.click("form button"); await pg.waitForTimeout(2500);
    const sections = ["overview", "resources", "students", "recommendations", "privacy"];
    let bad = [];
    for (const s of sections) { await pg.goto(BASE + "/administration#/" + s); await pg.waitForTimeout(1800); if (!(await noCrash())) bad.push(s); await shot("05_admin_" + s); }
    ok("Espace administrateur (5 pages)", bad.length === 0, bad.length ? "échec : " + bad.join(", ") : "toutes affichées");
  } else ok("Espace administrateur", false, "ADMIN_PASSWORD non fourni : non testé");

  // 11. Téléphone
  const m = await br.newContext({ ...devices["iPhone 13"] }); const mp = await m.newPage();
  await mp.goto(BASE + "/#/", { waitUntil: "networkidle" });
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  ok("Affichage téléphone (iPhone 13)", overflow <= 2, `débordement horizontal ${overflow}px`);
  if (SHOTS) await mp.screenshot({ path: `${SHOTS}/06_mobile.png`, fullPage: false });

  ok("Aucune erreur JavaScript", errs.length === 0, errs.slice(0, 3).join(" | "));
  await br.close();
  const failed = results.filter((r) => !r.ok).length;
  console.log(`\n${results.length - failed}/${results.length} vérifications réussies sur ${BASE}`);
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error("ERREUR", e); process.exit(2); });
