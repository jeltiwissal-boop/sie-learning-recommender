"""Continuité entraînement / inférence (S3.2) : le moteur servi EST celui du notebook."""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]


def notebook_recommender_src():
    nb = json.loads((ROOT / "ml" / "Mini_Projet_Recommendation_Final.ipynb").read_text(encoding="utf-8"))
    for c in nb["cells"]:
        s = "".join(c["source"])
        if "RECOMMENDER_SRC = r'''" in s:
            return s.split("RECOMMENDER_SRC = r'''", 1)[1].split("'''", 1)[0]
    raise AssertionError("cellule d'export introuvable")


def test_served_module_is_the_notebook_export_verbatim():
    served = (ROOT / "backend" / "app" / "model" / "recommender.py").read_text(encoding="utf-8")
    assert served.strip() == notebook_recommender_src().strip()


def test_live_engine_does_not_override_ranking_math():
    from app.engine import LiveRecommender
    from app.model.recommender import HybridRecommender
    for name in ("_rank_candidates", "_z", "_onboarding_vec", "_ncf"):
        assert getattr(LiveRecommender, name) is getattr(HybridRecommender, name), name


def test_hyperparameters_match_notebook_outputs():
    cfg = json.loads((ROOT / "artifacts" / "config.json").read_text(encoding="utf-8"))
    assert cfg["weights"] == [0.0, 0.25, 0.75]
    assert cfg["lambda"] == 0.7 and cfg["eta"] == 0.0 and cfg["n_cand"] == 100
    assert cfg["h_cbf"] == 14 and cfg["K"] == 10


def _reference_rank(X, pop, it, z_cbf, z_pop, w, k, lam, n_cand):
    """Ré-implémentation indépendante (Weighted → Cascade → MMR) pour vérifier _rank_candidates."""
    rel = (w[1] * z_cbf + w[2] * z_pop) / (w[1] + w[2])
    order = np.lexsort((it, -pop[it], -rel))[:n_cand]
    cand, s = it[order], rel[order]
    sn = (s - s.min()) / (s.max() - s.min() + 1e-12)
    S = X[cand] @ X[cand].T
    chosen = [int(np.argmax(sn))]
    while len(chosen) < min(k, len(cand)):
        best, bv = None, -np.inf
        for c in range(len(cand)):
            if c in chosen:
                continue
            v = lam * sn[c] - (1 - lam) * max(S[c, j] for j in chosen)
            if v > bv:
                best, bv = c, v
        chosen.append(best)
    return cand[chosen]


def test_rank_candidates_matches_reference_mmr():
    from app.engine import service
    eng = service().engine
    rng = np.random.default_rng(0)
    for lam in (0.3, 0.7, 1.0):
        it = np.sort(rng.choice(len(eng.types), 40, replace=False))
        z_cbf, z_pop = rng.normal(size=len(it)), rng.normal(size=len(it))
        got = eng._rank_candidates(it, np.full(len(it), np.nan), z_cbf, z_pop, 10, lam, False, True)
        if lam >= 1.0:
            rel = (0.25 * z_cbf + 0.75 * z_pop)
            exp = it[np.lexsort((it, -eng.pop[it], -rel))[:10]]
        else:
            exp = _reference_rank(eng.X, eng.pop, it, z_cbf, z_pop, eng.cfg["weights"], 10, lam, eng.cfg["n_cand"])
        assert list(got) == list(exp), lam


def test_lower_lambda_increases_diversity():
    from app.engine import service
    eng = service().engine
    it = np.arange(len(eng.types))
    rng = np.random.default_rng(1)
    z = rng.normal(size=len(it))
    ild = []
    for lam in (1.0, 0.7, 0.3):
        sel = eng._rank_candidates(it, np.full(len(it), np.nan), z, z, 10, lam, False, True)
        S = eng.X[sel] @ eng.X[sel].T
        ild.append(1 - S[np.triu_indices(len(sel), 1)].mean())
    assert ild[0] <= ild[1] <= ild[2]
