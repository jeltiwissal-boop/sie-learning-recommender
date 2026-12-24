# Investigation : composante causale (Piste 5)

Base : `ml/Mini_Projet_Recommendation_Final.ipynb`, exécuté intégralement sur OULAD complet (UCI, SHA-256 dans
`data/oulad/SHA256SUMS`) avec `ml/build_artifacts.py` ; variables lues dans `ml/_run/namespace.pkl` ; valeurs exportées
dans `artifacts/offline_summary_enriched.json` → `causal` (sources dans `_sources.causal`).

**Conclusion :** la composante causale est implémentée dans le notebook. Elle est désactivée **volontairement**, par une
règle de validité pré-spécifiée qu'aucune estimation ne satisfait. Elle n'est **pas** manquante. On ne peut donc pas affirmer
qu'un effet causal soit établi. **La conformité complète à la Piste 5 n'est pas revendiquée.**

---

## 1. Pourquoi elle est désactivée

Cellule 17 (`psm_analysis`) : une estimation est candidate si les critères (1) à (3) sont vrais. Cellule 19 : elle n'est
retenue que si le critère (4) l'est aussi.

```python
o["valide"] = (o["max|SMD| après"] < 0.1) and (o["% traités appariés"] >= 0.9) \
              and not (o["IC95 final"][0] <= 0 <= o["IC95 final"][1])
psm[k]["valide"] = psm[k]["valide"] and not nc_sig        # contrôle négatif
CAUSAL_VALID = any(psm[k]["valide"] for k in CAUSAL_TYPES)
ETA = ... 0.0 si not CAUSAL_VALID                          # ETA_EXPLO = 0.5 : ablation uniquement
```

Résultats de l'exécution réelle :

| Type k | (1) max\|SMD\| après < 0,10 | (2) ≥ 90 % appariés | (3) ATT [IC95] excluant 0 | (4) placebo non significatif | Décision |
|---|---|---|---|---|---|
| oucontent | 0,144 ✗ | 96,2 % ✓ | +0,260 [0,247 ; 0,272] ✓ | ✗ | rejetée |
| resource | 0,141 ✗ | 98,6 % ✓ | +0,217 [0,204 ; 0,229] ✓ | ✗ | rejetée |
| subpage | 0,214 ✗ | 94,4 % ✓ | +0,248 [0,236 ; 0,260] ✓ | ✗ | rejetée |
| url | 0,070 ✓ | 98,2 % ✓ | +0,144 [0,127 ; 0,161] ✓ | ✗ | rejetée |
| forumng | 0,174 ✗ | 91,7 % ✓ | +0,203 [0,190 ; 0,216] ✓ | ✗ | rejetée |
| quiz | 0,102 ✗ | 99,7 % ✓ | +0,192 [0,177 ; 0,206] ✓ | ✗ | rejetée |
| *homepage (contrôle négatif)* | 0,219 | 78,3 % | **+0,335 [0,323 ; 0,346]** | — | effet significatif |

Il y a deux raisons distinctes :

- **L'équilibre des covariables n'est pas atteint** (critère 1) pour 5 types sur 6, même après appariement.
- **Le contrôle négatif échoue.** Visiter la page d'accueil n'a aucun mécanisme plausible pour améliorer la réussite, et
  produit pourtant le plus grand « effet ». Les 22 covariables pré-J60 ne captent donc pas un confondant (motivation,
  engagement). Les ATT des 6 types sont du même ordre (+0,14 à +0,26) et ont le même biais vraisemblable.

`url` est le seul type qui passe (1) à (3). Il est rejeté par le critère (4).

## 2. Ce que le notebook implémente réellement

| Élément | Implémenté | Où |
|---|---|---|
| Graphe causal X → T → Y, U non observé | oui (figure) | §8 |
| Population et fenêtres sans fuite (covariables ≤ J60, traitement ]60, 90], issue finale) | oui | cellule 16 |
| PSM 1:1 intra-cours, caliper 0,2σ du logit, SMD avant / après | oui | cellule 17 |
| IPW Hájek et IC bootstrap | oui | cellule 17 |
| E-values (point et IC) | oui | cellule 17 |
| Robustesse : covariables arrêtées à J60 | oui (`rob`) | cellule 18 |
| Contrôle négatif homepage | oui (`neg_ctrl`, `nc_sig`) | cellule 19 |
| T-Learner (HistGradientBoosting, GroupKFold par cours), hétérogénéité Q5 − Q1, AUC hors pli | oui (`tlearner`, `het_rows`, `mu_auc_rows`, `cate_ok`) | cellule 20 |
| Terme c(u,i) dans la cascade : s = pertinence + η·c/σ_c | oui (`hybrid_rank`) | cellule 21 |
| Réglage de η sur validation et ablation test de la variante η = 0,5 | oui (`eta_val`, `abl`) | cellules 22 et 26 |
| Garde-fou d'export : refuse η > 0 sans modèles T-Learner exportés | oui (`assert`) | cellule 34 |

**Débiaisage effectivement servi** : correction du piège du clic (347 inscriptions et 15 575 paires ramenées à w = 1 à
T = 150), z-scores calculés sur les seuls candidats non vus, MMR λ = 0,7 contre la sur-exposition de la popularité, audit
d'équité et d'exposition.

**Ce qui n'existe pas dans le notebook** :

- Aucune correction du **biais d'exposition ou de position** (IPS, SNIPS, doubly robust). OULAD ne journalise pas les
  affichages, donc aucune propension d'exposition ne peut être estimée.
- Aucune **identification randomisée**. Toute l'inférence est observationnelle, et le contrôle négatif montre justement
  sa limite ici.

## 3. Le poids nul : intentionnel ou manquant ?

Il est **intentionnel**. Le notebook décide η = 0 parce que `CAUSAL_VALID = False`, et le dit dans sa sortie (« la
composante causale est DÉSACTIVÉE dans le moteur final »). Sa carte du modèle (§14) le confirme : « PSM, IPW Hájek et
T-Learner implémentés, mais désactivés (échec au contrôle négatif homepage = +0,335) ». Même en validation, rien ne
justifie η > 0 :

| η | nDCG@10 val | HR@10 val | ILD val |
|---|---|---|---|
| **0** | **0,3442** | 0,942 | 0,819 |
| 0,10 | 0,3446 | 0,945 | 0,812 |
| 0,25 | 0,3384 | 0,943 | 0,802 |
| 0,50 | 0,3270 | 0,936 | 0,790 |
| 1,00 | 0,3052 | 0,925 | 0,776 |

En ablation test, la variante η = 0,5 donne Δ nDCG@10 = +0,0006, IC [−0,0046 ; +0,0057] : aucun gain démontré. Elle
augmente aussi l'exposition des types dont l'« effet » n'est pas validé.

**Rien n'a été activé.** La plateforme sert η = 0. L'XAI étudiant affiche « association observée, non validée ».

## 4. Piste pour une validation causale sur le terrain (non activée)

Un effet causal **sur la réussite**, du type de celui visé dans le notebook, n'est pas identifiable à partir d'OULAD seul, car le confondant mis en évidence par le contrôle négatif reste non observé. Pour obtenir une estimation défendable, il faudrait introduire une source de variation exogène contrôlée :

1. **Expérience randomisée d'exposition sur le terrain TN/TA, avec consentement Loi 09-08.**
   - **Exploration randomisée journalisée.** Pour chaque liste, une position (par exemple la 10ᵉ) est tirée au hasard
     parmi les candidats non vus, avec une probabilité connue p(i | u) enregistrée dans `exposures`.
     On obtient ainsi un estimateur IPS / doubly robust non biaisé de l'effet d'**exposer** une ressource sur sa
     consultation, sa complétion ou le score au quiz associé.
   - **Encouragement randomisé.** Mise en avant d'un type k selon un tirage par HMAC, sur le même principe que l'affectation A/B.
     L'effet sur le quiz se lit alors comme un ITT (ou CACE si l'hypothèse d'exclusion est plausible).
   - L'**A/B test actuel** (A = popularité récente, B = hybride) mesure déjà un ITT au niveau de la **politique globale**, et non par type de ressource.
2. **Pré-enregistrement** de l'hypothèse, du critère principal, du seuil et de l'analyse de puissance avant la collecte. Avec 20 à 30 participants, seuls des effets importants sont détectables.
3. **Condition d'activation.** Le coefficient η reste à 0 tant qu'une estimation issue d'un protocole randomisé ne valide pas les critères fixés d'avance (et nécessite alors l'export explicite des modèles c(u,i), comme vérifié par l'`assert` du notebook).
4. Hors ligne, uniquement à titre d'analyse de sensibilité (sans activation en production) : double machine learning, calibration sur plusieurs contrôles négatifs, bornes de Rosenbaum ou E-values.

Modifications techniques nécessaires pour activer cette piste ultérieurement :

- un tirage d'exploration dans `engine.recommend` ;
- une colonne `propensity` dans `exposures` ;
- un estimateur IPS dans `analytics` ;
- un panneau de suivi dans l'Observatoire ;
- la mention de l'exploration aléatoire dans le formulaire de consentement.

Cette extension reste volontairement non implémentée et non activée dans le déploiement actuel.

## 5. σ_c = 0,1709 contre 0,1699

`SIGMA_C = std(concat(c))` sur les composantes de validation (cellule 21). Le c(u,i) vient des prédictions du T-Learner.

| | Sortie stockée du notebook | Ré-exécution |
|---|---|---|
| Environnement | sklearn 1.8.0 · numpy 2.4.2 · pandas 3.0.0 · scipy 1.17.0 | sklearn 1.10.0 · numpy 2.5.3 · pandas 3.0.5 · scipy 1.18.1 |
| σ_c | 0,1699 | 0,17092 |
| ATT, SMD, IPW, placebo | — | identiques à 3 décimales |
| η = 0, nDCG@10 val | 0,3442 | 0,3442 |
| η = 0,1 / 0,25 / 0,5 / 1, nDCG@10 val | 0,3455 / 0,3402 / 0,3284 / 0,3070 | 0,3446 / 0,3384 / 0,3270 / 0,3052 |
| Test du modèle final | nDCG 0,3490 · HR 0,9773 · ILD 0,8565 · Cov 0,2623 | **identique** |

**Cause.** De petites différences numériques dans HistGradientBoosting et LogisticRegression entre versions de
bibliothèques. La graine (SEED = 42) est la même.

**Effet.** σ_c n'apparaît que multiplié par η. Avec η = 0, il n'a **aucun effet** sur les scores servis, et tous les
résultats du modèle final sont reproduits exactement. Seule la variante exploratoire varie, d'environ 0,002 nDCG en
validation, sans changer ni le classement des η ni la décision.

**Pour une reproductibilité bit à bit** de la partie causale, il faut épingler les versions d'origine
(`scikit-learn==1.8.0`, `numpy==2.4.2`, `pandas==3.0.0`, `scipy==1.17.0`) dans `requirements-ml.txt` puis relancer
`build_artifacts.py`.
