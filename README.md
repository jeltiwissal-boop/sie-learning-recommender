# ORGANIC INTELLIGENCE
### Plateforme de recommandation éducative — M2 SIE, ENS Meknès

Déploiement S3/S4 du Mini-projet Piste 5 (Recommandation causale & impact pédagogique réel),
Master 2 SIE, ENS Meknès. Binôme : Outmane HOUMRI & Wissal JELTI.

La plateforme sert **le modèle du notebook** `Mini_Projet_Recommendation_Final.ipynb`, sans substitution :
hybride *Weighted* (w_NCF = 0, w_CBF = 0,25, w_POP = 0,75 sur z-scores) + *Switching* cold-start + *Cascade* top-100 +
re-classement **MMR λ = 0,7**, popularité récente W = 7 jours, profil TF-IDF à demi-vie h = 14 jours, correction du
**piège du clic**, composante causale **η = 0** (désactivée après l'échec du contrôle négatif).

| Exigence | Réalisation | Vérification |
|---|---|---|
| **S3.1** API REST FastAPI < 100 ms | `/recommend/{user_id}`, `/feedback`, `/admin/metrics`, `/health`, `/resources`, gestion des utilisateurs, exclusion des ressources vues, explications, cache Top-K, latence moyenne / P95 | `tests/test_latency.py`, `scripts/load_test.py` (mesures § 8) |
| **S3.2** Feature store & modèle | module `recommender.py` exporté par le notebook, servi **à l'identique** ; feature store M2 SIE versionné ; profils, features items, interactions récentes | `tests/test_model.py` (identité octet à octet, MMR de référence) |
| **S3.3** Frontend LMS & feedbacks | landing, consentement, inscription, questionnaire, recommandations expliquées (XAI), notes 1–5, utile / pas utile, temps de consultation, progression, historique, droits | parcours Playwright complet (§ 8) |
| **S3.4** Logs, monitoring & ETL | journaux JSON horodatés, traçabilité de chaque liste (version, λ, rang, score, latence), entrepôt analytique, ETL planifié, versions & rollback, dérive PSI/KS | `tests/test_etl_admin.py` |
| **S3.5** Collecte terrain TN/TA | cohortes, consentement éclairé bloquant (Loi 09-08), pseudonymisation HMAC, export, effacement en cascade, A/B test déclaré | `tests/test_privacy.py` |

---

## 1. Démarrage rapide (local, sans Docker)

Prérequis : Python ≥ 3.11.

```bash
cd organic-intelligence
```

```bash
python -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r requirements.txt
```

```bash
cp .env.example .env
```

Renseignez dans `.env` au minimum `SECRET_KEY`, `RECSYS_HMAC_SALT` et `ADMIN_PASSWORD` (générer une valeur :
`python -c "import secrets; print(secrets.token_hex(32))"`). Sans valeur, l'application en génère pour le développement
local dans `data/.secret_key`, `data/.hmac_salt` et `data/.admin_password` et l'indique au démarrage.

```bash
cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

Ouvrir **http://localhost:8000** :

| URL | Contenu |
|---|---|
| `/` | page d'accueil de **Learnify** : deux accès distincts, « Espace étudiant » et « Espace administrateur » |
| `/etudiant` | **espace étudiant** (page, code et session propres) : connexion `#/login`, inscription `#/join` (consentement Loi 09-08 → compte → préférences), puis Accueil · Mes recommandations · Catalogue · Mon historique · Mes données |
| `/administration` | **espace administrateur** (page, code et session propres) : connexion par mot de passe `ADMIN_PASSWORD`, session serveur révocable de 2 h limitée à l'onglet ; Vue d'ensemble · Ressources · Étudiants · Recommandations · Données et confidentialité |

Les deux espaces sont **indépendants** : chacun charge uniquement son propre code (`js/etudiant.js` ou
`js/administration.js`), garde sa session dans son propre emplacement du navigateur (`learnify.etudiant`,
`learnify.admin`) et reçoit des jetons signés avec **sa propre clé** (dérivée de `SECRET_KEY`) : un jeton étudiant
n'est jamais reconnu par l'API d'administration, et inversement (403). La déconnexion d'un espace ramène à sa propre
page de connexion et ne touche pas l'autre. Les anciens liens `/#/login`, `/#/join`, `/#/app/…`, `/#/admin/…`
sont redirigés vers l'espace correspondant.
| `/docs` | documentation OpenAPI interactive |

Le frontend est servi par FastAPI (modules ES natifs, aucune étape de build).

## 2. Docker

```bash
cp .env.example .env
```

```bash
docker compose up --build -d
```

L'image (`Dockerfile`) exécute uvicorn avec `WEB_CONCURRENCY` workers sous un utilisateur non-root, avec un
*healthcheck* sur `/health`. Les volumes `organic-data`, `organic-logs` et `organic-models` persistent la base SQLite,
les journaux et les versions du modèle. Derrière un proxy d'entreprise qui ré-signe le TLS :

```bash
docker build --secret id=pipca,src=/chemin/vers/ca.crt -t organic-intelligence .
```

## 3. Tests automatisés

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest -q tests
```

47 tests automatisés, base temporaire isolée, secrets de test :

- `test_api.py` : contrat de l'API, exclusion des ressources consultées ou jugées « pas utile », cache et invalidation, validation des feedbacks, quiz, mode OULAD explicite (503 si artefacts absents : jamais de moteur de substitution) ;
- `test_privacy.py` : consentement obligatoire et versionné, aucun identifiant (sans accord de l'étudiant) ni mot de passe en clair en base, export, effacement en cascade (journal d'effacement sans pseudonyme), protection des routes admin ;
- `test_model.py` : `backend/app/model/recommender.py` identique au `RECOMMENDER_SRC` du notebook ; `LiveRecommender` ne redéfinit aucune formule (`_rank_candidates`, `_z`, `_onboarding_vec`, `_ncf`) ; MMR vérifié contre une ré-implémentation indépendante ; hyperparamètres du notebook ; λ ↓ ⇒ ILD ↑ ;
- `test_latency.py` : P95 de `/recommend` < 100 ms, avec et sans cache ;
- `test_etl_admin.py` : séparation réel / simulé, appels admin non journalisés comme expositions, ETL, versions et rollback, validation temporelle avant promotion, pouls temps réel, inférence A/B et équité, survie d'une version du modèle à la perte du disque (Render) ;
- `test_admin_manage.py` : gestion du catalogue (ajout, modification, suppression, popularité réalignée) et sécurité de l'administration : chacune des routes `/admin/*` en accès direct (sans jeton 401, jeton faux 401, jeton étudiant 403), jeton signé sans session refusé, déconnexion = révocation, expiration ;
- `test_spaces.py` : séparation des deux espaces : URL et pages distinctes, aucun code d'un espace chargé par l'autre, emplacements de session séparés, clés de signature distinctes (jeton forgé ou d'ancien format refusé), jetons croisés refusés, déconnexion indépendante.

## 4. Architecture

```
organic-intelligence/
├── backend/app/
│   ├── main.py            FastAPI : middleware de latence, routes, fichiers statiques
│   ├── config.py          configuration (.env), secrets, chemins
│   ├── db.py              SQLite WAL : OLTP + entrepôt analytique
│   ├── security.py        pseudonymisation HMAC-SHA256, PBKDF2, jetons signés, bras A/B
│   ├── model/recommender.py   moteur exporté par le notebook (verbatim)
│   ├── feature_store.py   features items (TF-IDF), instantanés versionnés, état utilisateur
│   ├── engine.py          LiveRecommender + RecService (cache Top-K, explications, journalisation)
│   ├── etl.py             extraction → transformation → chargement → réentraînement → service
│   ├── analytics.py       métriques en ligne, A/B, équité, impact, dérive, simulation MMR
│   ├── monitoring.py      journaux JSON + tampon de latences
│   ├── simulate.py        agents synthétiques (option §3.2), toujours is_synthetic = 1
│   └── routers/           core (API publique), student (espace étudiant, droits), admin (espace administrateur)
├── frontend/              SPA : accueil, espace étudiant, espace administrateur (sans étape de build)
├── artifacts/             config.json, offline_summary.json, loi_09_08_cadrage.json (+ artefacts OULAD)
├── data/                  catalog_m2sie.json, oulad/ (CSV OULAD), organic.db (créée au démarrage)
├── ml/                    notebook, validate_oulad.py, build_artifacts.py
├── scripts/load_test.py   test de charge HTTP
└── tests/                 pytest
```

### Deux moteurs, une seule mécanique

1. **Moteur terrain (M2 SIE)** — `LiveRecommender` hérite de `HybridRecommender` (le module du notebook) et ne fait
   que brancher le feature store M2 SIE (49 ressources publiques réelles, documents TF-IDF
   `type_* wk_* theme_* lang_*`) à la place des matrices OULAD. Formules et hyperparamètres validés sont inchangés.
   Le NCF a un poids nul (comme dans le notebook) ; le profil d'onboarding est le vecteur `_onboarding_vec` du notebook
   enrichi des préférences déclarées.
2. **Moteur OULAD (rejeu)** — quand les artefacts exportés par le notebook sont présents, `HybridRecommender` est chargé
   tel quel : `GET /recommend/oulad-{reg}` (admin) rejoue le système exact évalué hors ligne.

### Continuité entraînement → inférence

Les hyperparamètres (poids, λ, h, W, n_cand, η, σ_c) sont **figés** par la validation hors ligne. L'ETL réapprend
périodiquement, sur les interactions consenties, les composantes apprises du moteur : popularité par cours,
popularité récente W = 7 j, seuils P75 / P95 du piège du clic. Chaque cycle publie une version `m2sie_vN`
(instantané JSON + ligne `model_versions` avec la dérive mesurée), activable et réversible depuis l'espace administrateur (page Recommandations).

## 5. Données OULAD et régénération des artefacts du notebook

Placer les 7 CSV OULAD dans `data/oulad/` (`courses`, `assessments`, `vle`, `studentInfo`, `studentRegistration`,
`studentAssessment`, `studentVle`), puis :

```bash
pip install -r requirements-ml.txt
```

```bash
python ml/validate_oulad.py --oulad-dir data/oulad
```

Contrôles : présence et schéma des 7 tables, volumétrie, clés primaires, intégrité référentielle de toutes les
relations (y compris `studentVle` → `vle` et → inscription, lu par blocs de 2 M lignes), domaines de valeurs.
Rapport : `artifacts/oulad_validation.json`. Note : `OULAD.names` annonce 32 953 inscriptions ; les CSV publiés et les
sorties du notebook en comptent **32 593** (chiffres inversés dans la description) ; c'est la valeur contrôlée.

```bash
python ml/build_artifacts.py --oulad-dir data/oulad
```

Exécute **toutes les cellules du notebook, sans modification**, dans `ml/_run/` (assertions du notebook incluses :
parité module / notebook à 100 %, latence), puis installe dans `artifacts/` les fichiers exportés (`items.csv`,
`registrations.csv`, `item_tfidf.npy`, `ncf_params.npz`, `pop_*.npy`, `implicit_weights.npz`, `last_day.npz`,
`causal_estimates.csv`, `offline_summary.json`, …). Les versions reconstruites précédentes sont sauvegardées dans
`artifacts/_reconstructed/`. Compter 10 à 30 min et ~6 Go de RAM.

**Exécution réalisée pour cette livraison** : OULAD complet téléchargé depuis l'UCI Machine Learning Repository (le site
de l'Open University redirige vers un hôte non joignable depuis l'environnement de build), SHA-256 dans
`data/oulad/SHA256SUMS`, provenance dans `data/oulad/PROVENANCE.txt`. Validation : 39 contrôles, 0 erreur, 1
avertissement documenté. Pipeline : 35 / 35 cellules de code (72 au total), assertions du notebook réussies, 279 s. Les résultats de test
du notebook sont reproduits à l'identique (nDCG@10 0,3490 · HR@10 0,9773 · ILD 0,8565 · Coverage 0,2623).

### Résumé enrichi (`ml/enrich_summary.py`, lancé automatiquement à la fin de `build_artifacts.py`)

`artifacts/offline_summary.json` est le fichier **écrit par le notebook ; il n'est jamais modifié**. Le dashboard a besoin
de résultats que le notebook calcule sans les exporter (tests appariés, ablation, critères causaux, équité, exposition,
piège du clic, dérive de concept…) : `enrich_summary.py` les lit dans les variables de l'exécution réelle
(`ml/_run/namespace.pkl`) ou, pour les valeurs seulement imprimées, dans sa sortie (`ml/_run/execution.log`), et écrit
une **version séparée** `artifacts/offline_summary_enriched.json` contenant :

- `_meta` : empreinte SHA-256 du résumé original, versions des bibliothèques, date ;
- `_sources` : pour chaque section, la variable du notebook et le calcul appliqué (renommage, sélection, arrondi) ;
- `unavailable` : indicateurs que le notebook ne produit pas — signalés « indisponibles » dans l'API et le rapport, jamais estimés.

La plateforme charge la version enrichie si elle existe, sinon l'original (`backend/app/config.py`, `OFFLINE_FILE`).

## 6. Séparation des données (exigence de non-fabrication)

| Source | Marquage | Où elle apparaît |
|---|---|---|
| **Benchmark public OULAD** | hors base, `artifacts/` | API `/admin/offline` et `/model/card`, rejeu `oulad-*` |
| **Terrain authentique TN/TA** | `is_synthetic = 0` | vue « Réel · TN/TA » (par défaut) |
| **Agents simulés** (démonstration, tests de charge) | `is_synthetic = 1`, pseudonymes `sim_*` | vue « Simulé · agents » uniquement, bandeau d'avertissement, purgeables |

- Aucun chiffre terrain n'est pré-rempli : sans inscription, tous les compteurs réels valent 0.
- L'ETL planifié s'entraîne sur le réel seul (`ETL_INCLUDE_SYNTHETIC=false`) ; l'inclusion du simulé est une action
  manuelle explicite, tracée dans la version (`trained_on`).
- Les appels administrateur (inspection, tests de charge) ne créent **jamais** d'exposition.
- Avant la collecte terrain : purger le simulé (espace administrateur → Recommandations → « Supprimer les données simulées »).

## 7. Cadre éthique — Loi marocaine 09-08

- **Consentement éclairé bloquant** : finalité, données collectées et exclues, durée de conservation, droits, existence de l'A/B test, autorité de contrôle (CNDP). Version de politique enregistrée ; refus = aucune donnée.
- **Pseudonymisation** : `stu_` + HMAC-SHA256(identifiant, sel secret), fonction du notebook. L'identifiant saisi n'est stocké en clair (`users.display_name`) que si l'étudiant accepte, par un accord distinct de la notice 2.0, qu'il soit visible par l'administrateur (ni e-mail ni numéro CNE/Apogée, retrait possible à tout moment) ; les comptes 1.0 le confirment (contrôle HMAC) ou gardent leur pseudonyme ; mot de passe PBKDF2-SHA256 (120 000 itérations). Alias végétal affiché.
- **Minimisation** : ni nom, ni e-mail, ni données sensibles ; seules les interactions avec les ressources.
- **Droits** : export JSON (accès), effacement de l'historique, suppression du compte en cascade (événements, expositions, requêtes, entrepôt) ; le journal d'effacement ne garde que la date, la portée et le nombre de lignes.
- **XAI honnête** : l'étudiant voit les signaux réellement pesés dans son score ; les estimations causales sont présentées comme « association observée, non validée », jamais comme une promesse.

## 8. Résultats de validation (mesurés)

| Mesure | Résultat |
|---|---|
| Tests automatisés | **30 / 30** réussis |
| `/recommend` en processus (300 requêtes, 20 étudiants) | moyenne 2,4 ms · **P95 3,6 ms** · sans cache P95 3,8 ms |
| HTTP, uvicorn 4 workers, 16 connexions, 3 000 req. | 1 340 req/s · **P95 20,7 ms** · 0 erreur |
| HTTP, uvicorn 4 workers, 32 connexions | **P95 41,3 ms** |
| HTTP, conteneur Docker, 16 connexions, 30 % sans cache | 876 req/s · **P95 33,4 ms** · sans cache P95 39,3 ms · 0 erreur |
| Référence notebook (en processus, OULAD) | P95 2,64 ms avec historique, 3,95 ms cold-start |
| Parcours navigateur (Playwright) | consentement → inscription → onboarding → recommandations → note / utile → progression / historique / catalogue / données → espace administrateur (réel puis simulé) → λ MMR → ETL → test de charge : **0 erreur JavaScript, 0 réponse 5xx** (validation de l'ancienne interface ; l'interface actuelle est vérifiée par `scripts/deploy_check.js`) |

Avec **un seul** worker, la latence croît linéairement avec la concurrence (≈ 1,8 ms de calcul par requête, sérialisé par
le GIL) : P95 2 ms à 1 connexion, 25 ms à 8, ~100 ms à 16. Déployer avec `WEB_CONCURRENCY` ≈ nombre de cœurs.

Test de charge sur votre déploiement :

```bash
python scripts/load_test.py --base http://localhost:8000 --admin-password "$ADMIN_PASSWORD" --requests 2000 --concurrency 16
```

## 9. Interface (nom affiché : Learnify)

L'interface a été simplifiée pour un usage universitaire : la palette d'origine du projet (vert forêt, ivoire, sauge, cuivre) et son logo, une police, une navigation latérale courte,
aucun graphique ni indicateur technique côté étudiant. Le moteur, les données et les résultats ne changent pas.

**Espace étudiant** — Accueil (3 premières recommandations), Mes recommandations (les 10, chacune avec une raison courte),
Catalogue (par thème, filtre par type), Mon historique (une ligne par ressource consultée), Mes données (préférences,
consentement, export, effacement de l'historique, suppression du compte). La raison affichée découle des contributions
réellement calculées par le moteur pour chaque ressource : « Populaire dans ton cours » (popularité récente dominante),
« En lien avec tes centres d'intérêt » / « Proche de ce que tu consultes » (similarité de contenu dominante, sans ou avec
historique), « Pour varier tes lectures » (choix de diversification MMR) ; la phrase complète du moteur est dans la fiche.

**Espace administrateur** — Vue d'ensemble (4 repères, état de la plateforme) · Ressources (consulter, ajouter, modifier,
supprimer ; le catalogue modifié est conservé dans la base, donc répliqué avec elle, et le moteur est reconstruit
aussitôt ; les popularités existantes sont réalignées par identifiant, une ressource ajoutée part sans popularité) ·
Étudiants (identifiant choisi si l'étudiant l'a accepté, alias, pseudonyme, cohorte, consentement, activité ; jamais de mot de passe) · Recommandations (état
du moteur, dernières listes servies, mise à jour et choix de la version, données de démonstration) · Données et
confidentialité (versions de consentement acceptées, registre des effacements sans pseudonyme). Bascule **Réel / Simulé**
partout où des données d'usage sont affichées.

Les métriques scientifiques détaillées (performance, A/B, équité, causalité, dérive, MMR) ne sont plus affichées dans
l'interface : elles restent dans le notebook, le rapport et l'API (`/admin/metrics`, `/admin/performance`,
`/admin/abtest`, `/admin/impact`, `/admin/drift`, `/admin/mmr`, `/model/card`).

Les métriques en ligne utilisent comme vérité les consultations postérieures à l'exposition (7 jours ; pertinence
graduée : 1 ouverture, 2 terminée / utile / quiz, 3 note ≥ 4). Avec 20 à 30 participants, seules des différences de
grande taille sont détectables : l'interface le rappelle.

## 10. Rigueur scientifique : ce qui est affirmé, et ce qui ne l'est pas

- **Causalité — conformité Piste 5 NON revendiquée.** Investigation détaillée : `docs/CAUSAL_INVESTIGATION.md`.
  Le notebook implémente bien la chaîne causale (§8) : population 2013B/2013J/2014B encore inscrite à J90 (17 029),
  traitement = consultation du type k entre J60 et J90, 22 covariables pré-traitement, PSM 1:1 intra-cours (caliper 0,2σ),
  IPW Hájek, IC bootstrap, E-values, robustesse J60, **contrôle négatif** (homepage), T-Learner avec test d'hétérogénéité,
  terme c(u,i) injecté dans la cascade (s = pertinence + η·c/σ_c) et η réglé sur validation. La règle de validité à 4
  critères est **fixée avant de voir les résultats** ; aucun type ne la satisfait (équilibre SMD < 0,10 atteint pour `url`
  seulement ; contrôle négatif +0,335 [0,323 ; 0,346] significatif ⇒ confondant latent). `CAUSAL_VALID = False ⇒ η = 0` :
  c'est une **décision méthodologique du notebook**, pas une implémentation manquante. η = 0,5 n'existe qu'en ablation
  exploratoire (Δ nDCG +0,0006, IC incluant 0). La plateforme sert η = 0 et présente les ATT comme associations.
- **σ_c = 0,1709 vs 0,1699** — écart de version de bibliothèques (sklearn 1.8 → 1.10, numpy 2.4 → 2.5) sur les
  prédictions du T-Learner (HistGradientBoosting) qui produisent c(u,i). Les ATT, SMD, IPW et le contrôle négatif sont
  identiques à 3 décimales ; avec η = 0, σ_c n'intervient pas dans le score servi et **tous les résultats du modèle final
  sont reproduits exactement** ; seule la variante exploratoire bouge (≤ 0,002 nDCG en validation).
- **Débiaisage** — effectivement servi : correction du piège du clic (poids plafonnés au P95, poids minimal pour les
  profils « gros cliqueurs à faible score »), standardisation par z-score sur les seuls candidats non vus, diversification
  MMR contre la bulle de filtres et la sur-exposition de la popularité. Exposition par type, thème et langue suivie en ligne.
- **NCF** — évalué hors ligne, poids nul retenu par la validation ; non servi.
- **Transfert de domaine** — OULAD (anglais, Open University) ≠ M2 SIE : les chiffres hors ligne ne préjugent pas des
  résultats terrain, qui sont mesurés séparément.

## 10 bis. Finalisation S4

| Livrable | Où | Ce qui est fait |
|---|---|---|
| **S4.1** Dashboard admin temps réel | Espace administrateur → Vue d'ensemble, `GET /admin/pulse` | « Pouls » toutes les 5 s (empreinte : dernier événement, exposition, ETL, inscrits, version, λ) ; la vue d'ensemble se recharge dès qu'une donnée change. Les tableaux détaillés restent accessibles par l'API. |
| **S4.2** A/B test + équité | sections A/B et TN vs TA | Welch + **Holm** sur les 4 métriques, **IC bootstrap** de B − A, **effet minimal détectable**, effet de B **par cohorte** TN / TA ; équité TN − TA par étudiant avec IC bootstrap et **test de permutation**. A/B plutôt que bandit : justification affichée (puissance, estimation non biaisée). |
| **S4.3** Ré-entraînement sur données terrain | `backend/app/validation.py`, section ETL | Chaque cycle ETL réapprend popularités et seuils du piège du clic, puis **backtest temporel** (coupure J − 3, vérité = consultations **spontanées** du catalogue, pour éviter le biais d'exposition) contre la version active et v0 ; la version **rejetée** si l'IC95 de Δ nDCG@10 est entièrement négatif (enregistrée, non activée) ; « promue sans validation » si < 5 étudiants évaluables. |
| **S4.4** Rapport 10–15 p. et carte du modèle | `docs/rapport/rapport_S4.pdf`, `docs/MODEL_CARD.md` | Générés par `python scripts/build_report.py --db data/organic.db` à partir des résultats réels (résumé enrichi, mesures de charge, base terrain réelle, pytest). Sans participation réelle, la section terrain l'indique et ne rapporte aucun chiffre. |

**Avant la collecte réelle**, partir d'une base vide (supprimer `data/organic.db*` créé par vos essais locaux) : toute
inscription non simulée de la base est comptée comme participation terrain dans le tableau de bord et le rapport.
Après la collecte, relancer `python scripts/build_report.py --db data/organic.db` pour remplir les sections 7 et 8.

Mesures de charge enregistrées (`artifacts/measurements/`, 4 workers, 3 000 requêtes) : P95 aller-retour 2,9 ms
(1 connexion), 23,1 ms (16), 48,4 ms (32) ; 0 erreur.

## 11. Déploiement public

Aucun identifiant de service externe n'est fourni ni inventé. Le projet est prêt pour tout hébergeur de conteneurs.
Dans chaque cas, définir `SECRET_KEY`, `RECSYS_HMAC_SALT` et `ADMIN_PASSWORD` comme secrets de l'hébergeur et monter
un disque persistant sur `/app/data` (et `/app/artifacts/live`).

**Render (Blueprint fourni)** — `render.yaml` + `Dockerfile.render` + `deploy/render/start.sh`.
Render → *New → Blueprint* → choisir le dépôt. `SECRET_KEY` et `RECSYS_HMAC_SALT` sont générés par Render (puis stables),
`ADMIN_PASSWORD` est demandé à la création. Un seul worker (`WEB_CONCURRENCY=1`), port lu dans `PORT`, health check `/health`.

*Persistance.* Le disque d'un service Render gratuit est **éphémère** (effacé à chaque redéploiement ou redémarrage,
y compris après la mise en veille). Pour une vraie collecte TN/TA, la base SQLite est répliquée en continu par
[Litestream](https://litestream.io) (binaire v0.3.13, somme SHA-256 vérifiée au build) vers un stockage objet
compatible S3 (Cloudflare R2, AWS S3, Backblaze B2) et restaurée au démarrage : renseigner `LITESTREAM_BUCKET`,
`LITESTREAM_ENDPOINT`, `LITESTREAM_ACCESS_KEY_ID`, `LITESTREAM_SECRET_ACCESS_KEY` dans Render. Sans ces variables,
le service démarre quand même et affiche un avertissement explicite dans ses journaux. Les versions du modèle
produites par l'ETL sont aussi copiées dans la base (`model_versions.snapshot_json`) et survivent donc à la
restauration. Alternative payante : plan Starter + *Disk* monté sur `/app/data` (variables LITESTREAM_* inutiles).

### Sauvegardes de la base (espace administrateur)

Section « Gestion des sauvegardes de la base de données » de la page *Données et confidentialité*
(`/administration#/privacy`), réservée à l'administrateur connecté. Elle **complète** Litestream / Backblaze B2 sans
rien en modifier : la réplication continue et la restauration automatique au démarrage restent celles de
`deploy/render/start.sh`.

- **Télécharger une sauvegarde** : copie cohérente de la base en service par l'API de sauvegarde de SQLite, depuis
  une connexion en lecture seule (aucune interruption, aucun checkpoint qui gênerait Litestream), contrôlée par
  `PRAGMA integrity_check`, téléchargée sous le nom `learnify_backup_AAAA-MM-JJ_HH-MM-SS.db` (heure UTC). Le fichier
  temporaire est supprimé après l'envoi. Il contient les comptes pseudonymisés et les empreintes PBKDF2 des mots de
  passe (jamais les mots de passe) : à conserver chiffré, à ne pas partager.
- **Vérifier Backblaze B2** : interroge réellement le réplica (`litestream generations`) et affiche la date de la
  dernière sauvegarde connue. Uniquement sur demande (les opérations de liste B2 sont plafonnées sur le plan gratuit).
- **Récupérer depuis Backblaze B2** (après confirmation) : `litestream restore -o` vers un fichier **séparé**
  (éventuellement à une date donnée), vérifié, puis téléchargeable une seule fois. **La base en service n'est jamais
  écrasée** : remplacer la base active exigerait d'arrêter Litestream, processus parent de l'application.

**Remettre une sauvegarde en production** (opération hors ligne, avec redémarrage du service, testée en local) :

1. Télécharger d'abord une sauvegarde de la base active (sécurité).
2. Sur un ordinateur avec [Litestream v0.3.13](https://github.com/benbjohnson/litestream/releases/tag/v0.3.13),
   copier le fichier choisi en `organic.db`, définir dans le terminal les mêmes variables `LITESTREAM_*` que sur
   Render, plus `RESTORE_DB=<chemin>/organic.db` et un **nouveau** chemin `LITESTREAM_PATH=organic-restore-AAAAMMJJ`,
   puis lancer `litestream replicate -config deploy/render/litestream-restore.yml` ; l'arrêter (Ctrl+C) après
   environ 15 secondes.
3. Render → Environment : ajouter `LITESTREAM_PATH=organic-restore-AAAAMMJJ` → *Save and deploy*. Au démarrage,
   `start.sh` restaure ce chemin, puis Litestream continue d'y répliquer.
4. Retour arrière : supprimer `LITESTREAM_PATH` (retour à `organic.db`, jamais modifié) → *Save and deploy*.
   Les écritures faites entre-temps restent dans le nouveau chemin.

*Latence (émulation locale, à re-mesurer sur Render).* Image `Dockerfile.render` bridée par quota CPU Docker,
`artifacts/measurements/render_emulation_*.json` : 0,1 vCPU (Free) → P95 96,7 ms à 1 connexion mais 300,9 ms à
4 connexions simultanées (échec de la cible < 100 ms) ; 0,5 vCPU (Starter) → P95 38,9 ms à 1 connexion, 78,2 ms à 4,
227,5 ms à 16. Démarrage à froid : ~41 s à 0,1 vCPU.

*Vérification d'un déploiement* (navigateur réel, compte de test supprimé à la fin, aucune simulation lancée) :

```bash
BASE=https://<service>.onrender.com ADMIN_PASSWORD='<mot de passe>' node scripts/deploy_check.js
```

**Railway** — New Project → Deploy from GitHub ; Railway détecte le `Dockerfile` ; Variables : les trois secrets ;
Volume monté sur `/app/data`.

**Fly.io**

```bash
fly launch --no-deploy
```

```bash
fly volumes create organic_data --size 1
```

```bash
fly secrets set SECRET_KEY=... RECSYS_HMAC_SALT=... ADMIN_PASSWORD=...
```

Dans `fly.toml`, ajouter `[mounts] source = "organic_data"` et `destination = "/app/data"`, puis :

```bash
fly deploy
```

**VPS (Docker Compose)** — copier le projet, renseigner `.env`, `docker compose up -d --build`, puis placer un reverse
proxy HTTPS (Caddy : `organic.example.org { reverse_proxy localhost:8000 }`).

SQLite convient à l'échelle visée (20–30 étudiants, quelques milliers d'événements) ; une seule instance doit écrire
dans le volume (ne pas mettre à l'échelle horizontalement sans migrer vers PostgreSQL).

## 12. Référence de l'API

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | état, version servie, λ, P95 courant |
| GET | `/resources` · `/resources/{id}` | catalogue (filtres `theme`, `type`, `lang`, `q`) |
| GET | `/recommend/{user_id}?k=10&lam=` | Top-K expliqué (étudiant : soi-même ; admin : tous, non journalisé) |
| POST | `/feedback` | `open`, `close` (+ `dwell_sec`), `rate` (1–5), `useful`, `not_useful`, `complete` |
| GET | `/model/card` | carte du modèle |
| GET | `/policy` | politique de consentement |
| POST | `/auth/register` · `/auth/login` · `/auth/admin` | authentification |
| GET/PUT | `/me` · `/me/onboarding` | profil, questionnaire initial |
| POST | `/quiz/{id}/submit` | mini-quiz noté |
| GET | `/me/history` · `/me/progress` · `/me/export` | historique, progression, droit d'accès |
| POST/DELETE | `/me/reset-history` · `/me` | effacement |
| GET | `/admin/metrics` · `overview` · `performance` · `impact` · `abtest` · `api` · `logs` · `etl` · `drift` · `offline` · `mmr?lam=` | Pilotage et métriques (`?source=real|synthetic`) |
| GET | `/admin/students?source=` · `/admin/privacy` | Comptes (identifiant seulement avec l'accord de l'étudiant, jamais de mot de passe) · consentements et registre des effacements |
| GET · POST · PUT · DELETE | `/admin/resources` · `/admin/resources/{id}` | Gestion du catalogue (le moteur est reconstruit à chaque modification) |
| POST | `/admin/mmr/apply` · `/admin/etl/run` · `/admin/model/activate` · `/admin/simulate` | pilotage |
| GET | `/admin/backup/status` · `/admin/backup/replica?refresh=` | État de la base active et de Litestream · vérification réelle du réplica B2 |
| POST | `/admin/backup/download` · `/admin/backup/b2/restore` · `/admin/backup/b2/download/{jeton}` | Sauvegarde téléchargeable · récupération B2 vers un fichier séparé (confirmation requise) |
| DELETE | `/admin/simulate` | purge du simulé |

Toutes les routes existent aussi sous le préfixe `/api`. Chaque réponse porte l'en-tête `X-Response-Time-ms`.
