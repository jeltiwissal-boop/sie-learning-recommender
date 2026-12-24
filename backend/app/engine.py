"""Couche modèle : moteur hybride du notebook servi en ligne.

- `HybridRecommender` (artifacts/recommender.py exporté par le notebook, copié sans modification dans
  app/model/recommender.py) fournit la mécanique Weighted + Switching + Cascade + MMR (`_rank_candidates`),
  la standardisation `_z` et le profil d'onboarding `_onboarding_vec`.
- `LiveRecommender` hérite de cette classe et ne fait que brancher le Feature Store M2 SIE à la place des
  matrices OULAD : mêmes formules, mêmes hyperparamètres validés (poids, λ, h, W, n_cand, η, σ_c).
- `OuladReplay` sert le moteur exporté tel quel sur les inscriptions OULAD lorsque les artefacts lourds
  ont été régénérés (ml/build_artifacts.py).
"""
import math
import threading
import time
import uuid
from collections import OrderedDict

import numpy as np
import pandas as pd

from . import db
from .config import (ARTIFACTS_DIR, CACHE_SIZE, CACHE_TTL_S, MODEL_CFG, OFFLINE, oulad_available)
from .feature_store import TYPE_FR, ItemStore, Snapshot, UserState, iso, now_utc, parse_ts
from .model.recommender import HybridRecommender

ATT = {r["type"]: r["att"] for r in OFFLINE["causal"]["psm"]}
CAUSAL_STATUS = "association observée, non validée" if not MODEL_CFG["causal_valid"] else "estimation retenue"

REASONS = {
    "NCF": "des étudiants au parcours proche du tien l'ont consultée",
    "CBF_warm": "elle ressemble (type, période du cours) aux ressources que tu consultes",
    "CBF_cold": "elle correspond aux thèmes et à la période actuelle de ton cours",
    "POP": "elle est très consultée en ce moment par les étudiants de ton cours",
}


class LiveRecommender(HybridRecommender):
    def __init__(self, store: ItemStore, snap: Snapshot, cfg: dict):
        # Pas d'appel au constructeur parent (qui lit les fichiers OULAD) : on injecte le Feature Store M2 SIE.
        self.cfg = dict(cfg)
        self.items = pd.DataFrame({"item": np.arange(store.n), "id_site": store.ids, "activity_type": store.types})
        self.X = store.X
        self.types = store.types
        self.pop = snap.pop_course
        self.pop_rec = snap.pop_recent
        self.cold = snap.pop_course == 0
        self.att = dict(ATT)
        self.store = store
        self.snap = snap

    # --- profils ----------------------------------------------------------
    def onboarding_profile(self, onboarding):
        base = self._onboarding_vec(0, self.store.n)  # profil d'onboarding du notebook (centroïde rééquilibré)
        pref = self.store.pref_vector(onboarding)
        if pref is None:
            return base
        v = base + pref  # enrichissement par le questionnaire (recommandé en §10.3 du notebook)
        return v / np.linalg.norm(v)

    def history_profile(self, weights: dict, now=None):
        """Centroïde pondéré avec décroissance temporelle de demi-vie h (cbf_profile du notebook)."""
        if not weights:
            return None
        h = self.cfg["h_cbf"]
        now = now or now_utc()
        idx = np.array(list(weights.keys()))
        w = np.array([v[0] for v in weights.values()], dtype=np.float64)
        if h is not None:
            age = np.array([(now - parse_ts(v[1])).total_seconds() / 86400 for v in weights.values()])
            w = w * (0.5 ** (np.maximum(age, 0) / h))
        prof = (w[:, None] * self.X[idx]).sum(0)
        n = np.linalg.norm(prof)
        return prof / n if n > 0 else None

    # --- classement -------------------------------------------------------
    def rank_hybrid(self, it, prof, k, lam):
        z_cbf = self._z(self.X[it] @ prof)
        z_ncf = np.full(len(it), np.nan)  # Switching : aucun embedding NeuMF pour un nouvel apprenant
        z_pop = self._z(np.log1p(self.pop_rec[it]))
        sel = self._rank_candidates(it, z_ncf, z_cbf, z_pop, k, lam, explain=False, cold_user=False)
        return np.asarray(sel, dtype=np.int64), z_ncf, z_cbf, z_pop

    def rank_baseline(self, it, k):
        """Baseline A = popularité récente (W = 7 j), meilleure baseline du notebook, départage stable."""
        sc = self.pop_rec[it]
        order = np.lexsort((it, -self.pop[it], -sc))[:k]
        return it[order]


class RecService:
    def __init__(self):
        self.lock = threading.RLock()
        self.store = ItemStore()
        self.cache = OrderedDict()
        self.stats = {"hits": 0, "misses": 0}
        self.oulad = None
        self.reload()

    # Version servie + λ de production (pilotable depuis le Control Center MMR)
    def reload(self):
        with self.lock:
            self.epoch = db.get_setting("config_epoch", "0")
            self._checked = time.monotonic()
            rev = db.get_setting("catalog_rev", "0")
            if rev != getattr(self, "catalog_rev", rev):  # catalogue modifié depuis l'espace administrateur
                self.store = ItemStore()
            self.catalog_rev = rev
            v = db.get_setting("active_model_version", "m2sie_v0")
            self.snap = Snapshot.load(v, self.store.n, self.store.ids)
            self.snap.version = v
            cfg = dict(MODEL_CFG)
            cfg["lambda"] = float(db.get_setting("lambda", MODEL_CFG["lambda"]))
            self.engine = LiveRecommender(self.store, self.snap, cfg)
            self.cache.clear()

    def maybe_sync(self, every_s=1.0):
        """Avec plusieurs workers uvicorn : relit λ / version active si un autre processus les a changés."""
        if time.monotonic() - self._checked < every_s:
            return
        self._checked = time.monotonic()
        if db.get_setting("config_epoch", "0") != self.epoch:
            self.reload()

    @property
    def model_version(self):
        return self.snap.version

    @property
    def lam(self):
        return self.engine.cfg["lambda"]

    def invalidate(self, pid=None):
        with self.lock:
            if pid is None:
                self.cache.clear()
            else:
                for key in [k for k in self.cache if k[0] == pid]:
                    self.cache.pop(key, None)

    def _cache_get(self, key):
        with self.lock:
            v = self.cache.get(key)
            if v and time.time() - v[0] < CACHE_TTL_S:
                self.cache.move_to_end(key)
                self.stats["hits"] += 1
                return v[1]
            self.stats["misses"] += 1
            return None

    def _cache_put(self, key, val):
        with self.lock:
            self.cache[key] = (time.time(), val)
            while len(self.cache) > CACHE_SIZE:
                self.cache.popitem(last=False)

    def compute(self, user: dict, k=10, lam=None, arm=None, state: UserState | None = None):
        """Top-K pour un utilisateur de la plateforme. Retourne (items détaillés, cold_start)."""
        eng = self.engine
        lam = eng.cfg["lambda"] if lam is None else float(lam)
        arm = arm or user["arm"]
        st = state or UserState(user["pseudo_id"], self.store)
        mask = np.ones(self.store.n, bool)
        if len(st.seen):
            mask[st.seen] = False  # exclusion des ressources déjà consultées
        it = np.where(mask)[0]
        if len(it) == 0:
            return [], not st.has_history
        import json as _j
        onboarding = _j.loads(user["onboarding"]) if user.get("onboarding") else None
        weights, trap = st.implicit_weights(self.snap)
        prof = eng.history_profile(weights)
        cold = prof is None
        if cold:
            prof = eng.onboarding_profile(onboarding)
        if arm == "A":
            sel = eng.rank_baseline(it, k)
            z_cbf = eng._z(eng.X[it] @ prof)
            z_pop = eng._z(np.log1p(eng.pop_rec[it]))
        else:
            sel, _, z_cbf, z_pop = eng.rank_hybrid(it, prof, k, lam)
        return self._explain(it, sel, z_cbf, z_pop, cold, arm, prof, onboarding, trap), cold

    def _explain(self, it, sel, z_cbf, z_pop, cold, arm, prof, onboarding, trap):
        eng = self.engine
        w_ncf, w_cbf, w_pop = eng.cfg["weights"]
        pos = {int(i): j for j, i in enumerate(it)}
        rel_all = (w_cbf * z_cbf + w_pop * z_pop) / (w_cbf + w_pop)
        rel_rank = {int(it[j]): r for r, j in enumerate(np.argsort(-rel_all, kind="stable"))}
        themes_pref = set((onboarding or {}).get("themes", []))
        out = []
        for rank, i in enumerate(sel, 1):
            i = int(i)
            j = pos[i]
            if arm == "A":  # baseline : seule la popularité récente intervient dans le classement
                contrib = {"NCF": 0.0, "CBF": 0.0, "POP": float(z_pop[j])}
                top = ["POP"] if eng.pop_rec[i] > 0 else []
            else:
                contrib = {"NCF": 0.0, "CBF": float(w_cbf * z_cbf[j]), "POP": float(w_pop * z_pop[j])}
                top = [a for a, v in sorted(contrib.items(), key=lambda kv: -kv[1]) if v > 0][:2]
            parts = [REASONS["CBF_cold" if cold else "CBF_warm"] if a == "CBF" else REASONS[a] for a in top]
            diversity = arm == "B" and rel_rank[i] >= len(sel)
            if diversity:
                parts.append("elle complète la diversité de ta liste")
            fallback = ("elle suit l'ordre du programme, faute de données de popularité récentes" if arm == "A"
                        else "elle complète la diversité de ta liste")
            reason = " ; ".join(parts) if parts else fallback
            t = eng.types[i]
            r = self.store.resources[i]
            details = []
            if arm == "B" and r["theme"] in themes_pref:
                details.append(f"Thème que tu as choisi : {self.store.themes[r['theme']]}")
            if eng.pop_rec[i] > 0:
                n = int(eng.pop_rec[i])
                details.append(f"{n} étudiant{'s' if n > 1 else ''} l'ont ouverte ces 7 derniers jours")
            if cold and arm == "B":
                details.append("Profil d'onboarding (pas encore d'historique)")
            out.append({
                "item_id": int(eng.items.id_site.values[i]), "rank": rank,
                "score": round(float(z_pop[j] if arm == "A" else rel_all[j]), 4),
                "student_explanation": f"{TYPE_FR.get(t, t)} : {reason}.",
                "details": details,
                "teacher_view": {
                    "contrib_NCF": 0.0, "contrib_CBF": round(contrib["CBF"], 3), "contrib_POP": round(contrib["POP"], 3),
                    "causal_term": round(eng.cfg["eta"] * eng.att.get(t, 0.0) / eng.cfg["sigma_c"], 3),
                    "att_type": (f"{eng.att[t]:+.3f} ({CAUSAL_STATUS})" if t in eng.att else "aucune"),
                    "cold_item": bool(eng.cold[i]), "mmr_diversity_pick": bool(diversity),
                    "click_trap_profile": bool(trap), "arm": arm,
                },
                "resource": self.store.public(i),
            })
        return out

    def recommend(self, user, k=10, lam=None, log=True, is_synthetic=None, ts=None):
        t0 = time.perf_counter()
        lam_eff = self.lam if lam is None else float(lam)
        key = (user["pseudo_id"], k, round(lam_eff, 3), user["arm"], self.model_version, user.get("state_version", 0))
        cached = self._cache_get(key)
        hit = cached is not None
        if hit:
            recs, cold = cached
        else:
            recs, cold = self.compute(user, k, lam_eff)
            self._cache_put(key, (recs, cold))
        ms = (time.perf_counter() - t0) * 1000
        rec_id = uuid.uuid4().hex[:16]
        if log:
            syn = int(user.get("is_synthetic", 0) if is_synthetic is None else is_synthetic)
            ts = ts or iso()
            with db.tx() as c:
                c.execute("INSERT INTO rec_requests VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                          (rec_id, user["pseudo_id"], user["arm"], lam_eff, k, self.model_version, ms, int(hit),
                           int(cold), ts, syn))
                c.executemany("INSERT INTO exposures(rec_id,pseudo_id,item_id,rank,score,arm,ts,is_synthetic) VALUES (?,?,?,?,?,?,?,?)",
                              [(rec_id, user["pseudo_id"], r["item_id"], r["rank"], r["score"], user["arm"], ts, syn) for r in recs])
        return {"rec_id": rec_id, "user_id": user["pseudo_id"], "arm": user["arm"], "lambda": lam_eff, "k": k,
                "model_version": self.model_version, "feature_store_version": self.store.version,
                "cold_start": cold, "cache_hit": hit, "latency_ms": round(ms, 3), "recommendations": recs}

    # --- OULAD (moteur exporté du notebook, sans adaptation) --------------
    def oulad_engine(self):
        if self.oulad is None and oulad_available():
            with self.lock:
                if self.oulad is None:
                    self.oulad = HybridRecommender(str(ARTIFACTS_DIR))
        return self.oulad


SERVICE: RecService | None = None


def service() -> RecService:
    global SERVICE
    if SERVICE is None:
        SERVICE = RecService()
    else:
        SERVICE.maybe_sync()
    return SERVICE
