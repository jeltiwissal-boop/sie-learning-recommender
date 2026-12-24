# Carte du modèle — Organic Intelligence (Piste 5)

Générée par `scripts/build_report.py` à partir des résultats réels (`artifacts/offline_summary_enriched.json`, `artifacts/measurements/`, base terrain).

| Rubrique | Contenu |
|---|---|
| Nom et version | Hybride Piste 5 — oulad_t150_v1 (hors ligne) ; servi en ligne sous m2sie_vN (composantes réapprises, hyperparamètres figés) |
| Auteurs | Outmane HOUMRI, Wissal JELTI — M2 SIE, ENS Meknès |
| Type | Hybride Weighted + Switching + Cascade + MMR ; poids (NCF, CBF, POP) = (0.0, 0.25, 0.75), λ = 0.7, h = 14 j, W = 7 j, η = 0.0 |
| Usage prévu | Recommander 10 ressources non encore consultées, comme aide à la navigation pédagogique d'étudiants consentants |
| Hors périmètre | Évaluer, noter ou classer un étudiant ; prédire la réussite ; affirmer qu'une ressource cause la réussite |
| Données d'entraînement | OULAD (32 593 inscriptions, 10 655 280 clics) ; en ligne : interactions M2 SIE consenties et pseudonymisées |
| Évaluation | Test 2014J, T = 150, 1 500 inscriptions : nDCG@10 0.3490, HR@10 0.9773, ILD 0.8565, Coverage 0.2623 |
| Causalité | PSM, IPW et T-Learner implémentés ; CAUSAL_VALID = False (contrôle négatif +0.335) ⇒ η = 0 ; aucun effet causal revendiqué |
| Équité | Pas d'écart d'equal opportunity significatif après Holm (genre, handicap, études, IMD, âge) ; écart de longue traîne lié à l'âge, aussi présent sous popularité brute ; en ligne : TN/TA avec IC et test de permutation |
| Débiaisage | Piège du clic (w = 1), plafonnement P95, z-scores sur les candidats non vus, MMR ; pas de correction IPS (aucune propension journalisée) |
| Performance de service | P95 /recommend aller-retour 23.1 ms sous 16 connexions (objectif < 100 ms) |
| Mise à jour | ETL planifié ; une version est publiée seulement si le backtest temporel ne la rejette pas ; activation et retour arrière tracés |
| Données terrain | 0 participant(s) réel(s) à la génération ; données simulées toujours séparées (is_synthetic = 1) |
| Limites | Transfert de domaine OULAD vers M2 SIE ; faible puissance statistique terrain ; aucune identification causale |
| Éthique et légal | Loi 09-08 : consentement versionné, pseudonymisation HMAC, minimisation, effacement immédiat ; XAI fondée sur les signaux réellement utilisés |
