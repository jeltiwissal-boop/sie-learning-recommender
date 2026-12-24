import { api, session } from "../api.js";
import { brand, blobPath, rng, fmt, esc } from "../ui.js";

function heroArt() {
  const R = rng(11);
  let rings = "";
  for (let i = 0; i < 11; i++) {
    const r = 46 + i * 21;
    rings += `<path class="ring-path" style="animation-delay:${i * .12}s;opacity:${.7 - i * .045}" d="${blobPath(300, 300, r, .14 + i * .008, 30 + i * 7, 11)}"/>`;
  }
  let nodes = "";
  const types = ["#183D32", "#B77B53", "#626D48", "#A7B69B"];
  for (let i = 0; i < 26; i++) {
    const a = R() * Math.PI * 2, rr = 70 + R() * 210, x = 300 + rr * Math.cos(a), y = 300 + rr * Math.sin(a);
    nodes += `<circle class="node" style="animation-delay:${(R() * 5).toFixed(2)}s" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${(2 + R() * 4).toFixed(1)}" fill="${types[i % 4]}"/>`;
    if (i % 3 === 0) nodes += `<path d="M300,300 Q${(300 + x) / 2 + (R() - .5) * 80},${(300 + y) / 2 + (R() - .5) * 80} ${x.toFixed(1)},${y.toFixed(1)}" stroke="#B77B53" stroke-width=".7" fill="none" opacity=".45" class="ring-path" style="animation-delay:${1 + i * .05}s"/>`;
  }
  return `<svg viewBox="0 0 600 600">
    <defs><radialGradient id="core"><stop offset="0" stop-color="#B77B53"/><stop offset="1" stop-color="#183D32"/></radialGradient></defs>
    <g class="orbit">${rings}${nodes}</g>
    <circle cx="300" cy="300" r="26" fill="url(#core)"/>
    <circle cx="300" cy="300" r="34" fill="none" stroke="#B77B53" stroke-width="1" stroke-dasharray="2 4"/>
  </svg>`;
}

export async function landing(root) {
  document.body.classList.remove("dark");
  const s = session.get();
  root.innerHTML = `
  <div class="landing">
    <header class="nav-top">${brand()}
      <nav>
        <a class="btn ghost small" href="#/admin">Observatoire</a>
        ${s ? `<a class="btn small" href="#/app">Mon écosystème <span class="arrow">→</span></a>` : `<a class="btn ghost small" href="#/login">Connexion</a><a class="btn small" href="#/join">Rejoindre <span class="arrow">→</span></a>`}
      </nav>
    </header>
    <section class="hero">
      <svg class="blob" viewBox="0 0 500 500" style="width:46vw;left:-12vw;top:8vh"><path fill="#E8E0D1" d="M421,302Q393,354,348,388Q303,422,240,432Q177,442,130,398Q83,354,69,290Q55,226,93,170Q131,114,192,84Q253,54,316,82Q379,110,414,180Q449,250,421,302Z"/></svg>
      <div>
        <div class="kicker">Master 2 SIE · ENS Meknès · Piste 5 — recommandation causale &amp; impact réel</div>
        <h1 style="margin-top:28px">Recommandation<span class="l2">pédagogique <em>hybride</em></span><span class="l3"><em>pour le M2 SIE.</em></span></h1>
        <p class="lede">Moteur de recommandation éducatif <b>hybride</b>, évalué sans fuite temporelle sur 10,6 millions de traces OULAD, déployé pour les cohortes <b>TN</b> et <b>TA</b> du M2 SIE — explicable, diversifié par MMR, et conforme à la <b>Loi 09-08</b>.</p>
        <div class="cta">
          <a class="btn" href="${s ? "#/app" : "#/join"}">Accéder à la plateforme <span class="arrow">→</span></a>
          <a class="btn ghost" href="#/admin">Ouvrir l'observatoire</a>
        </div>
      </div>
      <div class="hero-art">${heroArt()}
        <span class="marginalia" style="top:6%;right:2%">fig. 1 — topologie du<br>catalogue M2 SIE</span>
        <span class="marginalia" style="bottom:4%;left:4%" id="live-line">API · chargement…</span>
      </div>
    </section>
    <div class="strip"><span>Popularité récente · CBF TF-IDF · Switching · Cascade · MMR λ = 0,7 · piège du clic · contrôle négatif · Loi 09-08 · TN · TA ·</span><span>Popularité récente · CBF TF-IDF · Switching · Cascade · MMR λ = 0,7 · piège du clic · contrôle négatif · Loi 09-08 · TN · TA ·</span></div>
    <section class="chapters" id="chapters"></section>
    <footer class="colophon">
      <span>Organic Intelligence — projet académique M2 SIE, ENS Meknès (Université Moulay Ismaïl), 2026–2027.</span>
      <span>Données personnelles : pseudonymisation HMAC-SHA256 · consentement éclairé · effacement en cascade.</span>
    </footer>
  </div>`;
  try {
    const [card, health] = await Promise.all([api("/model/card"), api("/health")]);
    const t = card.offline.test_results, hyb = t.find((r) => r["Modèle"].startsWith("Hybride final")), pr = t.find((r) => r["Modèle"].startsWith("Popularité récente"));
    const lat = card.offline.latency_inprocess_ms["avec historique"];
    document.getElementById("live-line").innerHTML = `API ${esc(health.status)} · modèle ${esc(health.model_version)} · λ ${String(health.lambda).replace(".", ",")}`;
    document.getElementById("chapters").innerHTML = `
      <div class="chapter c1 fade-in"><div class="n">N° 01 — LE MODÈLE</div><h3>Architecture hybride <em>validée</em>.</h3>
        <p>Popularité récente sur 7 jours (0,75) et filtrage par contenu TF-IDF (0,25), switching vers le profil d'onboarding en démarrage à froid, cascade sur un top-100 puis re-classement MMR. Le NCF et la composante causale ont été évalués, puis écartés par la validation temporelle.</p></div>
      <div class="chapter c2 fade-in"><div class="fig">${(100 * hyb["HR@10"]).toFixed(1).replace(".", ",")}<span style="font-size:.45em"> %</span><small>HR@10 sur 1 500 inscriptions 2014J</small></div>
        <p style="margin-top:20px">nDCG@10 = ${fmt(hyb["nDCG@10"], 3)} · ILD ${fmt(hyb.ILD, 3)} contre ${fmt(pr.ILD, 3)} pour la meilleure baseline · couverture ${fmt(hyb.Coverage, 3)}. Un arbitrage précision / diversité assumé et chiffré.</p></div>
      <div class="chapter c3 fade-in"><div class="n">N° 02 — ANALYSE CAUSALE</div><h3>Résultat du <em>contrôle négatif</em>.</h3>
        <p>Visiter la page d'accueil produit un effet apparent de +0,335 sur la réussite, ce qui signale un confondant latent. La composante causale reste donc fixée à η = 0, et les estimations sont présentées comme associations observées.</p></div>
      <div class="chapter c4 fade-in"><div class="fig">${fmt(lat.p95_ms, 2)}<span style="font-size:.4em"> ms</span><small>P95 du moteur en processus · cible 100 ms</small></div>
        <p style="margin-top:20px">N° 03 — L'éthique : consentement bloquant, pseudonymes <span class="mono">stu_…</span>, export et effacement immédiats, A/B test déclaré.</p></div>
      <div class="formula fade-in">
        <div class="kicker" style="color:var(--sage)">Le score servi à chaque étudiant</div>
        <div class="eq" style="margin-top:18px">i* = argmax [ <b>λ</b> · ( 0,25 · z<sub>CBF</sub> + 0,75 · z<sub>POP</sub> ) − (1 − <b>λ</b>) · max<sub>j∈L</sub> sim(i, j) ]</div>
        <div class="legend">
          <div><b>z_POP</b>Popularité récente W = 7 j, centrée-réduite sur les candidats non vus.</div>
          <div><b>z_CBF</b>Profil TF-IDF (type, semaine, thème, langue), demi-vie de 14 jours.</div>
          <div><b>λ = 0,7</b>Plus petite valeur gardant ≥ 95 % du nDCG de λ = 1 en validation.</div>
          <div><b>Exclusion</b>Les ressources déjà consultées ne sont jamais reproposées.</div>
        </div>
      </div>`;
  } catch (e) { /* page vitrine sans API */ }
}
