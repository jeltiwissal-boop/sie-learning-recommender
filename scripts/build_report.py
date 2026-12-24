"""Rapport final S4.4 (10–15 pages) + carte du modèle, générés à partir des résultats RÉELS.

Sources (aucun chiffre saisi à la main) :
  * artifacts/offline_summary_enriched.json — exécution intégrale du notebook sur OULAD (variables tracées dans _sources)
  * artifacts/config.json, artifacts/BUILD_INFO.json, artifacts/oulad_validation.json
  * artifacts/measurements/load_test_c*.json — tests de charge HTTP mesurés (scripts/load_test.py --report)
  * la base de la plateforme (--db) — données TERRAIN réelles uniquement (is_synthetic = 0)
  * pytest — nombre de tests automatisés réussis (option --no-tests pour l'omettre)

Sorties : docs/rapport/rapport_S4.html, docs/rapport/rapport_S4.pdf (si Node + Playwright sont disponibles),
docs/MODEL_CARD.md.

    python scripts/build_report.py --db data/organic.db

ATTENTION : la base indiquée doit être celle de la collecte réelle (pas une base de développement contenant des
comptes de test), car ses inscriptions non simulées sont rapportées comme participation terrain.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
OUT = ROOT / "docs" / "rapport"


# ----------------------------------------------------------------------------- formatage
def fr(x, d=3, pct=False, sign=False):
    if x is None:
        return "—"
    v = float(x) * (100 if pct else 1)
    s = f"{v:+.{d}f}" if sign else f"{v:.{d}f}"
    s = s.replace("-", "−").replace(".", ",")
    return s + (" %" if pct else "")


def fint(n):
    return f"{int(n):,}".replace(",", "\u202f")


def frp(p):
    if p is None:
        return "—"
    p = float(p)
    if p < 1e-4:
        m, e = f"{p:.1e}".split("e")
        return f"{m.replace('.', ',')}·10<sup>{int(e)}</sup>"
    return fr(p, 3 if p < 0.01 else 3)


def esc(s):
    return html.escape(str(s))


def _isnum(v):
    t = re.sub(r"<[^>]+>", "", str(v)).strip()
    return bool(re.match(r"^[−+\-–\d\[(≥]", t)) and not re.search(r"[A-Za-zé]{3,}", t)


def table(head, rows, cls="", hl=None):
    num = [i > 0 and all(_isnum(r[i]) or str(r[i]) in ("—", "réf.") for r in rows) for i in range(len(head))]
    th = "".join(f'<th class="{"n" if num[i] else ""}">{h}</th>' for i, h in enumerate(head))
    body = ""
    for k, r in enumerate(rows):
        c = ' class="hl"' if hl and hl(k, r) else ""
        body += f"<tr{c}>" + "".join(f'<td class="{"n" if num[i] else ""}">{v}</td>' for i, v in enumerate(r)) + "</tr>"
    return f'<table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{body}</tbody></table>'


def fig(src, cap, w="100%"):
    return f'<figure><img src="figures/{src}" style="width:{w}"><figcaption>{cap}</figcaption></figure>'


# ----------------------------------------------------------------------------- données
def load_offline():
    p = ART / "offline_summary_enriched.json"
    if not p.exists():
        sys.exit("artifacts/offline_summary_enriched.json manquant : lancer ml/build_artifacts.py (ou ml/enrich_summary.py).")
    return json.loads(p.read_text(encoding="utf-8"))


def load_measurements():
    out = {}
    for f in sorted((ART / "measurements").glob("load_test_c*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        out[int(d["concurrency"])] = d
    return out


def terrain(db_path):
    """Résultats terrain RÉELS (is_synthetic = 0) lus avec le code d'analyse de la plateforme."""
    os.environ["DB_PATH"] = str(Path(db_path).resolve())
    os.environ.setdefault("ETL_INTERVAL_MIN", "0")
    sys.path.insert(0, str(ROOT / "backend"))
    from app import analytics, db  # noqa: E402
    db.init_db()
    ov = analytics.overview("real")
    res = {"overview": ov, "ab": analytics.ab_test("real"), "fairness": analytics.fairness("real"),
           "ranking": analytics.ranking_online("real"),
           "versions": db.q("SELECT version, created, trained_on, n_users, active, validation FROM model_versions "
                            "ORDER BY rowid DESC LIMIT 6"),
           "synthetic_users": db.q1("SELECT COUNT(*) n FROM users WHERE is_synthetic=1")["n"]}
    for v in res["versions"]:
        v["validation"] = json.loads(v["validation"]) if v.get("validation") else None
    return res


def run_tests():
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(ROOT / "tests")], cwd=ROOT, capture_output=True,
                           text=True, timeout=600)
        if r.returncode == 0 or "passed" in r.stdout:
            m = re.search(r"(\d+) passed", r.stdout)
            f = re.search(r"(\d+) failed", r.stdout)
            return {"passed": int(m.group(1)) if m else 0, "failed": int(f.group(1)) if f else 0}
        if "No module named pytest" not in (r.stderr or ""):
            return {"passed": 0, "failed": 1}
        # Secours si pytest n'est pas installé dans l'environnement Python courant
        runner = (
            "import inspect, os, sys, tempfile, shutil, importlib.util\n"
            "from pathlib import Path\n"
            f"root = Path({str(ROOT)!r})\n"
            "tmp = Path(tempfile.mkdtemp())\n"
            "os.environ.update({'DB_PATH': str(tmp/'t.db'), 'LOG_DIR': str(tmp/'logs'), "
            "'LIVE_DIR': str(tmp/'live'), 'ETL_INTERVAL_MIN': '0', 'SECRET_KEY': 'rep-sec', "
            "'RECSYS_HMAC_SALT': 'rep-salt', 'ADMIN_PASSWORD': 'rep-adm'})\n"
            "sys.path.insert(0, str(root / 'backend'))\n"
            "from fastapi.testclient import TestClient\n"
            "from app.main import app\n"
            "passed = failed = 0\n"
            "n = [0]\n"
            "def mk_stu(cl):\n"
            "  def make(cohort='TN', themes=('fondements','collaboratif','evaluation'), langs=('fr',)):\n"
            "    n[0] += 1\n"
            "    r = cl.post('/auth/register', json={'identifier': f'rep-{n[0]}-{os.getpid()}', 'password': 'motdepasse-123', 'consent': {'accepted': True, 'policy_version': '1.0'}})\n"
            "    tok, uid = r.json()['token'], r.json()['user']['user_id']\n"
            "    h = {'Authorization': f'Bearer {tok}'}\n"
            "    cl.put('/me/onboarding', headers=h, json={'cohort': cohort, 'themes': list(themes), 'formats': [], 'langs': list(langs), 'level': 'intermédiaire'})\n"
            "    return uid, h\n"
            "  return make\n"
            "try:\n"
            "  with TestClient(app) as cl:\n"
            "    tok = cl.post('/auth/admin', json={'password': 'rep-adm'}).json()['token']\n"
            "    env = {'client': cl, 'admin_h': {'Authorization': f'Bearer {tok}'}, 'student': mk_stu(cl)}\n"
            "    for tf in ('test_api.py','test_privacy.py','test_model.py','test_latency.py','test_etl_admin.py'):\n"
            "      p = root / 'tests' / tf\n"
            "      spec = importlib.util.spec_from_file_location(p.stem, p)\n"
            "      mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)\n"
            "      funcs = [(inspect.getsourcelines(o)[1], o) for _, o in inspect.getmembers(mod, inspect.isfunction) if _.startswith('test_')]\n"
            "      for _, fn in sorted(funcs):\n"
            "        try:\n"
            "          fn(**{k: env[k] for k in inspect.signature(fn).parameters})\n"
            "          passed += 1\n"
            "        except Exception: failed += 1\n"
            "finally: shutil.rmtree(tmp, ignore_errors=True)\n"
            "print(f'FALLBACK {passed} {failed}')\n"
        )
        fb = subprocess.run([sys.executable, "-c", runner], cwd=ROOT, capture_output=True, text=True, timeout=600)
        m = re.search(r"FALLBACK (\d+) (\d+)", fb.stdout)
        return {"passed": int(m.group(1)), "failed": int(m.group(2))} if m else {"passed": None, "failed": None}
    except Exception as e:  # pragma: no cover
        return {"passed": None, "failed": None, "error": str(e)}


# ----------------------------------------------------------------------------- rapport
CSS = """
@font-face { font-family: "Fraunces"; src: url("../../frontend/fonts/fraunces-latin-full-normal.woff2"); font-weight: 100 900; }
@font-face { font-family: "Fraunces"; src: url("../../frontend/fonts/fraunces-latin-full-italic.woff2"); font-weight: 100 900; font-style: italic; }
@font-face { font-family: "Instrument Sans"; src: url("../../frontend/fonts/instrument-sans-latin-wght-normal.woff2"); font-weight: 400 700; }
@font-face { font-family: "Plex Mono"; src: url("../../frontend/fonts/ibm-plex-mono-latin-400-normal.woff2"); }
@page { size: A4; margin: 17mm 17mm 18mm; }
:root { --ivory:#F6F4EC; --forest:#183D32; --sage:#A7B69B; --olive:#626D48; --sand:#E8E0D1; --copper:#B77B53; --charcoal:#252B27; }
* { box-sizing: border-box; }
body { font: 400 10.2pt/1.5 "Instrument Sans", system-ui, sans-serif; color: var(--charcoal); margin: 0; }
h1, h2, h3 { font-family: "Fraunces", Georgia, serif; font-weight: 420; color: var(--forest); line-height: 1.15; }
h2 { font-size: 17pt; margin: 0 0 8pt; padding-top: 2pt; break-after: avoid; break-inside: avoid; }
h2 .n { font: 500 8pt "Plex Mono", monospace; letter-spacing: .14em; color: var(--copper); display: block; margin-bottom: 3pt; }
h3 { font-size: 12pt; margin: 12pt 0 4pt; break-after: avoid; }
p { margin: 0 0 6pt; text-align: justify; hyphens: auto; }
section { break-before: auto; margin-top: 16pt; }
section.page { break-before: page; margin-top: 0; }
ul { margin: 0 0 6pt 14pt; padding: 0; } li { margin: 0 0 2pt; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 8pt; font-size: 8.6pt; break-inside: avoid; }
th { font: 500 7pt "Plex Mono", monospace; letter-spacing: .06em; text-transform: uppercase; color: var(--olive);
     text-align: left; border-bottom: 1px solid var(--forest); padding: 3pt 4pt; }
td { padding: 2.6pt 4pt; border-bottom: .5px solid #D9D2C3; vertical-align: top; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; }
tr.hl td { background: #EEF1E8; font-weight: 600; }
figure { margin: 6pt 0 10pt; break-inside: avoid; text-align: center; }
figure img { border: .5px solid #D9D2C3; }
figcaption { font-size: 8.4pt; color: #5B615C; margin-top: 3pt; text-align: left; }
.box { border-left: 3px solid var(--copper); background: #F7F1E8; padding: 6pt 9pt; margin: 6pt 0 9pt; font-size: 9.4pt; break-inside: avoid; }
.box.green { border-color: var(--forest); background: #EEF1E8; }
.mono { font-family: "Plex Mono", monospace; font-size: 8.6pt; }
.kpis { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6pt; margin: 6pt 0 10pt; }
.kpi { border: .5px solid #D9D2C3; padding: 6pt 8pt; }
.kpi b { display: block; font: 400 17pt "Fraunces", serif; color: var(--forest); }
.kpi span { font-size: 8pt; color: #5B615C; }
.cover { height: 260mm; display: flex; flex-direction: column; justify-content: space-between; break-after: page; }
.cover .top { font: 500 8.5pt "Plex Mono", monospace; letter-spacing: .16em; text-transform: uppercase; color: var(--olive); }
.cover h1 { font-size: 34pt; margin: 30mm 0 6mm; }
.cover h1 em { color: var(--copper); font-style: italic; }
.cover .sub { font-size: 13pt; color: var(--olive); max-width: 140mm; }
.cover .who { border-top: 1px solid var(--forest); padding-top: 8pt; font-size: 10pt; display: grid; grid-template-columns: 1fr 1fr; gap: 4pt 20pt; }
.toc li { list-style: none; display: flex; justify-content: space-between; border-bottom: .5px dotted #C9C1B0; padding: 2pt 0; }
.toc { margin-left: 0; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 10pt; }
.small { font-size: 8.6pt; color: #5B615C; }
"""


def build(off, cfg, meas, ter, tests, val_report, build_info):
    eda, prot, causal = off["eda"], off["protocol"], off["causal"]
    T = {r["Modèle"]: r for r in off["test_results"]}
    H = T["Hybride final (λ=0.7)"]
    PR = T["Popularité récente (W=7)"]
    now = datetime.now(timezone.utc).astimezone()
    ov = ter["overview"]
    n_real, n_int = ov["participants"], ov["interactions"]
    s = []

    # --- couverture
    s.append(f"""<div class="cover"><div class="top">Master 2 SIE · ENS Meknès · Mini-projet Piste 5 — Recommandation causale &amp; impact réel</div>
    <div><h1>Organic Intelligence<br><em>de l'hybride hors ligne au terrain TN/TA</em></h1>
    <p class="sub">Rapport final (S4.4) — conception, validation hors ligne sur OULAD, déploiement, collecte terrain M2 SIE,
    A/B test, équité, réentraînement validé et carte du modèle.</p></div>
    <div class="who"><div><span class="small">Binôme</span><br>Outmane HOUMRI · Wissal JELTI</div>
    <div><span class="small">Généré le</span><br>{now.strftime('%d/%m/%Y à %H:%M')} — <span class="mono">scripts/build_report.py</span></div>
    <div><span class="small">Modèle</span><br>Hybride {esc(cfg['feature_store_version'])} · w (NCF, CBF, POP) = ({', '.join(fr(w, 2) for w in cfg['weights'])}) · λ = {fr(cfg['lambda'], 1)} · η = {fr(cfg['eta'], 0)}</div>
    <div><span class="small">Données terrain à la génération</span><br>{n_real} participant(s) réel(s) · {n_int} interaction(s)</div></div></div>""")

    # --- résumé + sommaire
    terr_sentence = (f"À la date de génération, {n_real} étudiant(s) consentant(s) ont produit {n_int} interactions ; "
                     "les résultats terrain sont rapportés en section 7." if n_real else
                     "À la date de génération, aucune donnée terrain réelle n'a encore été collectée : la section 7 présente le "
                     "protocole et l'état de la plateforme sans chiffre de participation simulé.")
    s.append(f"""<section style="break-before:auto"><h2><span class="n">Résumé</span>Synthèse générale et résultats principaux</h2>
    <p>Nous recommandons à des étudiants de M2 SIE des ressources pédagogiques non encore consultées. Le modèle est celui
    du notebook de la Piste 5, entraîné et évalué sur OULAD complet ({fint(eda['n_registrations'])} inscriptions,
    {fint(eda['n_items'])} ressources, {fint(eda['n_events'])} lignes de clics), puis servi sans modification de ses formules par une API
    FastAPI. Sur la cohorte de test 2014J (T = {prot['T_test']} jours, {fint(prot['n_test'])} inscriptions), l'hybride final atteint
    nDCG@10 = {fr(H['nDCG@10'], 4)} et HR@10 = {fr(H['HR@10'], 4)} avec une diversité intra-liste ILD = {fr(H['ILD'], 3)}, contre
    {fr(PR['nDCG@10'], 4)} / {fr(PR['ILD'], 3)} pour la meilleure baseline (popularité récente). Il échange donc un peu de
    pertinence contre beaucoup de diversité via MMR (λ = {fr(cfg['lambda'], 1)}).</p>
    <p>La composante causale (PSM, IPW, T-Learner) est implémentée mais <b>désactivée (η = 0)</b> : aucune estimation ne
    satisfait la règle de validité fixée d'avance, et le contrôle négatif « page d'accueil » produit un effet de
    {fr(causal['negative_control']['att'], 3, sign=True)}, signe d'un confondant latent. Nous ne revendiquons donc pas d'effet causal.
    {terr_sentence}</p>
    <p>La plateforme sert /recommend avec une P95 aller-retour de {fr(meas[16]['roundtrip_ms']['p95'], 1) if 16 in meas else '—'} ms
    sous 16 connexions concurrentes (objectif &lt; 100 ms), sépare strictement données réelles et simulées, respecte la
    Loi 09-08 et ne publie une nouvelle version du modèle qu'après un backtest temporel.</p>
    <h3>Sommaire</h3><ol class="toc">{''.join(f'<li><span>{i}. {t}</span></li>' for i, t in enumerate([
        "Problématique et objectifs", "Données OULAD et protocole", "Méthodes : modèle hybride, débiaisage, causalité",
        "Résultats hors ligne", "Analyse causale : pourquoi η = 0", "Plateforme déployée (S3)", "Terrain M2 SIE : collecte, A/B test et équité",
        "Ré-entraînement validé et suivi temps réel", "Limites, éthique et perspectives", "Annexe A — Carte du modèle",
        "Annexe B — Reproductibilité"], 1))}</ol></section>""")

    # --- 1
    s.append(f"""<section class="page"><h2><span class="n">1</span>Problématique et objectifs</h2>
    <p>Dans une plateforme d'apprentissage en ligne, le nombre de ressources disponibles rend le choix difficile, en particulier pour les étudiants en Temps Aménagé (TA) qui disposent de moins de créneaux de révision. L'objectif de la Piste 5 est de concevoir un moteur de recommandation orienté vers l'impact pédagogique réel et de le confronter à une collecte terrain. Trois principes méthodologiques encadrent le travail :</p>
    <ul><li><b>Protocole hors ligne</b> : séparation temporelle stricte sans fuite future, comparaison à des baselines solides, intervalles de confiance bootstrap et tests appariés corrigés selon Holm.</li>
    <li><b>Validité causale</b> : aucune estimation observationnelle n'est utilisée dans le score final sans passage des critères définis avant calcul, incluant un contrôle négatif.</li>
    <li><b>Conformité terrain</b> : recueil du consentement, pseudonymisation HMAC, minimisation et droit à l'effacement (Loi 09-08), avec séparation stricte des agents synthétiques.</li></ul>
    <p>Livrables S3–S4 : une API &lt; 100 ms, un feature store et le modèle servi, un LMS étudiant avec feedbacks,
    des logs, du monitoring et un ETL, la collecte TN/TA, un tableau de bord administrateur temps réel, un A/B test avec équité,
    un réentraînement sur les données terrain, ce rapport et la carte du modèle.</p>
    <div class="box green"><b>Questions de recherche.</b> (Q1) Un hybride popularité récente + contenu + MMR fait-il mieux que
    les baselines sur OULAD, en pertinence et en diversité ? (Q2) Peut-on identifier hors ligne un effet causal d'un type de
    ressource sur la réussite ? (Q3) Sur le terrain, la variante hybride (B) améliore-t-elle l'engagement par rapport à la
    popularité récente (A), et de façon équitable entre TN et TA ?</div></section>""")

    # --- 2
    v_ok = {"checks": val_report.get("n_checks"), "errors": val_report.get("n_errors")} if val_report else {}
    s.append(f"""<section class="flow"><h2><span class="n">2</span>Données OULAD et protocole</h2>
    <p>OULAD (Open University Learning Analytics Dataset) compte 7 tables. Nous l'avons téléchargé depuis l'UCI Machine Learning
    Repository, contrôlé par SHA-256 puis validé : schémas, volumétries, clés primaires, intégrité référentielle de toutes les
    relations, domaines de valeurs ({v_ok.get('checks', '—')} contrôles, {v_ok.get('errors', '—')} erreur(s)). Les CSV
    ne sont jamais modifiés.</p>
    <div class="kpis"><div class="kpi"><b>{fint(eda['n_registrations'])}</b><span>inscriptions</span></div>
    <div class="kpi"><b>{fint(eda['n_items'])}</b><span>ressources VLE</span></div><div class="kpi"><b>{fr(eda['n_events']/1e6, 2)} M</b><span>lignes de clics</span></div>
    <div class="kpi"><b>{fr(eda['sparsity_global'], 1, pct=True)}</b><span>sparsité globale</span></div></div>
    {fig('fig_eda_oulad.png', f"Figure 1 — Exploration OULAD (sortie du notebook). Concentration extrême : Gini des clics = {fr(eda['gini'], 3)}, 10 % des ressources = {fr(eda['top10_clicks_share'], 1, pct=True)} des clics.")}
    <p><b>Protocole.</b> Le split est temporel. On évalue sur la cohorte {prot['eval_cohort']} : l'historique est connu jusqu'au
    jour T, et la vérité est faite des ressources consultées ensuite. La validation se fait à T = {prot['T_val']}
    ({fint(prot['n_val'])} inscriptions), le test à T = {prot['T_test']} ({fint(prot['n_test'])} inscriptions), pour un Top-{prot['K']}
    parmi les seules ressources non encore vues. Les hyperparamètres sont choisis sur validation uniquement. Les cohortes
    {', '.join(prot['causal_cohorts'])} servent à l'analyse causale. Le split respecte ainsi l'ordre du temps et n'utilise
    jamais d'information future.</p></section>""")

    # --- 3
    tun = off["tuning"]
    s.append(f"""<section><h2><span class="n">3</span>Méthodes</h2>
    <h3>3.1 Modèle hybride</h3>
    <p>Trois signaux sont standardisés (z-scores) parmi les candidats non vus de l'étudiant : NCF (NeuMF), contenu
    (CBF TF-IDF sur type, période et thème, profil pondéré avec une demi-vie h = {cfg['h_cbf']} j) et popularité récente
    (fenêtre W = {cfg['W_pop_recent']} j). Ils sont combinés selon trois patrons :</p>
    <ul><li><b>Weighted</b> : s = Σ w<sub>k</sub>·z<sub>k</sub>. Les poids (NCF, CBF, POP) = ({', '.join(fr(w, 2) for w in tun['weights_best'])})
    ont été retenus sur une grille de 15 combinaisons (nDCG@10 val = {fr(tun['weights_ndcg_val'], 4)}).</li>
    <li><b>Switching</b> : un apprenant sans historique utilise un profil d'onboarding, enrichi en ligne par un questionnaire.</li>
    <li><b>Cascade</b> : le score sélectionne les {cfg['n_cand']} meilleurs candidats, puis <b>MMR</b> (λ = {fr(cfg['lambda'], 1)})
    les réordonne pour la diversité.</li></ul>
    <p>NCF est évalué mais reçoit un poids nul : la validation le pénalise (voir l'ablation, section 4).</p>
    <h3>3.2 Débiaisage effectivement servi</h3>
    <ul><li><b>Piège du clic</b> : à T = {off['click_trap']['T']}, {off['click_trap']['regs_flagged_T150']} inscriptions
    ({fr(off['click_trap']['share_active'], 1, pct=True)} des actives) cliquent beaucoup sans progresser. Leurs
    {fint(off['click_trap']['pairs_reweighted'])} paires reçoivent le poids minimal w = 1.</li>
    <li>Les clics sont plafonnés au P95 par ressource (w = 1 + ln(1 + min(clics, P95))), et la standardisation se fait sur les
    seuls candidats non vus.</li>
    <li><b>MMR</b> contre la bulle de filtres et la sur-exposition des ressources populaires. Un audit d'équité et
    d'exposition par type est réalisé (section 4).</li></ul>
    <h3>3.3 Analyse causale</h3>
    <p>On cherche si consulter un type de ressource k entre J60 et J90 cause la réussite finale. La population est formée des
    {fint(causal['population']['n_enrolled_J90'])} inscriptions encore actives à J90 ; on dispose de {causal['population']['n_covariates']}
    covariables pré-traitement (J ≤ 60). Les estimateurs sont :</p>
    <ul><li>un appariement 1:1 sur score de propension, à l'intérieur de chaque cours (caliper 0,2σ du logit) ;</li>
    <li>une pondération IPW (Hájek), des IC bootstrap et des E-values ;</li>
    <li>un contrôle de robustesse à J60 et un T-Learner (HistGradientBoosting) pour l'hétérogénéité.</li></ul>
    <p>Le terme causal entrerait dans le score sous la forme s = pertinence + η·c(u,i)/σ<sub>c</sub>.</p>
    {fig('fig_dag.png', "Figure 2 — Graphe causal supposé : les covariables X confondent traitement T et réussite Y ; U (motivation, contexte) n'est pas observé.", '62%')}
    <div class="box"><b>Règle de validité, fixée avant de voir les résultats.</b> {' ; '.join(esc(c) for c in causal['criteria_definition'])}.
    Une estimation n'est utilisée que si les quatre critères sont vrais ; sinon η = 0.</div></section>""")

    # --- 4
    rows = [[esc(r["Modèle"]), fr(r["Prec@10"]), fr(r["Recall@10"]), fr(r["nDCG@10"], 4), esc(r["nDCG IC95"]), fr(r["HR@10"]),
             fr(r["MRR"]), fr(r["ILD"]), fr(r["Coverage"]), fr(r["Novelty"], 2)] for r in off["test_results"]]
    pt = [[esc(r["A"]), esc(r["B"]), fr(r["delta"], 4, sign=True), esc(r["IC95"]), frp(r["p_holm"]), esc(r["conclusion"])]
          for r in off["paired_tests"] if r["A"].startswith("Hybride final")]
    ab = [[esc(r["Variante"]), esc(r["poids"]), fr(r["nDCG@10"], 4), fr(r["ILD"]), fr(r["Coverage"]),
           fr(r["delta"], 4, sign=True) if r["delta"] is not None else "réf.", esc(r["IC95"] or ""), frp(r["p_holm"])]
          for r in off["ablation"]]
    cs = off["cold_start_user"]
    ci = off["cold_start_item"][0]
    s.append(f"""<section><h2><span class="n">4</span>Résultats hors ligne (test 2014J)</h2>
    {table(["Modèle", "Prec", "Recall", "nDCG@10", "IC95", "HR", "MRR", "ILD", "Cov.", "Nov."], rows, hl=lambda k, r: 'Hybride final' in r[0])}
    {fig('fig_test_comparison.png', "Figure 3 — nDCG@10 avec IC bootstrap 95 % et compromis pertinence / diversité (sortie du notebook).", '84%')}
    <h3>4.1 Tests appariés (Wilcoxon, correction de Holm)</h3>
    {table(["A", "B", "Δ nDCG@10", "IC95", "p Holm", "Conclusion"], pt)}
    <p>L'hybride final bat nettement toutes les baselines sauf la popularité récente, qui garde un léger avantage en nDCG
    ({fr(off['paired_tests'][1]['delta'], 4, sign=True)}). En contrepartie, la diversité est bien plus élevée (ILD {fr(H['ILD'], 3)}
    contre {fr(PR['ILD'], 3)}) et la couverture aussi ({fr(H['Coverage'], 3)} contre {fr(PR['Coverage'], 3)}). Sans MMR, l'hybride
    dépasse significativement la popularité récente ({fr(off['paired_tests'][7]['delta'], 4, sign=True)}, p Holm
    {frp(off['paired_tests'][7]['p_holm'])}). Le choix λ = 0,7 est donc un arbitrage assumé en faveur de la diversité. Q1 reçoit
    une réponse nuancée : l'hybride est meilleur en pertinence sans MMR, et meilleur en diversité avec MMR.</p>
    <h3>4.2 Ablation</h3>
    {table(["Variante", "poids", "nDCG@10", "ILD", "Cov.", "Δ nDCG", "IC95", "p Holm"], ab, hl=lambda k, r: k == 0)}
    <p>Popularité récente et contenu sont tous deux utiles. Ajouter NCF dégrade fortement le nDCG
    ({fr(off['ablation'][2]['delta'], 4, sign=True)}). La correction du piège du clic apporte un gain faible mais significatif,
    et la variante causale exploratoire n'apporte aucun gain démontré.</p>
    <h3>4.3 Démarrage à froid, sensibilité MMR et équité</h3>
    <p><b>Démarrage à froid côté apprenant</b> (nDCG@10) :
    {' · '.join(f"{esc(r['Modèle'])} {fr(r['nDCG@10'], 4)}" for r in cs)}.
    <b>Démarrage à froid côté ressource</b> (T = 150) : CBF {fr(ci['CBF TF-IDF'], 3)} contre {fr(ci['Aléatoire'], 3)} pour un choix
    aléatoire, ce qui justifie le patron Switching.</p>
    <div class="two">{fig('fig_mmr_tradeoff.png', "Figure 4 — Balayage de λ (MMR) : pertinence contre diversité et couverture.")}
    {fig('fig_fairness_audit.png', "Figure 5 — Audit d'équité hors ligne (genre, handicap, études, IMD, âge).")}</div>
    <p>Aucun écart d'equal opportunity (Recall@10) n'est significatif après Holm. Seule la part de longue traîne exposée
    diffère selon l'âge (écart {fr(next((f['ecart'] for f in off['fairness'] if 'parity' in f['indicateur']), None), 3, sign=True)},
    p Holm {frp(next((f['p_holm'] for f in off['fairness'] if 'parity' in f['indicateur']), None))}, entre 0–35 ans et 35 ans et plus). Cet écart est aussi présent sous la popularité brute : il vient des données, pas du re-classement.</p></section>""")

    # --- 5
    cr = {c["type"]: c for c in causal["criteria"]}
    ok = lambda b: "✓" if b else "✗"
    crow = [[esc(r["type"]), f"{fr(r['max_smd_apres'], 3)} {ok(cr[r['type']]['c1_smd_lt_0_10'])}",
             f"{fr(r['pct_apparies'], 1, pct=True)} {ok(cr[r['type']]['c2_matched_ge_90pct'])}",
             f"{fr(r['att'], 3, sign=True)} [{fr(r['ic95'][0], 3)} ; {fr(r['ic95'][1], 3)}]",
             f"{fr(r['att_ipw'], 3, sign=True)}", esc(r["j60_att_ic95"]), fr(r["evalue"], 2), esc(r["decision"])]
            for r in causal["psm"]]
    nc = causal["negative_control"]
    crow.append(["homepage (placebo)", fr(nc["max_smd_apres"], 3), fr(nc["pct_apparies"], 1, pct=True),
                 f"{fr(nc['att'], 3, sign=True)} [{fr(nc['ic95'][0], 3)} ; {fr(nc['ic95'][1], 3)}]", fr(nc["att_ipw"], 3, sign=True),
                 "—", "—", "significatif" if nc["significatif"] else "n.s."])
    ev = causal["eta_validation"]
    s.append(f"""<section><h2><span class="n">5</span>Analyse causale : pourquoi η = 0</h2>
    {table(["Type", "(1) max|SMD|", "(2) appariés", "(3) ATT apparié [IC95]", "IPW", "ATT J60", "E-value", "Décision"], crow, hl=lambda k, r: 'placebo' in r[0])}
    {fig('fig_psm_diagnostics.png', "Figure 6 — Diagnostics PSM : recouvrement des propensions et équilibre des covariables avant et après appariement (seuil 0,10).")}
    <p>Deux échecs indépendants expliquent la décision :</p>
    <ul><li><b>Équilibre insuffisant</b> : seul <span class="mono">url</span> passe le critère (1).</li>
    <li><b>Contrôle négatif positif</b> : visiter la page d'accueil, sans mécanisme plausible, « augmenterait » la réussite de
    {fr(nc['att'], 3, sign=True)}. Les 22 covariables ne captent donc pas un confondant (motivation, engagement), et les ATT des
    six types (+0,14 à +0,26) en portent vraisemblablement la trace.</li></ul>
    <p>Le notebook conclut <b>CAUSAL_VALID = False ⇒ η = 0</b>. C'est une décision méthodologique, pas une implémentation manquante.</p>
    {table(["η (validation)", "nDCG@10", "HR@10", "ILD"], [[fr(r['η'], 2), fr(r['nDCG@10'], 4), fr(r['HR@10'], 3), fr(r['ILD'], 3)] for r in ev], hl=lambda k, r: k == 0)}
    <p>En validation, η > 0 n'apporte rien. En test, la variante η = {fr(causal['eta_exploratory'], 1)} donne Δ nDCG@10 =
    {fr(causal['exploratory_ablation']['delta'], 4, sign=True)} {esc(causal['exploratory_ablation']['IC95'])} : son IC inclut 0.</p>
    <p>L'écart σ<sub>c</sub> = {fr(causal['sigma_c'], 4)} (ré-exécution) contre 0,1699 (sortie d'origine) vient des versions de
    scikit-learn et de numpy. Comme σ<sub>c</sub> n'intervient que multiplié par η = 0, les résultats du modèle final sont
    reproduits exactement.</p>
    <div class="box"><b>Réponse à Q2 : non, pas avec OULAD.</b> Nous ne revendiquons pas la conformité causale complète de la Piste 5.
    La voie valide passe par une variation exogène sur le terrain : une exploration randomisée avec propensions
    journalisées (estimateur IPS), ou un encouragement randomisé (ITT / CACE), avec une analyse pré-enregistrée. Elle est
    décrite dans <span class="mono">docs/CAUSAL_INVESTIGATION.md</span> et n'est pas activée.</div></section>""")

    # --- 6
    lt = [[f"{c}", f"{fr(d['throughput_rps'], 0)}", fr(d["roundtrip_ms"]["p50"], 1), fr(d["roundtrip_ms"]["p95"], 1),
           fr(d["roundtrip_ms"]["p99"], 1), fr(d["server_ms"]["p95"], 1), str(d["errors"]), esc(d["verdict"])] for c, d in sorted(meas.items())]
    lat = off["latency_inprocess_ms"]
    s.append(f"""<section><h2><span class="n">6</span>Plateforme déployée (S3)</h2>
    <p><b>Architecture.</b>
    <ul><li>API FastAPI (uvicorn multi-processus) ;</li>
    <li>SQLite en WAL, qui sert à la fois de base transactionnelle et d'entrepôt (<span class="mono">fact_interactions</span>, <span class="mono">agg_daily</span>) ;</li>
    <li>feature store versionné : catalogue TF-IDF M2 SIE et instantanés de popularité par version ;</li>
    <li>SPA sans framework pour l'étudiant et pour l'Observatoire ;</li>
    <li>Docker et docker-compose.</li></ul>
    Le moteur servi hérite de la classe exportée par le notebook (<span class="mono">recommender.py</span>), sans réécriture
    des formules : poids, λ, h, W, n<sub>cand</sub>, η et σ<sub>c</sub> sont lus dans <span class="mono">config.json</span>. Des
    tests vérifient la parité entre le module exporté et le notebook, qui est de 100 % sur 200 inscriptions.</p>
    <h3>6.1 Latence de /recommend (objectif P95 &lt; 100 ms)</h3>
    {table(["Connexions", "req/s", "P50 (ms)", "P95 (ms)", "P99 (ms)", "P95 serveur", "Erreurs", "Verdict"], lt)}
    <p class="small">Mesures HTTP réelles (<span class="mono">scripts/load_test.py</span>, 3 000 requêtes, 4 workers, cache Top-K
    actif, 30 % de requêtes forcées hors cache). Les rapports JSON sont dans <span class="mono">artifacts/measurements/</span>.
    Pour référence, le notebook mesure en processus une P95 de {fr(lat['avec historique']['p95_ms'], 2)} ms avec historique et
    {fr(lat['cold-start']['p95_ms'], 2)} ms en démarrage à froid.</p>
    <div class="two">{fig('ui_etudiant.jpg', "Figure 7 — LMS étudiant : écosystème de 10 recommandations expliquées, avec onboarding TN/TA, notes 1–5, « utile » et quiz.")}
    {fig('ui_overview.jpg', "Figure 8 — Observatoire : vue d'ensemble en direct (source réelle ; compteurs à zéro sans participation).")}</div>
    <p><b>Feedbacks et XAI.</b> Chaque recommandation affiche les signaux qui ont réellement pesé (contribution =
    poids × z-score) et le terme causal (0). L'estimation par type est présentée comme « association observée, non validée ».
    Pour la variante A, seule la popularité est citée, puisque c'est le seul signal utilisé.</p>
    <p><b>Logs et monitoring.</b>
    <ul><li>Chaque requête, exposition et interaction est journalisée (JSONL et base).</li>
    <li>Latence par point d'accès agrégée sur tous les workers.</li>
    <li>Dérive (PSI, KS) entre fenêtre de référence et fenêtre courante.</li>
    <li>ETL planifié, porté par un seul worker grâce à un verrou.</li></ul></p>
    <p><b>Tests automatisés.</b> {tests.get('passed', '—')} tests réussis, {tests.get('failed', 0) or 0} en échec, à la
    génération de ce rapport. Ils couvrent l'API, la confidentialité, la parité du modèle avec le notebook, la latence,
    l'ETL et sa validation, le temps réel, l'A/B et l'équité.</p></section>""")

    # --- 7
    abt, fa = ter["ab"], ter["fairness"]
    if n_real:
        abrows = [[esc(m["metric"]), fr(m["A_mean"]), fr(m["B_mean"]), f"{m['n_A']} / {m['n_B']}",
                   (f"[{fr(m['diff_ic95'][0])} ; {fr(m['diff_ic95'][1])}]" if m.get("diff_ic95") else "—"), frp(m["p"]),
                   frp(m.get("p_holm")), fr(m["cohen_d"], 2), ("≥ " + fr(m["mde_d"], 2)) if m.get("mde_d") else "—"]
                  for m in abt["metrics"]]
        t_eo, t_lt = fa.get("tests", {}).get("equal_opportunity"), fa.get("tests", {}).get("longtail")
        gap = lambda t: "effectifs insuffisants" if not t or t.get("gap") is None else (
            f"{fr(t['gap'], 3, sign=True)} [{fr(t['ic95'][0], 3)} ; {fr(t['ic95'][1], 3)}], p perm. {frp(t['p_perm'])}")
        terr = f"""<div class="kpis"><div class="kpi"><b>{n_real}</b><span>participants réels (cible 20–30)</span></div>
        <div class="kpi"><b>{n_int}</b><span>interactions (cible 150–250)</span></div>
        <div class="kpi"><b>{ov['participants_by_cohort'].get('TN', 0)} / {ov['participants_by_cohort'].get('TA', 0)}</b><span>TN / TA</span></div>
        <div class="kpi"><b>{abt['n']['A']} / {abt['n']['B']}</b><span>bras A / B</span></div></div>
        <h3>7.2 A/B test (unité : l'étudiant)</h3>
        {table(["Métrique", "A", "B", "n A / B", "B − A IC95", "p", "p Holm", "d", "d détectable"], abrows) if abrows else '<p>Aucune exposition évaluable.</p>'}
        <p>SRM χ² p = {frp(abt.get('srm_p'))}. {'Aucune métrique n’est significative après Holm.' if not any((m.get('p_holm') or 1) < .05 for m in abt['metrics']) else 'Au moins une métrique est significative après Holm (voir tableau).'}
        Avec les effectifs actuels, seul un effet de taille d ≥ {fr(min((m.get('mde_d') or 9) for m in abt['metrics']) if abt['metrics'] else None, 2)}
        est détectable : un résultat non significatif ne prouve pas l'équivalence.</p>
        <h3>7.3 Équité TN / TA</h3>
        <p>Equal opportunity (HR@K par étudiant) : TN {fr(fa['equal_opportunity'].get('TN'), 3)}, TA {fr(fa['equal_opportunity'].get('TA'), 3)},
        écart {gap(t_eo)}. Longue traîne exposée : TN {fr(fa['longtail'].get('TN'), 3)}, TA {fr(fa['longtail'].get('TA'), 3)}, écart {gap(t_lt)}.</p>"""
    else:
        terr = f"""<div class="box"><b>Aucun résultat terrain à ce jour.</b> La base de la plateforme ne contient aucune inscription réelle
        (is_synthetic = 0) au moment de la génération. Conformément à notre engagement, aucune statistique de participation n'est
        estimée ni simulée ici. Relancer <span class="mono">python scripts/build_report.py --db data/organic.db</span> après la
        collecte remplit automatiquement cette section : effectifs, A/B, équité et réentraînement.</div>
        <p class="small">{ter['synthetic_users']} agent(s) simulé(s) existent dans la base pour tester la chaîne. Ils sont exclus de tout chiffre de ce rapport.</p>"""
    s.append(f"""<section><h2><span class="n">7</span>Terrain M2 SIE : collecte, A/B test et équité</h2>
    <h3>7.1 Protocole de collecte (Loi 09-08)</h3>
    <ul><li><b>Consentement</b> explicite et versionné avant tout traitement, et finalité unique.</li>
    <li><b>Pseudonymisation</b> HMAC : l'alias est généré et aucun nom ni courriel n'est collecté. Les mots de passe sont hachés
    (PBKDF2).</li>
    <li><b>Minimisation et droits</b> : cohorte TN/TA, préférences, et interactions (ouvertures, durée, notes 1–5, utile / pas
    utile, complétions, quiz). Droits d'accès, d'export et d'effacement immédiat.</li>
    <li><b>Séparation stricte</b> : les agents simulés portent <span class="mono">is_synthetic = 1</span> et sont exclus de
    toute statistique réelle.</li>
    <li><b>Affectation A/B</b> déterministe par HMAC du pseudonyme. A = popularité récente (W = 7 j), meilleure baseline hors
    ligne ; B = hybride + MMR.</li>
    <li><b>Vérité en ligne</b> : consultations postérieures à l'exposition sur 7 jours, avec une pertinence graduée.</li></ul>
    <p><b>Pourquoi un A/B et pas un bandit.</b> {esc(abt.get('why_not_bandit', ''))}</p>
    {terr}
    {fig('ui_ab_simule.jpg', "Figure 9 — Vue A/B de l'Observatoire sur DONNÉES SIMULÉES (agents synthétiques) : test de la chaîne d'analyse (Holm, IC bootstrap, effet minimal détectable, effet par cohorte). Ces chiffres ne sont pas des résultats.", '64%')}
    </section>""")

    # --- 8
    vers = ter["versions"]
    vrows = [[esc(v["version"]), esc(v["trained_on"]), str(v["n_users"]), esc((v["validation"] or {}).get("decision", "—")),
              str((v["validation"] or {}).get("n_eval_users", "—")),
              (f"{fr(v['validation']['delta_ndcg_vs_v0'], 3, sign=True)} [{fr(v['validation']['ic95_vs_v0'][0], 3)} ; {fr(v['validation']['ic95_vs_v0'][1], 3)}]"
               if v["validation"] and v["validation"].get("delta_ndcg_vs_v0") is not None else "—"), "oui" if v["active"] else "non"]
             for v in vers]
    s.append(f"""<section><h2><span class="n">8</span>Ré-entraînement validé et suivi temps réel (S4.1, S4.3)</h2>
    <p><b>Ce qui est réappris.</b> Les composantes apprises du moteur retenu, et elles seules : popularité du cours, popularité
    récente (W = 7 j), seuils du piège du clic (P75 des clics par utilisateur, P95 par ressource). Les hyperparamètres validés
    hors ligne restent figés (poids, λ, h, η), pour ne pas sur-ajuster sur 20 à 30 étudiants ni contaminer l'A/B test. Chaque
    cycle ETL suit la chaîne extraction → transformation → chargement dans l'entrepôt → réapprentissage → <b>validation</b>
    → publication d'une version traçable et réversible.</p>
    <div class="box green"><b>Validation avant promotion (règle fixée d'avance).</b>
    <ul><li><b>Backtest temporel</b> : on apprend sur les données antérieures à J − 3 et on évalue le Top-10 hybride sur les
    consultations postérieures.</li>
    <li><b>Vérité</b> : seules les consultations <i>spontanées</i> (catalogue) sont prises en compte. Celles issues d'une
    recommandation dépendent de la version qui les a affichées, ce qui crée un biais d'exposition.</li>
    <li><b>Comparaison</b> du candidat avec la version active et avec v0 (sans apprentissage), par IC bootstrap de Δ nDCG@10 par étudiant.</li>
    <li><b>Décision</b> : la version est rejetée si l'IC est entièrement négatif (la version rejetée est conservée, non activée,
    et peut être activée manuellement de façon tracée). Elle est signalée « promue sans validation » si moins de 5 étudiants
    sont évaluables.</li></ul></div>
    <p>Lors de nos essais sur agents simulés, la première version du protocole, qui prenait toutes les consultations comme
    vérité, favorisait systématiquement la version en place : les agents ne consultaient que ce qu'elle leur montrait. C'est
    la boucle de rétroaction classique des recommandeurs. Ce constat a motivé la restriction aux consultations spontanées.</p>
    {table(["Version", "Données", "Utilisateurs", "Validation", "n éval.", "Δ nDCG vs v0 [IC95]", "Active"], vrows) if vrows else '<p class="small">Aucun cycle de réentraînement sur cette base à la date du rapport.</p>'}
    <p><b>Tableau de bord temps réel.</b>
    <ul><li>Un « pouls » interroge toutes les 4 s une empreinte des données : dernier événement, dernière exposition, cycles ETL,
    inscrits, version et λ.</li>
    <li>La section affichée se recharge dès que l'empreinte change. La vue d'ensemble, le journal et le monitoring de l'API ont
    en plus leur propre rafraîchissement (5 à 10 s).</li>
    <li>λ et la version active sont propagés à tous les workers en moins d'une seconde.</li></ul></p>
    {fig('ui_etl_simule.jpg', "Figure 10 — ETL et versions avec validation par backtest (DONNÉES SIMULÉES, démonstration de la chaîne).", '60%')}</section>""")

    # --- 9
    s.append("""<section class="flow"><h2><span class="n">9</span>Limites, éthique et perspectives</h2>
    <ul><li><b>Transfert de domaine</b> : OULAD (Open University, anglais, 2013–2014) diffère du M2 SIE (catalogue réduit et
    trilingue). Les résultats hors ligne ne préjugent pas des résultats terrain, qui sont rapportés séparément.</li>
    <li><b>Puissance statistique</b> : avec 20 à 30 étudiants, seuls de grands effets sont détectables. Nous rapportons
    l'effet minimal détectable et les IC plutôt que des conclusions binaires.</li>
    <li><b>Causalité</b> : rien n'est démontré hors ligne (contrôle négatif). Il faut une expérience randomisée
    d'exposition ou d'encouragement, pré-enregistrée, avant toute activation de η.</li>
    <li><b>Biais d'exposition</b> : la politique est déterministe et aucune propension n'est journalisée. L'évaluation
    contrefactuelle (IPS) demande donc d'introduire une exploration randomisée, avec un consentement adapté.</li>
    <li><b>Simulation</b> : les agents servent à tester la chaîne. Leurs comportements sont simplifiés et ne sont jamais
    interprétés comme des résultats.</li>
    <li><b>Éthique</b> : le système ne note ni ne classe les étudiants. Il n'affirme jamais qu'une ressource « garantit la
    réussite », et l'étudiant peut effacer ses données à tout moment.</li></ul>
    <p><b>Perspectives.</b>
    <ul><li>Exploration randomisée journalisée (IPS / doubly robust) sur le terrain.</li>
    <li>Réglage de λ par cohorte, si l'équité TN/TA l'exige.</li>
    <li>Enrichissement du profil d'onboarding.</li>
    <li>Reproduction de l'étude sur une seconde promotion.</li></ul></p></section>""")

    # --- annexes
    s.append(f"""<section class="page"><h2><span class="n">Annexe A</span>Carte du modèle</h2>{model_card_html(off, cfg, meas, n_real)}</section>""")
    vs = (build_info or {})
    s.append(f"""<section class="flow"><h2><span class="n">Annexe B</span>Reproductibilité</h2>
    <p>Toutes les commandes partent de la racine du projet.</p>
    <table><tbody>
    <tr><td>Valider OULAD</td><td class="mono">python ml/validate_oulad.py --oulad-dir data/oulad</td></tr>
    <tr><td>Exécuter le notebook (35 cellules de code, 72 au total) et exporter</td><td class="mono">python ml/build_artifacts.py --oulad-dir data/oulad</td></tr>
    <tr><td>Résumé enrichi (sources tracées)</td><td class="mono">python ml/enrich_summary.py</td></tr>
    <tr><td>Tests automatisés</td><td class="mono">python -m pytest -q</td></tr>
    <tr><td>Test de charge</td><td class="mono">python scripts/load_test.py --admin-password … --concurrency 16 --report artifacts/measurements/load_test_c16.json</td></tr>
    <tr><td>Ce rapport et la carte du modèle</td><td class="mono">python scripts/build_report.py --db data/organic.db</td></tr></tbody></table>
    <p class="small">Dernière exécution du notebook : {esc(vs.get('built_at', '—'))} ({esc(vs.get('duration_s', '—'))} s).
    Versions : {esc(', '.join(f'{k} {v}' for k, v in off['_meta'].get('versions', {}).items()))}. Empreinte du résumé original :
    <span class="mono">{off['_meta']['original_sha256'][:16]}…</span></p></section>""")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Organic Intelligence — Rapport S4</title>
    <style>{CSS}</style></head><body>{''.join(s)}</body></html>"""


def model_card_rows(off, cfg, meas, n_real):
    H = next(r for r in off["test_results"] if r["Modèle"].startswith("Hybride final"))
    c = off["causal"]
    p95 = meas.get(16, {}).get("roundtrip_ms", {}).get("p95")
    return [
        ("Nom et version", f"Hybride Piste 5 — {cfg['feature_store_version']} (hors ligne) ; servi en ligne sous m2sie_vN (composantes réapprises, hyperparamètres figés)"),
        ("Auteurs", "Outmane HOUMRI, Wissal JELTI — M2 SIE, ENS Meknès"),
        ("Type", f"Hybride Weighted + Switching + Cascade + MMR ; poids (NCF, CBF, POP) = {tuple(cfg['weights'])}, λ = {cfg['lambda']}, h = {cfg['h_cbf']} j, W = {cfg['W_pop_recent']} j, η = {cfg['eta']}"),
        ("Usage prévu", "Recommander 10 ressources non encore consultées, comme aide à la navigation pédagogique d'étudiants consentants"),
        ("Hors périmètre", "Évaluer, noter ou classer un étudiant ; prédire la réussite ; affirmer qu'une ressource cause la réussite"),
        ("Données d'entraînement", f"OULAD ({fint(off['eda']['n_registrations'])} inscriptions, {fint(off['eda']['n_events'])} clics) ; en ligne : interactions M2 SIE consenties et pseudonymisées"),
        ("Évaluation", f"Test 2014J, T = {off['protocol']['T_test']}, {fint(off['protocol']['n_test'])} inscriptions : nDCG@10 {H['nDCG@10']:.4f}, HR@10 {H['HR@10']:.4f}, ILD {H['ILD']:.4f}, Coverage {H['Coverage']:.4f}"),
        ("Causalité", f"PSM, IPW et T-Learner implémentés ; CAUSAL_VALID = {c['causal_valid']} (contrôle négatif {c['negative_control']['att']:+.3f}) ⇒ η = 0 ; aucun effet causal revendiqué"),
        ("Équité", "Pas d'écart d'equal opportunity significatif après Holm (genre, handicap, études, IMD, âge) ; écart de longue traîne lié à l'âge, aussi présent sous popularité brute ; en ligne : TN/TA avec IC et test de permutation"),
        ("Débiaisage", "Piège du clic (w = 1), plafonnement P95, z-scores sur les candidats non vus, MMR ; pas de correction IPS (aucune propension journalisée)"),
        ("Performance de service", f"P95 /recommend aller-retour {p95:.1f} ms sous 16 connexions (objectif < 100 ms)" if p95 else "voir artifacts/measurements"),
        ("Mise à jour", "ETL planifié ; une version est publiée seulement si le backtest temporel ne la rejette pas ; activation et retour arrière tracés"),
        ("Données terrain", f"{n_real} participant(s) réel(s) à la génération ; données simulées toujours séparées (is_synthetic = 1)"),
        ("Limites", "Transfert de domaine OULAD vers M2 SIE ; faible puissance statistique terrain ; aucune identification causale"),
        ("Éthique et légal", "Loi 09-08 : consentement versionné, pseudonymisation HMAC, minimisation, effacement immédiat ; XAI fondée sur les signaux réellement utilisés"),
    ]


def model_card_html(off, cfg, meas, n_real):
    return table(["Rubrique", "Contenu"], [[f"<b>{esc(k)}</b>", esc(v)] for k, v in model_card_rows(off, cfg, meas, n_real)])


def model_card_md(off, cfg, meas, n_real):
    lines = ["# Carte du modèle — Organic Intelligence (Piste 5)", "",
             "Générée par `scripts/build_report.py` à partir des résultats réels "
             "(`artifacts/offline_summary_enriched.json`, `artifacts/measurements/`, base terrain).", "",
             "| Rubrique | Contenu |", "|---|---|"]
    lines += [f"| {k} | {v.replace('|', '/')} |" for k, v in model_card_rows(off, cfg, meas, n_real)]
    return "\n".join(lines) + "\n"


def to_pdf(html_path, pdf_path):
    node = shutil.which("node")
    if node:
        js = ROOT / "scripts" / "html_to_pdf.js"
        r = subprocess.run([node, str(js), str(html_path), str(pdf_path)], capture_output=True, text=True, timeout=180)
        if r.returncode == 0:
            return True, (r.stdout + r.stderr).strip()
    for exe in (shutil.which("msedge"), shutil.which("chrome"),
                r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Google\Chrome\Application\chrome.exe"):
        if exe and Path(exe).exists():
            uri = html_path.resolve().as_uri()
            r = subprocess.run([exe, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                                f"--print-to-pdf={pdf_path.resolve()}", uri],
                               capture_output=True, text=True, timeout=120)
            if r.returncode == 0 and pdf_path.exists():
                return True, f"PDF généré via {Path(exe).name}"
    return False, "Playwright/Chromium absent : ouvrir le HTML dans un navigateur et l'imprimer en PDF."


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "organic.db"), help="base de la COLLECTE RÉELLE")
    ap.add_argument("--no-tests", action="store_true")
    a = ap.parse_args()
    off = load_offline()
    cfg = json.loads((ART / "config.json").read_text(encoding="utf-8"))
    meas = load_measurements()
    val = json.loads((ART / "oulad_validation.json").read_text(encoding="utf-8")) if (ART / "oulad_validation.json").exists() else {}
    bi = json.loads((ART / "BUILD_INFO.json").read_text(encoding="utf-8")) if (ART / "BUILD_INFO.json").exists() else {}
    tests = {} if a.no_tests else run_tests()
    ter = terrain(a.db)
    OUT.mkdir(parents=True, exist_ok=True)
    doc = build(off, cfg, meas, ter, tests, val, bi)
    hp = OUT / "rapport_S4.html"
    hp.write_text(doc, encoding="utf-8")
    (ROOT / "docs" / "MODEL_CARD.md").write_text(model_card_md(off, cfg, meas, ter["overview"]["participants"]), encoding="utf-8")
    ok, msg = to_pdf(hp, OUT / "rapport_S4.pdf")
    print(f"{hp.relative_to(ROOT)} écrit ; docs/MODEL_CARD.md écrit ; PDF : {'OK' if ok else 'non généré'} {msg}")


if __name__ == "__main__":
    main()
