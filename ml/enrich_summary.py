"""Enrichit le résumé hors ligne à partir de l'exécution RÉELLE du notebook.

Entrées (produites par ml/build_artifacts.py) :
  * artifacts/offline_summary.json  : écrit par le notebook lui-même (cellule d'export) ; jamais modifié ici
  * ml/_run/namespace.pkl           : variables du notebook après exécution des 35 cellules de code (72 au total)
  * ml/_run/execution.log           : sortie standard de chaque cellule (pour les valeurs seulement imprimées)

Sortie : artifacts/offline_summary_enriched.json (version séparée), avec
  * _meta        : provenance, empreinte SHA-256 du résumé original, versions des bibliothèques
  * _sources     : pour chaque section/champ, la variable du notebook et le calcul appliqué
  * unavailable  : indicateurs que le notebook ne produit pas — affichés comme « indisponible », jamais estimés

Aucune valeur n'est inventée : chaque nombre est lu dans une variable du notebook ou dans sa sortie imprimée.
Les seules transformations sont des renommages de clés, des sélections de lignes et des arrondis d'affichage
documentés dans _sources.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import pickle
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "artifacts"
RUN = ROOT / "ml" / "_run"
ORIG = ART / "offline_summary.json"
OUT = ART / "offline_summary_enriched.json"


def num(x):
    """float JSON-sûr (NaN/inf -> None)."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return x
    return None if (math.isnan(v) or math.isinf(v)) else v


def records(df):
    return [{k: num(v) if not isinstance(v, str) else v for k, v in r.items()} for r in df.to_dict("records")]


def log_value(log: str, pattern: str, label: str):
    m = re.search(pattern, log)
    if not m:
        raise SystemExit(f"Sortie introuvable dans execution.log pour {label!r} (motif {pattern!r})")
    return m


def main():
    for p in (ORIG, RUN / "namespace.pkl", RUN / "execution.log"):
        if not p.exists():
            sys.exit(f"{p} manquant : lancer d'abord `python ml/build_artifacts.py` (exécution réelle du notebook).")
    orig_bytes = ORIG.read_bytes()
    orig = json.loads(orig_bytes)
    with open(RUN / "namespace.pkl", "rb") as f:
        ns = pickle.load(f)
    log = (RUN / "execution.log").read_text(encoding="utf-8")

    out, src, unavailable = {}, {}, []

    # ------------------------------------------------------------------ sections du notebook, recopiées
    for k in ("loi_09_08_cadrage", "latency_inprocess_ms", "drift_reference", "mmr_sensitivity_test"):
        out[k] = copy.deepcopy(orig[k])
        src[k] = f"offline_summary.json[{k!r}] (écrit par le notebook), recopié sans modification"

    out["provenance"] = ("Sorties de l'exécution réelle de Mini_Projet_Recommendation_Final.ipynb sur OULAD complet "
                         "(test 2014J, T = 150, 1 500 inscriptions). Résultats HORS LIGNE — jamais mélangés aux données terrain.")
    src["provenance"] = "texte descriptif (aucune valeur numérique)"

    # ------------------------------------------------------------------ EDA
    eda = copy.deepcopy(orig["eda"])
    m = log_value(log, r"studentVle\s+\((\d+),\s*\d+\)", "studentVle.shape")
    eda["n_events"] = int(m.group(1))
    out["eda"] = eda
    src["eda"] = {
        "*": "offline_summary.json['eda'] (dict écrit par le notebook, cellule d'export)",
        "n_events": "studentVle.shape[0], imprimé par la cellule de chargement (execution.log : « studentVle (n, 6) »)",
    }

    # ------------------------------------------------------------------ protocole
    out["protocol"] = {
        "eval_cohort": ns["EVAL_PRES"], "causal_cohorts": list(ns["HIST_PRES"]),
        "T_val": int(ns["T_VAL"]), "T_test": int(ns["T_TEST"]), "T_cov": int(ns["T_COV"]),
        "n_val": int(len(ns["val_users"])), "n_test": int(len(ns["test_users"])), "K": int(ns["K"]),
        "seed": int(ns["SEED"]),
    }
    src["protocol"] = ("EVAL_PRES, HIST_PRES, T_VAL, T_TEST, T_COV, len(val_users), len(test_users), K, SEED")

    # ------------------------------------------------------------------ tuning (validation)
    rt = ns["res_tune"]
    out["tuning"] = {
        "pop_recent": {str(p): num(v) for (m_, p), v in rt.items() if m_ == "pop_recent"},
        "puresvd": {str(p): num(v) for (m_, p), v in rt.items() if m_ == "svd"},
        "cbf": {("inf" if p is None else str(p)): num(v) for (m_, p), v in rt.items() if m_ == "cbf"},
        "ncf_val_ndcg": [num(v) for v in ns["ncf_hist"]["nDCG@10 val"]],
        "best": {k: int(v) for k, v in ns["best"].items()},
        "weights_best": [float(x) for x in ns["W_BEST"]],
        "weights_ndcg_val": num(ns["w_tab"]["nDCG@10"].max()),
        "weights_grid": records(ns["w_tab"]),
    }
    src["tuning"] = {
        "pop_recent / puresvd / cbf": "res_tune[(modèle, paramètre)] = nDCG@10 validation (T = 90) ; cbf 'inf' = h = None (pas de décroissance)",
        "ncf_val_ndcg": "ncf_hist['nDCG@10 val'] (une valeur par époque)",
        "best": "best (hyperparamètres retenus sur validation)",
        "weights_best": "W_BEST", "weights_ndcg_val": "max(w_tab['nDCG@10'])", "weights_grid": "w_tab (grille des poids, validation)",
    }

    # ------------------------------------------------------------------ résultats test
    out["test_results"] = copy.deepcopy(orig["test_results"])
    src["test_results"] = "offline_summary.json['test_results'] (= main_table du notebook), recopié"

    cmp_df = ns["cmp_df"]
    out["paired_tests"] = [{
        "A": r["Modèle A"], "B": r["Modèle B"], "delta": num(r["Δ nDCG@10 (A − B)"]), "IC95": r["IC95"],
        "p_wilcoxon": num(r["p Wilcoxon"]), "p_holm": num(r["p Holm"]), "conclusion": r["conclusion (α = 5 %)"],
    } for r in cmp_df.to_dict("records")]
    src["paired_tests"] = ("cmp_df : Δ nDCG@10 apparié par inscription, IC bootstrap 95 %, Wilcoxon signé-rang, "
                           "correction de Holm sur la famille de tests ; clés renommées (delta, p_holm)")

    out["ablation"] = [{
        "Variante": r["Variante"], "poids": r["poids (NCF, CBF, POP)"], "nDCG@10": r["nDCG@10"], "HR@10": r["HR@10"],
        "ILD": r["ILD"], "Coverage": r["Coverage"], "comparee_a": r["comparée à"],
        "delta": r["Δ nDCG"] if r["Δ nDCG"] != "" else None, "IC95": r["IC95"] or None,
        "p": r["p"] if r["p"] != "" else None, "p_holm": r["p Holm"] if r["p Holm"] != "" else None,
    } for r in orig["ablation"]]
    src["ablation"] = "offline_summary.json['ablation'] (= abl_df) ; clés renommées : Δ nDCG -> delta, p Holm -> p_holm"

    out["mmr_sensitivity_val"] = records(ns["lam_val"])
    src["mmr_sensitivity_val"] = "lam_val (balayage λ sur validation, T = 90)"
    src["mmr_sensitivity_test"] = "offline_summary.json['mmr_sensitivity_test'] (= lam_test), recopié"

    # ------------------------------------------------------------------ cold-start
    out["cold_start_user"] = copy.deepcopy(orig["cold_start_user"])
    src["cold_start_user"] = "offline_summary.json['cold_start_user'] (= res_cold), recopié"
    cit = ns["cold_item_tables"]
    rows = []
    for split, df in cit.items():
        d = {"split": split.replace("T = ", "T=")}
        for r in df.to_dict("records"):
            d[r["Modèle"]] = num(r["nDCG@10"])
        rows.append(d)
    out["cold_start_item"] = rows
    src["cold_start_item"] = "cold_item_tables[split]['nDCG@10'] par modèle (items jamais vus à T)"

    # ------------------------------------------------------------------ causal (§8)
    psm, nc = ns["psm"], ns["neg_ctrl"]
    crit = []
    psm_rows = []
    rob = {r["type k"]: r for r in ns["rob"]}
    het = {r["type k"]: r for r in ns["het_rows"]}
    mu = {r["type k"]: r for r in ns["mu_auc_rows"]}
    pt = ns["psm_table"].set_index("type k")
    for k in ns["CAUSAL_TYPES"]:
        o = psm[k]
        c1 = o["max|SMD| après"] < 0.1
        c2 = o["% traités appariés"] >= 0.9
        c3 = not (o["IC95 final"][0] <= 0 <= o["IC95 final"][1])
        c4 = not ns["nc_sig"]
        crit.append({"type": k, "c1_smd_lt_0_10": bool(c1), "c2_matched_ge_90pct": bool(c2),
                     "c3_ci_excludes_0": bool(c3), "c4_negative_control_ns": bool(c4), "valide": bool(o["valide"])})
        psm_rows.append({
            "type": k, "cours": int(o["cours"]), "n": int(o["n"]), "traités": int(o["traités"]), "témoins": int(o["témoins"]),
            "auc_propension": num(o["AUC propension"]), "pct_apparies": num(o["% traités appariés"]),
            "max_smd_avant": num(o["max|SMD| avant"]), "max_smd_apres": num(o["max|SMD| après"]),
            "naif": num(o["naïf (diff. brute)"]),
            "att": num(o["ATT final"]), "ic95": [num(x) for x in o["IC95 final"]],
            "att_ipw": num(o["ATT IPW (Hájek)"]), "ic95_ipw": [num(x) for x in o["IC95 IPW"]],
            "att_suivante": num(o["ATT suivante"]), "ic95_suivante": [num(x) for x in o["IC95 suivante"]],
            "evalue": num(o["E-value"]), "evalue_ic": num(o["E-value IC"]),
            "decision": pt.loc[k, "décision (4 critères)"],
            "j60_att_ic95": rob[k]["ATT final (J60) [IC95]"], "j60_max_smd_apres": num(rob[k]["max|SMD| après (J60)"]),
            "tlearner_q5_q1": num(het[k]["Q5 − Q1"]), "tlearner_q5_q1_ic95": het[k]["IC95"],
            "tlearner_auc_mu1": num(mu[k]["AUC μ1 (hors pli)"]), "tlearner_auc_mu0": num(mu[k]["AUC μ0 (hors pli)"]),
            "cate_ok": bool(ns["cate_ok"][k]),
        })
    eta_val = records(ns["eta_val"])
    abl_c = next(r for r in orig["ablation"] if r["Variante"].startswith("+ composante causale"))
    out["causal"] = {
        "population": {"cohorts": list(ns["HIST_PRES"]), "n_enrolled_J90": int(len(ns["pop90"])),
                       "n_enrolled_J60": int(len(ns["pop60"])), "n_covariates": int(len(ns["COV"])),
                       "covariate_window_days": int(ns["T_COV"]), "treatment_window": f"]{int(ns['T_COV'])}, {int(ns['T_VAL'])}]"},
        "psm": psm_rows,
        "negative_control": {
            "type": nc["type"], "traités": int(nc["traités"]), "témoins": int(nc["témoins"]),
            "pct_apparies": num(nc["% traités appariés"]), "max_smd_apres": num(nc["max|SMD| après"]),
            "naif": num(nc["naïf (diff. brute)"]), "att": num(nc["ATT final"]), "ic95": [num(x) for x in nc["IC95 final"]],
            "att_ipw": num(nc["ATT IPW (Hájek)"]), "significatif": bool(ns["nc_sig"]),
        },
        "criteria": crit,
        "criteria_definition": ["(1) max|SMD| après appariement < 0,10", "(2) ≥ 90 % des traités appariés",
                                "(3) IC95 de l'ATT excluant 0", "(4) contrôle négatif homepage NON significatif"],
        "causal_valid": bool(ns["CAUSAL_VALID"]), "eta": num(ns["ETA"]), "eta_exploratory": num(ns["ETA_EXPLO"]),
        "sigma_c": num(ns["SIGMA_C"]), "eta_validation": eta_val,
        "exploratory_ablation": {"nDCG@10": abl_c["nDCG@10"], "delta": abl_c["Δ nDCG"], "IC95": abl_c["IC95"],
                                 "p_holm": abl_c["p Holm"], "ILD": abl_c["ILD"], "Coverage": abl_c["Coverage"]},
        "decision": ns["msg"],
    }
    src["causal"] = {
        "population": "HIST_PRES ; len(pop90) (inscrits encore actifs à J90) ; len(pop60) ; len(COV) covariables pré-traitement ; T_COV, T_VAL",
        "psm[*]": "psm[k] (psm_analysis : PSM 1:1 intra-cours, caliper 0,2σ du logit, IC bootstrap) — clés renommées",
        "psm[*].att_ipw / ic95_ipw": "psm[k]['ATT IPW (Hájek)'], psm[k]['IC95 IPW']",
        "psm[*].att_suivante": "psm[k]['ATT suivante'] (issue : évaluation suivante)",
        "psm[*].evalue": "psm[k]['E-value'] / ['E-value IC']",
        "psm[*].decision": "psm_table['décision (4 critères)']",
        "psm[*].j60_*": "rob (robustesse : covariables arrêtées à J60)",
        "psm[*].tlearner_*": "het_rows (écart d'effet Q5 − Q1 de τ̂ hors pli) et mu_auc_rows (AUC hors pli de μ1, μ0)",
        "psm[*].cate_ok": "cate_ok[k]",
        "negative_control": "neg_ctrl (psm_analysis('homepage', pop90)) ; significatif = nc_sig",
        "criteria": ("recalcul des booléens à partir de psm[k] avec EXACTEMENT les seuils du code du notebook "
                     "(cellule 17 : SMD < 0,1 ; % appariés ≥ 0,9 ; IC excluant 0 ; cellule 19 : ET NON nc_sig) ; "
                     "'valide' = psm[k]['valide'] tel que calculé par le notebook"),
        "causal_valid / eta / eta_exploratory / sigma_c": "CAUSAL_VALID, ETA, ETA_EXPLO, SIGMA_C",
        "eta_validation": "eta_val (nDCG/HR/ILD sur validation pour η ∈ {0 ; 0,1 ; 0,25 ; 0,5 ; 1})",
        "exploratory_ablation": "offline_summary.json['ablation'], ligne « + composante causale (exploratoire) »",
        "decision": "msg",
    }

    # ------------------------------------------------------------------ exposition, équité, piège du clic
    ex = ns["exp_types"].sort_values(ex_col := [c for c in ns["exp_types"].columns if c.startswith("Hybride final")][0],
                                     ascending=False).head(10)
    out["exposure_by_type"] = [{"type": t, "Hybride final": num(r[ex_col]),
                                "Popularité récente": num(r["Popularité récente (W=7)"]), "NCF": num(r["NCF (NeuMF)"])}
                               for t, r in ex.iterrows()]
    src["exposure_by_type"] = "exp_types (part des expositions top-10 par type d'activité, test) — 10 types les plus exposés par l'hybride"

    fd = ns["fair_df"]
    hyb = fd[fd["modèle"].str.startswith("Hybride final")]
    sel = hyb[(hyb["indicateur"].str.startswith("Equal opportunity")) | (hyb["p Holm"] < 0.05)]
    out["fairness"] = [{"attribut": f"{r['attribut']} — {r['groupes (A / B)']}", "indicateur": r["indicateur"],
                        "A": num(r["A"]), "B": num(r["B"]), "ecart": num(r["écart A − B"]), "IC95": r["IC95"],
                        "p": num(r["p"]), "p_holm": num(r["p Holm"])} for _, r in sel.iterrows()]
    out["fairness_all"] = records(fd)
    src["fairness"] = ("fair_df, lignes « Hybride final » : toutes les lignes Equal opportunity (Recall@10) + toute ligne "
                       "significative après Holm (p Holm < 0,05)")
    src["fairness_all"] = "fair_df complet (3 modèles × 5 attributs × 3 indicateurs)"

    m = log_value(log, r"À T = (\d+) : ([\d,]+) inscriptions en situation de clics sans progression \(([\d.]+)% des actives\) ; "
                       r"([\d,]+) paires ramenées à w=1 \(([\d.]+)%\)", "piège du clic")
    out["click_trap"] = {"T": int(m.group(1)), "regs_flagged_T150": int(m.group(2).replace(",", "")),
                         "share_active": float(m.group(3)) / 100, "pairs_reweighted": int(m.group(4).replace(",", "")),
                         "share_pairs": float(m.group(5)) / 100, "test_regs_flagged": int(len(ns["trap_test"]))}
    src["click_trap"] = ("len(_trap), _trap_pct, _p['trap'].sum(), _p['trap'].mean() : variables temporaires supprimées par la "
                         "cellule (del) — valeurs lues dans sa sortie imprimée (execution.log, arrondi d'impression 0,1 %) ; "
                         "test_regs_flagged = len(trap_test)")

    # ------------------------------------------------------------------ drift, stabilité, parité
    out["concept_drift"] = {"success_hist": num(ns["y_hist"]), "success_2014J": num(ns["y_eval"])}
    src["concept_drift"] = "y_hist = regs.loc[is_hist, 'success'].mean(), y_eval = regs.loc[is_eval, 'success'].mean() (taux de réussite historique vs 2014J)"
    out["popularity_rank_stability_spearman"] = num(ns["rho_pop"])
    src["popularity_rank_stability_spearman"] = "rho_pop = spearmanr(pop_90, pop_150) (stabilité des rangs de popularité 2014J, T = 90 vs T = 150)"
    out["parity_module_notebook"] = {"warm": num(ns["same_warm"]), "cold": num(ns["same_cold"])}
    src["parity_module_notebook"] = "same_warm, same_cold (part de recommandations identiques module exporté / notebook)"

    # ------------------------------------------------------------------ indisponible : signalé, jamais estimé
    unavailable = [
        {"metric": "Effet causal validé d'un type de ressource sur la réussite",
         "reason": "Aucune estimation ne passe les 4 critères pré-spécifiés (contrôle négatif homepage significatif) : CAUSAL_VALID = False."},
        {"metric": "Correction du biais d'exposition / de position (IPS, propensités d'affichage)",
         "reason": "OULAD ne journalise pas ce qui a été affiché aux étudiants ; le notebook n'estime aucune propension d'exposition."},
        {"metric": "Effet causal en ligne d'une recommandation (M2 SIE)",
         "reason": "Requiert une expérience randomisée sur les données terrain consenties ; non mesurable hors ligne."},
        {"metric": "Latence P95 sous charge HTTP",
         "reason": "Le notebook ne mesure que la latence in-process (latency_inprocess_ms) ; la P95 HTTP est mesurée en ligne par la plateforme."},
    ]

    import numpy, pandas, scipy, sklearn
    vers = {"numpy": numpy.__version__, "pandas": pandas.__version__, "scipy": scipy.__version__, "sklearn": sklearn.__version__}
    out["_meta"] = {
        "kind": "offline_summary_enriched",
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "generated_by": "ml/enrich_summary.py",
        "notebook": "ml/Mini_Projet_Recommendation_Final.ipynb",
        "original_summary": "artifacts/offline_summary.json (inchangé)",
        "original_sha256": hashlib.sha256(orig_bytes).hexdigest(),
        "namespace_variables": len(ns),
        "versions": vers,
        "rule": "Aucune métrique fabriquée : chaque valeur provient d'une variable du notebook ou de sa sortie imprimée (voir _sources).",
    }
    out["_sources"] = src
    out["unavailable"] = unavailable

    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False), encoding="utf-8")
    assert ORIG.read_bytes() == orig_bytes, "le résumé original a été modifié"
    print(f"{OUT.relative_to(ROOT)} écrit ({len(out) - 3} sections, {len(unavailable)} indicateurs déclarés indisponibles) ; "
          f"{ORIG.relative_to(ROOT)} inchangé (sha256 {out['_meta']['original_sha256'][:12]}…)")


if __name__ == "__main__":
    main()
