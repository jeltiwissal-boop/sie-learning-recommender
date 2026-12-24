"""Validation du réentraînement (S4.3) — backtest temporel avant promotion d'une version.

Protocole (fixé avant toute donnée terrain, comme la règle causale du notebook) :

1. Coupure t_c = minuit UTC, RETRAIN_HOLDOUT_DAYS jours avant maintenant. Les interactions antérieures servent
   à apprendre les composantes du moteur (popularités, seuils du piège du clic) exactement comme l'ETL ; les
   consultations postérieures SPONTANÉES (catalogue, hors liste recommandée) servent de vérité (même logique que
   le split temporel T = 150 du notebook). Les consultations issues d'une recommandation sont exclues : elles
   dépendent de la version qui les a affichées (biais d'exposition / boucle de rétroaction) et avantageraient
   mécaniquement la version en place.
2. Pour chaque étudiant ayant consulté après t_c au moins une ressource non vue avant t_c, l'état (historique,
   poids implicites, profil CBF avec décroissance h) est reconstruit à t_c, puis le Top-10 hybride (B) est
   calculé avec : (a) le CANDIDAT appris sur [.., t_c[ ; (b) la version PARENTE (active) ; (c) la version
   v0 sans apprentissage (référence). Métriques : HR@10, nDCG@10 et Recall@10 (pertinence binaire).
3. Différences appariées candidat − parent et candidat − v0 sur nDCG@10, IC bootstrap 95 % par étudiant
   (2 000 tirages).
4. Règle de promotion :
   - n évaluables < RETRAIN_MIN_EVAL_USERS -> « promue sans validation » (signalé ; rien n'est affirmé) ;
   - IC95 vs v0 entièrement < 0 (apprendre dégrade : données corrompues, rafale de clics…) -> « rejetée » ;
   - IC95 vs parent entièrement < 0, parent sans fuite -> « rejetée » ;
     une version rejetée est enregistrée mais NON activée (activation manuelle possible, tracée) ;
   - sinon -> « validée ».
Si la version parente a été créée après t_c (cas courant avec un ETL toutes les 15 min), elle a vu la période
de test : la comparaison avec elle est marquée parent_leak, reste indicative et ne peut pas justifier un rejet.

Le candidat backtesté est appris sans la période de test ; la version publiée est ensuite réapprise sur toutes
les données (pratique standard : valider le protocole, puis réajuster sur l'ensemble).
"""
from datetime import datetime, time as dtime, timedelta, timezone

import json
import numpy as np

from . import db
from .config import MODEL_CFG, RETRAIN_HOLDOUT_DAYS, RETRAIN_MIN_EVAL_USERS
from .feature_store import CONSULT_EVENTS, Snapshot, UserState, iso, now_utc

K = 10
N_BOOT = 2000


def _metrics(sel, truth):
    hits = [int(i in truth) for i in sel[:K]]
    disc = 1 / np.log2(np.arange(2, K + 2))
    idcg = disc[: min(len(truth), K)].sum()
    return {"HR@10": float(any(hits)), "nDCG@10": float((np.array(hits, float) * disc[: len(hits)]).sum() / idcg),
            "Recall@10": sum(hits) / len(truth)}


def backtest(store, include_synthetic, parent_version, learn_fn, holdout_days=None, now=None):
    """learn_fn(until_day, now) -> dict de composantes (pop_course, pop_recent, p75_user_opens, p95_item_opens)."""
    from .engine import LiveRecommender

    holdout_days = RETRAIN_HOLDOUT_DAYS if holdout_days is None else holdout_days
    now = now or now_utc()
    cut_dt = datetime.combine((now - timedelta(days=holdout_days)).date(), dtime.min, tzinfo=timezone.utc)
    cut_day, cut_iso = cut_dt.date().isoformat(), iso(cut_dt)
    syn = (0, 1) if include_synthetic else (0,)
    ph = ",".join("?" * len(syn))
    users = db.q(f"SELECT pseudo_id, onboarding FROM users WHERE is_synthetic IN ({ph})", syn)
    cons = ",".join(f"'{e}'" for e in CONSULT_EVENTS)
    # Vérité = consultations SPONTANÉES (catalogue, rec_id NULL). Une consultation issue d'une liste dépend de la
    # politique qui l'a affichée : l'utiliser favoriserait mécaniquement la version qui a servi (biais d'exposition ;
    # la politique est déterministe, donc sans propension journalisée aucune correction IPS n'est possible).
    post_all = db.q(f"SELECT pseudo_id, item_id, rec_id FROM events WHERE ts>=? AND event_type IN ({cons}) "
                    f"AND is_synthetic IN ({ph})", (cut_iso, *syn))
    post = [r for r in post_all if r["rec_id"] is None]
    n_rec_driven = len(post_all) - len(post)
    truth_raw = {}
    for r in post:
        j = store.idx.get(int(r["item_id"]))
        if j is not None:
            truth_raw.setdefault(r["pseudo_id"], set()).add(j)

    comp = learn_fn(cut_day, cut_dt)
    cand = Snapshot(store.n, {"version": "candidat (backtest)", **comp})
    parent = Snapshot.load(parent_version, store.n, store.ids)
    v0 = Snapshot(store.n)
    cfg = dict(MODEL_CFG)
    cfg["lambda"] = float(db.get_setting("lambda", MODEL_CFG["lambda"]))
    engines = {"candidat": LiveRecommender(store, cand, cfg), "parent": LiveRecommender(store, parent, cfg),
               "v0": LiveRecommender(store, v0, cfg)}

    per = {k: [] for k in engines}
    n_cold = 0
    for u in users:
        truth_all = truth_raw.get(u["pseudo_id"])
        if not truth_all:
            continue
        st = UserState(u["pseudo_id"], store, before=cut_iso)
        truth = truth_all - set(st.seen.tolist())
        if not truth:
            continue
        mask = np.ones(store.n, bool)
        if len(st.seen):
            mask[st.seen] = False
        it = np.where(mask)[0]
        onboarding = json.loads(u["onboarding"]) if u.get("onboarding") else None
        cold = None
        for name, eng in engines.items():
            weights, _ = st.implicit_weights(eng.snap)
            prof = eng.history_profile(weights, now=cut_dt)
            cold = prof is None
            if cold:
                prof = eng.onboarding_profile(onboarding)
            sel = eng.rank_hybrid(it, prof, K, cfg["lambda"])[0]
            per[name].append(_metrics(list(sel), truth))
        n_cold += int(bool(cold))

    n = len(per["candidat"])
    out = {"protocol": f"backtest temporel : apprentissage < {cut_day}, vérité = consultations ≥ {cut_day}",
           "cut_day": cut_day, "holdout_days": holdout_days, "n_eval_users": n, "n_cold_start": n_cold,
           "truth": "consultations spontanées (catalogue) après la coupure",
           "n_truth_events": len(post), "n_rec_driven_excluded": n_rec_driven,
           "parent": parent_version, "min_eval_users": RETRAIN_MIN_EVAL_USERS,
           "parent_leak": bool(parent.created and parent.created >= cut_iso),
           "trained_on": "réel + simulé" if include_synthetic else "réel (TN/TA)"}
    if n:
        out["metrics"] = {name: {m: float(np.mean([r[m] for r in rows])) for m in ("HR@10", "nDCG@10", "Recall@10")}
                          for name, rows in per.items()}
        rs = np.random.default_rng(0)
        idx = rs.integers(0, n, (N_BOOT, n))
        for ref in ("parent", "v0"):
            d = np.array([a["nDCG@10"] - b["nDCG@10"] for a, b in zip(per["candidat"], per[ref])])
            boots = d[idx].mean(1)
            out[f"delta_ndcg_vs_{ref}"] = float(d.mean())
            out[f"ic95_vs_{ref}"] = [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))]
    if n < RETRAIN_MIN_EVAL_USERS:
        out["decision"], out["promote"] = "promue sans validation", True
        out["reason"] = f"{n} étudiant(s) évaluable(s) < {RETRAIN_MIN_EVAL_USERS} : aucune conclusion possible."
    elif out["ic95_vs_v0"][1] < 0:
        out["decision"], out["promote"] = "rejetée", False
        out["reason"] = "L'apprentissage dégrade significativement le classement par rapport à v0 (IC95 de Δ nDCG@10 < 0)."
    elif not out["parent_leak"] and out["ic95_vs_parent"][1] < 0:
        out["decision"], out["promote"] = "rejetée", False
        out["reason"] = "Candidat significativement moins bon que la version active (IC95 de Δ nDCG@10 < 0)."
    else:
        out["decision"], out["promote"] = "validée", True
        out["reason"] = ("Aucune dégradation significative." + (
            " La version active a été apprise après la coupure (elle a vu la période de test) : la comparaison "
            "avec elle est indicative et seule la comparaison avec v0 peut entraîner un rejet." if out["parent_leak"] else ""))
    return out
