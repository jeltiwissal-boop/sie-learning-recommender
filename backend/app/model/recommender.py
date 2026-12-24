# recommender.py — moteur hybride Piste 5 (généré par Mini_Projet_Recommendation_Final.ipynb)
# Dépendances : numpy, pandas, scipy.
import json
import os
import numpy as np
import pandas as pd
from scipy.sparse import load_npz

TYPE_FR = {
    "oucontent": "contenu de cours",
    "resource": "document",
    "subpage": "page de cours",
    "url": "lien externe",
    "forumng": "forum",
    "quiz": "quiz",
    "homepage": "page d'accueil",
    "ouwiki": "wiki",
    "glossary": "glossaire",
}


class HybridRecommender:
    def __init__(self, art_dir):
        j = lambda f: os.path.join(art_dir, f)
        with open(j("config.json"), encoding="utf-8") as f:
            self.cfg = json.load(f)
        self.items = pd.read_csv(j("items.csv"))
        self.regs = pd.read_csv(j("registrations.csv"))
        self.key2reg = {
            (a, b, c): r
            for a, b, c, r in zip(
                self.regs.id_student, self.regs.code_module, self.regs.code_presentation, self.regs.reg
            )
        }
        self.course_bounds = {
            c: (int(g["item"].min()), int(g["item"].max()) + 1)
            for c, g in self.items.groupby("course")
        }
        self.start = self.regs.start.values
        self.end = self.regs.end.values
        self.X = np.load(j("item_tfidf.npy"))
        self.p = dict(np.load(j("ncf_params.npz")))
        self.pop = np.load(j("pop_course.npy"))
        self.pop_rec = np.load(j("pop_recent.npy"))
        self.W = load_npz(j("implicit_weights.npz")).tocsr()
        self.LAST = load_npz(j("last_day.npz")).tocsr()
        self.cold = self.items.cold.values.astype(bool)
        self.types = self.items.activity_type.values
        ce = pd.read_csv(j("causal_estimates.csv"))
        self.att = dict(zip(ce["type"], ce["ATT final"]))

    def _ncf(self, r, it):
        p = self.p
        u = np.full(len(it), r)
        g = p["P_g"][u] * p["Q_g"][it]
        x = np.concatenate([p["P_m"][u], p["Q_m"][it]], axis=1)
        m1 = np.maximum(x @ p["W1"] + p["b1"], 0)
        m2 = np.maximum(m1 @ p["W2"] + p["b2"], 0)
        z = np.concatenate([g, m2], axis=1) @ p["w_out"] + p["b_out"][0]
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30.0, 30.0)))

    @staticmethod
    def _z(x, mask=None):
        m = np.ones(len(x), bool) if mask is None else mask
        out = np.full(len(x), np.nan)
        if m.sum() == 0:
            return out
        sd = x[m].std()
        out[m] = (x[m] - x[m].mean()) / sd if sd > 0 else 0.0
        return out

    def _onboarding_vec(self, s, e):
        t = self.types[s:e]
        cnt = pd.Series(t).value_counts()
        wt = 1.0 / np.sqrt(cnt.reindex(t).values)
        v = (wt[:, None] * self.X[s:e]).sum(0)
        return v / np.linalg.norm(v)

    def _profile(self, r, s, e):
        a, b = self.W.indptr[r], self.W.indptr[r + 1]
        idx = self.W.indices[a:b]
        h = self.cfg["h_cbf"]
        if len(idx):
            w = self.W.data[a:b].astype(np.float64)
            if h is not None:
                w = w * (0.5 ** ((self.cfg["T_test"] - (self.LAST.data[a:b] - 1000)) / h))
            prof = (w[:, None] * self.X[idx]).sum(0)
            n = np.linalg.norm(prof)
            if n > 0:
                return prof / n
        return self._onboarding_vec(s, e)

    def _rank_candidates(self, it, z_ncf, z_cbf, z_pop, k, lam, explain, cold_user):
        cfg = self.cfg
        if len(it) == 0:
            return [] if explain else np.array([], dtype=int)
        w_ncf, w_cbf, w_pop = cfg["weights"]
        eta = cfg["eta"]
        c = np.array([self.att.get(t, 0.0) for t in self.types[it]])
        av = ~np.isnan(z_ncf)
        num = w_ncf * np.nan_to_num(z_ncf) + w_cbf * z_cbf + w_pop * z_pop
        den = w_ncf * av + w_cbf + w_pop
        rel = np.where(den > 0, num / np.where(den > 0, den, 1), -np.inf)
        tie = self.pop[it]

        order = np.lexsort((it, -tie, -rel))[:cfg["n_cand"]]
        order = order[np.isfinite(rel[order])]
        if len(order) == 0:
            return [] if explain else np.array([], dtype=int)

        s2 = rel[order] + eta * c[order] / cfg["sigma_c"]
        cand = it[order]
        if lam >= 1.0:
            sel = cand[np.lexsort((cand, -tie[order], -s2))[:k]]
        else:
            sn = (s2 - s2.min()) / (s2.max() - s2.min() + 1e-12)
            V = self.X[cand]
            S = V @ V.T
            chosen = [int(np.argmax(sn))]
            while len(chosen) < min(k, len(cand)):
                val = lam * sn - (1 - lam) * S[:, chosen].max(1)
                val[chosen] = -np.inf
                chosen.append(int(np.argmax(val)))
            sel = cand[chosen]

        if not explain:
            return sel

        pos = {int(i): j for j, i in enumerate(it)}
        out = []
        reasons = {
            "NCF": "des étudiants au parcours proche du tien l'ont consultée",
            "CBF": (
                "elle correspond aux thèmes et à la période actuelle de ton cours"
                if cold_user
                else "elle ressemble (type, période du cours) aux ressources que tu consultes"
            ),
            "POP": "elle est très consultée en ce moment par les étudiants de ton cours",
        }
        for i in sel:
            j = pos[int(i)]
            contrib = {
                "NCF": w_ncf * (0 if np.isnan(z_ncf[j]) else z_ncf[j]),
                "CBF": w_cbf * z_cbf[j],
                "POP": w_pop * z_pop[j],
            }
            top = [a for a, v in sorted(contrib.items(), key=lambda kv: -kv[1]) if v > 0][:2]
            ex = " ; ".join(reasons[a] for a in top) if top else "elle complète la diversité de ta liste"
            out.append({
                "id_site": int(self.items.id_site.values[i]),
                "type": self.types[i],
                "explication": f"{TYPE_FR.get(self.types[i], self.types[i]).capitalize()} de ton cours : {ex}.",
            })
        return out

    def recommend(self, reg, k=10, cold_user=False, lam=None, explain=False):
        lam = self.cfg["lambda"] if lam is None else lam
        r = int(reg)
        s, e = int(self.start[r]), int(self.end[r])
        mask = np.ones(e - s, bool)
        if not cold_user:
            mask[self.W.indices[self.W.indptr[r]:self.W.indptr[r + 1]] - s] = False
        idx = np.where(mask)[0]
        it = idx + s
        warm = ~self.cold[it]
        if cold_user:
            z_cbf = self._z(self.X[it] @ self._onboarding_vec(s, e))
            z_ncf = np.full(len(it), np.nan)
        else:
            z_cbf = self._z(self.X[it] @ self._profile(r, s, e))
            z_ncf = self._z(self._ncf(r, it), warm)
        z_pop = self._z(np.log1p(self.pop_rec[it]))
        return self._rank_candidates(it, z_ncf, z_cbf, z_pop, k, lam, explain, cold_user)

    def recommend_for_course(self, course, k=10, seen_items=None, lam=None, explain=False):
        """Point d'entrée pour un nouvel apprenant (hors historique OULAD) à partir de son cours."""
        lam = self.cfg["lambda"] if lam is None else lam
        s, e = self.course_bounds[course]
        mask = np.ones(e - s, bool)
        if seen_items:
            seen_arr = np.asarray(list(seen_items), dtype=int)
            in_b = seen_arr[(seen_arr >= s) & (seen_arr < e)]
            mask[in_b - s] = False
        it = np.where(mask)[0] + s
        z_cbf = self._z(self.X[it] @ self._onboarding_vec(s, e))
        z_ncf = np.full(len(it), np.nan)
        z_pop = self._z(np.log1p(self.pop_rec[it]))
        return self._rank_candidates(it, z_ncf, z_cbf, z_pop, k, lam, explain, cold_user=True)
