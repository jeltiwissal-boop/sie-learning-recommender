"""Indicateurs du tableau de bord, calculés sur les données réelles (ou simulées, jamais mélangées)."""
import json
from collections import Counter, defaultdict
from datetime import timedelta

import numpy as np
import pandas as pd
from scipy import stats

from . import db
from .config import LATENCY_TARGET_MS, OFFLINE, TARGET_INTERACTIONS, TARGET_STUDENTS
from .engine import service
from .feature_store import iso, now_utc
from .monitoring import LATENCY

INTERACTION_TYPES = ("open", "rate", "useful", "not_useful", "complete", "quiz_submit")


def _syn(source):
    return 1 if source == "synthetic" else 0


def overview(source="real"):
    s = _syn(source)
    users = db.q("SELECT cohort, COUNT(*) n FROM users WHERE is_synthetic=? GROUP BY cohort", (s,))
    by_cohort = {r["cohort"] or "—": r["n"] for r in users}
    n_users = sum(by_cohort.values())
    ph = ",".join("?" * len(INTERACTION_TYPES))
    ev = db.q(f"SELECT e.event_type, u.cohort, COUNT(*) n FROM events e JOIN users u USING(pseudo_id) "
              f"WHERE e.is_synthetic=? AND e.event_type IN ({ph}) GROUP BY 1,2", (s, *INTERACTION_TYPES))
    n_inter = sum(r["n"] for r in ev)
    inter_by_type = defaultdict(int)
    inter_by_cohort = defaultdict(int)
    for r in ev:
        inter_by_type[r["event_type"]] += r["n"]
        inter_by_cohort[r["cohort"] or "—"] += r["n"]
    since = (now_utc() - timedelta(days=29)).date().isoformat()
    tl = db.q(f"SELECT substr(e.ts,1,10) day, u.cohort, COUNT(*) n FROM events e JOIN users u USING(pseudo_id) "
              f"WHERE e.is_synthetic=? AND e.event_type IN ({ph}) AND substr(e.ts,1,10)>=? GROUP BY 1,2 ORDER BY 1",
              (s, *INTERACTION_TYPES, since))
    days = [(now_utc() - timedelta(days=29 - i)).date().isoformat() for i in range(30)]
    series = {c: [0] * 30 for c in ("TN", "TA")}
    for r in tl:
        if r["cohort"] in series and r["day"] in days:
            series[r["cohort"]][days.index(r["day"])] = r["n"]
    active7 = db.q1("SELECT COUNT(DISTINCT pseudo_id) n FROM events WHERE is_synthetic=? AND ts>=?",
                    (s, iso(now_utc() - timedelta(days=7))))["n"]
    dwell = db.q1("SELECT COALESCE(SUM(dwell_sec),0) s FROM events WHERE is_synthetic=? AND event_type='close'", (s,))["s"]
    svc = service()
    lat = LATENCY.summary(last_n=3000).get("/recommend/{user_id}", {})
    last_etl = db.q1("SELECT * FROM etl_runs ORDER BY id DESC LIMIT 1")
    return {
        "source": source, "participants": n_users, "participants_by_cohort": by_cohort,
        "interactions": n_inter, "interactions_by_type": inter_by_type, "interactions_by_cohort": inter_by_cohort,
        "targets": {"students": TARGET_STUDENTS, "interactions": TARGET_INTERACTIONS},
        "active_7d": active7, "dwell_hours": round(dwell / 3600, 2),
        "timeline": {"days": days, "series": series},
        "model_version": svc.model_version, "lambda": svc.lam, "feature_store_version": svc.store.version,
        "catalog_size": svc.store.n, "latency": lat, "latency_target_ms": LATENCY_TARGET_MS, "last_etl": last_etl,
        "erasures": db.q1("SELECT COUNT(*) n FROM erasure_log")["n"],
        "cache": svc.stats,
    }


# ---------------------------------------------------------------------------- ranking (en ligne)
def _lists(s):
    exp = pd.DataFrame(db.q("SELECT e.rec_id, e.pseudo_id, e.item_id, e.rank, e.arm, e.ts, u.cohort FROM exposures e "
                            "JOIN rec_requests r USING(rec_id) JOIN users u ON u.pseudo_id=e.pseudo_id "
                            "WHERE e.is_synthetic=? AND r.cache_hit=0", (s,)))
    ev = pd.DataFrame(db.q("SELECT pseudo_id, item_id, event_type, value, ts FROM events WHERE is_synthetic=? "
                           "AND event_type IN ('open','complete','useful','rate','quiz_submit')", (s,)))
    return exp, ev


def _grade(et, v):
    if et == "rate" and v is not None and v >= 4:
        return 3
    if et in ("complete", "useful", "quiz_submit"):
        return 2
    if et == "open":
        return 1
    return 0


def ranking_online(source="real", horizon_days=7, _rows=None):
    """Precision/Recall/nDCG/HR/MRR des listes servies, la vérité étant les consultations postérieures."""
    s = _syn(source)
    exp, ev = _lists(s)
    if exp.empty:
        return {"n_lists": 0, "by_arm": {}, "by_cohort": {}}
    ev_by_user = defaultdict(list)
    if not ev.empty:
        for r in ev.itertuples():
            ev_by_user[r.pseudo_id].append((r.ts, int(r.item_id), _grade(r.event_type, r.value)))
    rows = []
    for rec_id, g in exp.groupby("rec_id"):
        g = g.sort_values("rank")
        u, t0 = g.pseudo_id.iloc[0], g.ts.iloc[0]
        t1 = (pd.Timestamp(t0) + pd.Timedelta(days=horizon_days)).isoformat()
        truth = {}
        for ts, it, gr in ev_by_user.get(u, []):
            if t0 < ts <= t1 and gr > 0:
                truth[it] = max(truth.get(it, 0), gr)
        if not truth:
            continue  # liste sans activité ultérieure : non évaluable
        rl = list(g.item_id.astype(int))
        k = len(rl)
        rels = [truth.get(i, 0) for i in rl]
        hits = [int(x > 0) for x in rels]
        disc = 1 / np.log2(np.arange(2, k + 2))
        gains = np.array([2 ** x - 1 for x in rels], float)
        ideal = np.sort(np.array([2 ** x - 1 for x in truth.values()], float))[::-1][:k]
        idcg = (ideal * disc[:len(ideal)]).sum()
        rows.append({"pseudo_id": u, "arm": g.arm.iloc[0], "cohort": g.cohort.iloc[0], "Prec@K": sum(hits) / k,
                     "Recall@K": sum(hits) / len(truth), "nDCG@K": float((gains * disc).sum() / idcg),
                     "HR@K": float(sum(hits) > 0),
                     "MRR": next((1 / (j + 1) for j, h in enumerate(hits) if h), 0.0)})
    df = pd.DataFrame(rows)
    if _rows is not None:
        _rows.append(df)
    out = {"n_lists": int(exp.rec_id.nunique()), "n_evaluable": len(df), "horizon_days": horizon_days,
           "by_arm": {}, "by_cohort": {}}
    if df.empty:
        return out
    m = ["Prec@K", "Recall@K", "nDCG@K", "HR@K", "MRR"]
    for a, g in df.groupby("arm"):
        out["by_arm"][a] = {**{x: float(g[x].mean()) for x in m}, "n": len(g)}
    for c, g in df.groupby("cohort"):
        out["by_cohort"][c] = {**{x: float(g[x].mean()) for x in m}, "n": len(g)}
    out["overall"] = {x: float(df[x].mean()) for x in m}
    return out


def _list_quality(lists, svc):
    X = svc.store.X
    pop = svc.engine.pop
    n_act = max(svc.snap.n_active_users, 1)
    p_item = np.clip(pop / n_act, 1 / (n_act + 1), 1.0)
    nov = -np.log2(p_item)
    ilds, novs, union = [], [], set()
    for rl in lists:
        rl = [svc.store.idx[i] for i in rl if i in svc.store.idx]
        if len(rl) > 1:
            V = X[rl]
            S = V @ V.T
            ilds.append(float(np.mean(1 - S[np.triu_indices(len(rl), 1)])))
        if rl:
            novs.append(float(np.mean(nov[rl])))
        union.update(rl)
    return {"ILD": float(np.mean(ilds)) if ilds else None, "Novelty": float(np.mean(novs)) if novs else None,
            "Coverage": len(union) / svc.store.n if lists else None, "n_lists": len(lists)}


def beyond_accuracy(source="real"):
    """ILD, Coverage, Novelty et exposition (type, thème, langue) des listes réellement servies, par bras."""
    s = _syn(source)
    svc = service()
    exp = pd.DataFrame(db.q("SELECT rec_id, item_id, arm FROM exposures WHERE is_synthetic=?", (s,)))
    out = {"by_arm": {}, "exposure": {}}
    if exp.empty:
        return out
    for a, g in exp.groupby("arm"):
        lists = [list(x.item_id.astype(int)) for _, x in g.groupby("rec_id")]
        out["by_arm"][a] = _list_quality(lists, svc)
        out["exposure"][a] = _exposure(g.item_id.astype(int).tolist(), svc)
    return out


def _exposure(items, svc):
    st = svc.store
    rows = [st.resources[st.idx[i]] for i in items if i in st.idx]
    tot = max(len(rows), 1)
    res = {}
    for key in ("activity_type", "theme", "lang"):
        c = Counter(r[key] for r in rows)
        res[key] = {k: v / tot for k, v in c.most_common()}
    return res


# ---------------------------------------------------------------------------- A/B test
def _cohen_d(a, b):
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 2 or len(b) < 2:
        return None
    sp = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
    return float((b.mean() - a.mean()) / sp) if sp > 0 else 0.0


def _welch(a, b):
    if len(a) < 2 or len(b) < 2:
        return None, None
    if np.ptp(a) == 0 and np.ptp(b) == 0:
        return (None, None)
    t, p = stats.ttest_ind(b, a, equal_var=False)
    return (None, None) if np.isnan(t) or np.isinf(t) else (float(t), float(p))


def ab_test(source="real"):
    """A = popularité récente (meilleure baseline), B = hybride. Unité = l'étudiant (test t de Welch, d de Cohen)."""
    s = _syn(source)
    users = pd.DataFrame(db.q("SELECT pseudo_id, arm, cohort FROM users WHERE is_synthetic=?", (s,)))
    if users.empty:
        return {"n": {"A": 0, "B": 0}, "metrics": [], "srm_p": None, "by_cohort": [], "why_not_bandit": WHY_NOT_BANDIT,
                "design": "Affectation déterministe HMAC(pseudonyme) ; A = popularité récente W=7 j ; B = hybride + MMR"}
    exp = pd.DataFrame(db.q("SELECT pseudo_id, item_id FROM exposures WHERE is_synthetic=?", (s,)))
    ev = pd.DataFrame(db.q("SELECT pseudo_id, item_id, event_type, value, rec_id FROM events WHERE is_synthetic=?", (s,)))
    per = []
    for u in users.itertuples():
        e = exp[exp.pseudo_id == u.pseudo_id] if not exp.empty else exp
        v = ev[ev.pseudo_id == u.pseudo_id] if not ev.empty else ev
        if e is None or len(e) == 0:
            continue
        exposed = set(e.item_id.astype(int))
        opened_from_rec = set(v[(v.event_type == "open") & v.rec_id.notna()].item_id.astype(int)) if len(v) else set()
        rates = v[v.event_type == "rate"].value.astype(float) if len(v) else pd.Series(dtype=float)
        use = v[v.event_type.isin(["useful", "not_useful"])] if len(v) else v
        opened = set(v[v.event_type == "open"].item_id.astype(int)) if len(v) else set()
        done = set(v[v.event_type.isin(["complete", "quiz_submit"])].item_id.astype(int)) if len(v) else set()
        per.append({"arm": u.arm, "cohort": u.cohort,
                    "CTR": len(opened_from_rec & exposed) / len(exposed),
                    "Note moyenne": float(rates.mean()) if len(rates) else np.nan,
                    "Taux « utile »": float((use.event_type == "useful").mean()) if len(use) else np.nan,
                    "Complétion": len(done & opened) / len(opened) if opened else np.nan})
    df = pd.DataFrame(per)
    n_arm = users.arm.value_counts().to_dict()
    srm = None
    if len(users) >= 10:
        srm = float(stats.chisquare([n_arm.get("A", 0), n_arm.get("B", 0)]).pvalue)
    metrics = []
    by_cohort = []
    if not df.empty:
        for m in AB_METRICS:
            a = df[(df.arm == "A")][m].dropna().values
            b = df[(df.arm == "B")][m].dropna().values
            t, p = _welch(a, b)
            metrics.append({"metric": m, "A_mean": float(a.mean()) if len(a) else None,
                            "B_mean": float(b.mean()) if len(b) else None, "n_A": len(a), "n_B": len(b),
                            "t": t, "p": p, "cohen_d": _cohen_d(a, b), "diff_ic95": _boot_diff(a, b),
                            "mde_d": _mde(len(a), len(b)),
                            "A_values": a.round(4).tolist(), "B_values": b.round(4).tolist()})
            for c in ("TN", "TA"):  # effet du traitement par cohorte : la variante B profite-t-elle autant aux deux ?
                ac = df[(df.arm == "A") & (df.cohort == c)][m].dropna().values
                bc = df[(df.arm == "B") & (df.cohort == c)][m].dropna().values
                by_cohort.append({"metric": m, "cohort": c, "n_A": len(ac), "n_B": len(bc),
                                  "A_mean": float(ac.mean()) if len(ac) else None, "B_mean": float(bc.mean()) if len(bc) else None,
                                  "diff": float(bc.mean() - ac.mean()) if len(ac) and len(bc) else None,
                                  "diff_ic95": _boot_diff(ac, bc)})
        _holm(metrics)
    return {"n": {"A": int(n_arm.get("A", 0)), "B": int(n_arm.get("B", 0))}, "metrics": metrics, "srm_p": srm,
            "by_cohort": by_cohort, "alpha": 0.05, "power": 0.8,
            "design": "Affectation déterministe HMAC(pseudonyme) ; A = popularité récente W=7 j ; B = hybride + MMR",
            "why_not_bandit": WHY_NOT_BANDIT}


WHY_NOT_BANDIT = ("Allocation fixe 50/50 retenue plutôt qu'un bandit : avec 20 à 30 étudiants, une allocation "
                  "adaptative déséquilibrerait les bras et biaiserait l'estimation de l'effet ; l'objectif "
                  "du terrain est de MESURER l'effet, pas de maximiser les clics pendant la collecte.")
AB_METRICS = ["CTR", "Note moyenne", "Taux « utile »", "Complétion"]


def _boot_diff(a, b, n_boot=2000, seed=0):
    """IC bootstrap 95 % de la différence de moyennes B − A (rééchantillonnage indépendant des étudiants)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    if len(a) < 2 or len(b) < 2:
        return None
    rs = np.random.default_rng(seed)
    d = b[rs.integers(0, len(b), (n_boot, len(b)))].mean(1) - a[rs.integers(0, len(a), (n_boot, len(a)))].mean(1)
    return [float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))]


def _mde(n_a, n_b, alpha=0.05, power=0.8):
    """Effet minimal détectable (d de Cohen) pour un test bilatéral à deux échantillons."""
    if n_a < 2 or n_b < 2:
        return None
    return float((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)) * np.sqrt(1 / n_a + 1 / n_b))


def _holm(rows, key="p", out="p_holm"):
    """Correction de Holm sur la famille des métriques testées (même procédure que le notebook)."""
    idx = [i for i, r in enumerate(rows) if r.get(key) is not None]
    order = sorted(idx, key=lambda i: rows[i][key])
    m, run = len(order), 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * rows[i][key]))
        rows[i][out] = run
    for r in rows:
        r.setdefault(out, None)


def _gap_test(vals: dict, n_perm=2000, n_boot=2000, seed=0):
    """Écart TN − TA de moyennes par étudiant : IC bootstrap 95 % et p-value de permutation (bilatérale)."""
    a, b = np.asarray(vals.get("TN", []), float), np.asarray(vals.get("TA", []), float)
    if len(a) < 2 or len(b) < 2:
        return {"gap": None, "ic95": None, "p_perm": None, "n_TN": len(a), "n_TA": len(b)}
    rs = np.random.default_rng(seed)
    gap = float(a.mean() - b.mean())
    boots = a[rs.integers(0, len(a), (n_boot, len(a)))].mean(1) - b[rs.integers(0, len(b), (n_boot, len(b)))].mean(1)
    pool = np.concatenate([a, b])
    perm = np.array([(lambda x: x[:len(a)].mean() - x[len(a):].mean())(rs.permutation(pool)) for _ in range(n_perm)])
    p = float((np.sum(np.abs(perm) >= abs(gap) - 1e-12) + 1) / (n_perm + 1))
    return {"gap": gap, "ic95": [float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))], "p_perm": p,
            "n_TN": len(a), "n_TA": len(b)}


def fairness(source="real"):
    """Equal opportunity (HR@K en ligne) et statistical parity (part de longue traîne exposée) : TN vs TA.
    Unité = l'étudiant (moyenne de ses listes), écarts avec IC bootstrap et test de permutation."""
    s = _syn(source)
    svc = service()
    rows = []
    ranking_online(source, _rows=rows)
    exp = pd.DataFrame(db.q("SELECT e.pseudo_id, e.item_id, u.cohort FROM exposures e JOIN users u USING(pseudo_id) "
                            "WHERE e.is_synthetic=?", (s,)))
    out = {"unit": "étudiant", "equal_opportunity": {}, "longtail": {}, "exposure_by_cohort": {}, "tests": {}}
    df = rows[0] if rows else pd.DataFrame()
    if not df.empty:
        per = df.groupby(["pseudo_id", "cohort"])["HR@K"].mean().reset_index()
        vals = {c: g["HR@K"].tolist() for c, g in per.groupby("cohort")}
        out["equal_opportunity"] = {c: float(np.mean(v)) for c, v in vals.items()}
        out["tests"]["equal_opportunity"] = _gap_test(vals)
    if exp.empty:
        return out
    pop = svc.engine.pop
    thr = np.quantile(pop, 0.8)
    exp["j"] = exp.item_id.astype(int).map(svc.store.idx)
    exp = exp.dropna(subset=["j"])
    exp["lt"] = (pop[exp.j.astype(int).values] < thr) if thr > 0 else True
    per = exp.groupby(["pseudo_id", "cohort"])["lt"].mean().reset_index()
    vals = {c: g["lt"].astype(float).tolist() for c, g in per.groupby("cohort")}
    out["longtail"] = {c: float(np.mean(v)) for c, v in vals.items()}
    out["tests"]["longtail"] = _gap_test(vals)
    out["longtail_threshold"] = "ressources hors des 20 % les plus consultées (popularité de la version servie)"
    for c, g in exp.groupby("cohort"):
        out["exposure_by_cohort"][c] = _exposure(g.item_id.astype(int).tolist(), svc)
    return out


# ---------------------------------------------------------------------------- impact éducatif
def impact(source="real"):
    s = _syn(source)
    svc = service()
    ev = pd.DataFrame(db.q("SELECT e.pseudo_id, e.item_id, e.event_type, e.value, e.dwell_sec, e.rec_id, e.ts, u.cohort "
                           "FROM events e JOIN users u USING(pseudo_id) WHERE e.is_synthetic=? ORDER BY e.id", (s,)))
    snap = svc.snap
    res = {}
    if ev.empty:
        return {"by_cohort": {}, "click_trap": {"users": 0}}
    theme_of = {int(r["id"]): r["theme"] for r in svc.store.resources}
    trap_users = 0
    for c, g in list(ev.groupby("cohort")) + [("Tous", ev)]:
        rec_open = g[(g.event_type == "open") & g.rec_id.notna()]
        rec_items = set(zip(rec_open.pseudo_id, rec_open.item_id))
        done = set(zip(g[g.event_type.isin(["complete", "quiz_submit"])].pseudo_id,
                       g[g.event_type.isin(["complete", "quiz_submit"])].item_id))
        quiz = g[g.event_type == "quiz_submit"]
        prog = []
        for u, qg in quiz.groupby("pseudo_id"):
            if len(qg) >= 2:
                prog.append(float(qg.value.iloc[-1] - qg.value.iloc[0]))
        cons = g[g.event_type == "open"]
        div = cons.assign(theme=cons.item_id.map(lambda i: theme_of.get(int(i)))).groupby("pseudo_id").theme.nunique()
        rates = g[g.event_type == "rate"].value
        use = g[g.event_type.isin(["useful", "not_useful"])]
        dw = g[g.event_type == "close"].dwell_sec.dropna()
        res[c] = {"users": int(g.pseudo_id.nunique()),
                  "completion_recommended": len(rec_items & done) / len(rec_items) if rec_items else None,
                  "quiz_mean": float(quiz.value.mean()) if len(quiz) else None,
                  "quiz_progression": float(np.mean(prog)) if prog else None, "quiz_progression_n": len(prog),
                  "themes_per_user": float(div.mean()) if len(div) else None,
                  "satisfaction": float(rates.mean()) if len(rates) else None,
                  "useful_share": float((use.event_type == "useful").mean()) if len(use) else None,
                  "dwell_median_s": float(dw.median()) if len(dw) else None}
    # Détection du piège du clic (règle du notebook, §5) : clics > P75 de la cohorte ET quiz moyen < 55
    opens = ev[ev.event_type == "open"].groupby("pseudo_id").size()
    qm = ev[ev.event_type == "quiz_submit"].groupby("pseudo_id").value.mean()
    if len(opens):
        p75 = np.percentile(opens.values, 75)
        trap_users = int(sum(1 for u, n in opens.items() if n > p75 and u in qm and qm[u] < 55))
    return {"by_cohort": res, "click_trap": {"users": trap_users, "rule": "clics > P75 et quiz moyen < 55"}}


# ---------------------------------------------------------------------------- API & logs
def api_monitoring():
    svc = service()
    since = iso(now_utc() - timedelta(minutes=60))
    tl = db.q("SELECT substr(ts,1,16) minute, COUNT(*) n, AVG(ms) mean_ms, SUM(status>=500) err FROM request_log "
              "WHERE ts>=? GROUP BY 1 ORDER BY 1", (since,))
    rec = db.q("SELECT ms FROM request_log WHERE path='/recommend/{user_id}' ORDER BY id DESC LIMIT 2000")
    ms = np.array([r["ms"] for r in rec]) if rec else np.array([])
    eng = db.q("SELECT latency_ms FROM rec_requests ORDER BY rowid DESC LIMIT 2000")
    ems = np.array([r["latency_ms"] for r in eng]) if eng else np.array([])
    hist = np.histogram(ms, bins=[0, 2, 5, 10, 20, 50, 100, 200, 1e9])[0].tolist() if len(ms) else []
    endpoints = LATENCY.summary()
    return {"endpoints": endpoints, "timeline": tl, "target_ms": LATENCY_TARGET_MS,
            "recommend": {"n": int(len(ms)), "mean_ms": float(ms.mean()) if len(ms) else None,
                          "p95_ms": float(np.percentile(ms, 95)) if len(ms) else None,
                          "histogram": hist, "bins": ["<2", "2–5", "5–10", "10–20", "20–50", "50–100", "100–200", ">200"]},
            "engine_only": {"mean_ms": float(ems.mean()) if len(ems) else None,
                            "p95_ms": float(np.percentile(ems, 95)) if len(ems) else None},
            "cache": svc.stats, "cache_size": len(svc.cache), "cache_scope": "worker courant",
            "requests_total": LATENCY.db_total, "errors_total": LATENCY.db_err, "offline_inprocess": OFFLINE["latency_inprocess_ms"]}


def logs(source="real", kind="events", limit=50, offset=0, event_type=None):
    s = _syn(source)
    if kind == "exposures":
        rows = db.q("SELECT e.ts, e.rec_id, e.pseudo_id, e.item_id, e.rank, e.score, e.arm, r.model_version, r.lam, "
                    "r.latency_ms, r.cache_hit FROM exposures e JOIN rec_requests r USING(rec_id) WHERE e.is_synthetic=? "
                    "ORDER BY e.id DESC LIMIT ? OFFSET ?", (s, limit, offset))
        total = db.q1("SELECT COUNT(*) n FROM exposures WHERE is_synthetic=?", (s,))["n"]
    elif kind == "requests":
        rows = db.q("SELECT ts, method, path, status, ms FROM request_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset))
        total = db.q1("SELECT COUNT(*) n FROM request_log")["n"]
    else:
        cond, par = ("AND event_type=?", (event_type,)) if event_type else ("", ())
        rows = db.q(f"SELECT e.ts, e.pseudo_id, u.cohort, e.item_id, e.event_type, e.value, e.dwell_sec, e.rec_id, e.rank "
                    f"FROM events e LEFT JOIN users u USING(pseudo_id) WHERE e.is_synthetic=? {cond} "
                    f"ORDER BY e.id DESC LIMIT ? OFFSET ?", (s, *par, limit, offset))
        total = db.q1(f"SELECT COUNT(*) n FROM events WHERE is_synthetic=? {cond}", (s, *par))["n"]
    st = service().store
    for r in rows:
        if "item_id" in r and r["item_id"] in st.idx:
            r["title"] = st.resources[st.idx[r["item_id"]]]["title"]
    return {"rows": rows, "total": total}


def drift(source="real"):
    from .etl import psi
    s = _syn(source)
    cut = (now_utc() - timedelta(days=7)).date().isoformat()
    out = {"window": {"reference": f"< {cut}", "current": f">= {cut}"}, "features": []}
    for feat, col, label in [("dwell_sec", "dwell_sec", "Feature drift : temps de consultation"),
                             ("rating", "rating", "Concept drift : notes explicites"),
                             ("opens", "opens", "Data drift : ouvertures / ressource / jour")]:
        ref = [r["v"] for r in db.q(f"SELECT {col} v FROM fact_interactions WHERE is_synthetic=? AND day<? AND {col} IS NOT NULL", (s, cut))]
        cur = [r["v"] for r in db.q(f"SELECT {col} v FROM fact_interactions WHERE is_synthetic=? AND day>=? AND {col} IS NOT NULL", (s, cut))]
        p = psi(ref, cur)
        ks = stats.ks_2samp(ref, cur) if len(ref) >= 5 and len(cur) >= 5 else None
        status = "données insuffisantes" if p is None else ("stable" if p < 0.10 else ("à surveiller" if p < 0.25 else "alerte"))
        out["features"].append({"indicateur": label, "psi": p, "ks": float(ks.statistic) if ks else None,
                                "p_ks": float(ks.pvalue) if ks else None, "n_ref": len(ref), "n_cur": len(cur), "statut": status})
    # Dérive de la répartition des types consultés (PSI catégoriel)
    svc = service()
    rows = db.q("SELECT item_id, day FROM fact_interactions WHERE is_synthetic=? AND opens>0", (s,))
    types = sorted(set(svc.store.types))
    def dist(rs):
        c = Counter(svc.store.types[svc.store.idx[r["item_id"]]] for r in rs if r["item_id"] in svc.store.idx)
        n = sum(c.values())
        return np.array([c.get(t, 0) / n if n else 0 for t in types]), n
    pr, nr = dist([r for r in rows if r["day"] < cut])
    pc, nc = dist([r for r in rows if r["day"] >= cut])
    cat_psi = float(np.sum((np.clip(pc, 1e-4, 1) - np.clip(pr, 1e-4, 1)) * np.log(np.clip(pc, 1e-4, 1) / np.clip(pr, 1e-4, 1)))) if nr >= 5 and nc >= 5 else None
    out["type_mix"] = {"types": types, "reference": pr.tolist(), "current": pc.tolist(), "psi": cat_psi, "n_ref": nr, "n_cur": nc}
    out["versions"] = db.q("SELECT version, created, trained_on, n_interactions, n_users, drift, active FROM model_versions ORDER BY rowid DESC LIMIT 12")
    for v in out["versions"]:
        v["drift"] = json.loads(v["drift"]) if v["drift"] else None
    out["offline_reference"] = OFFLINE["drift_reference"]
    out["offline_concept"] = OFFLINE["concept_drift"]
    return out


# ---------------------------------------------------------------------------- MMR control center
def demo_profiles(svc):
    """Un profil d'onboarding par thème (sans historique) : sert à illustrer λ quand aucun étudiant n'est inscrit."""
    return [{"pseudo_id": f"demo_{t}", "arm": "B", "onboarding": json.dumps({"themes": [t], "formats": [], "langs": []}),
             "state_version": 0} for t in svc.store.themes]


def mmr_simulation(lam, source="real", k=10):
    svc = service()
    s = _syn(source)
    users = db.q("SELECT * FROM users WHERE is_synthetic=? ORDER BY created_at DESC LIMIT 300", (s,))
    population = "étudiants " + ("simulés" if s else "réels")
    if not users:
        users = demo_profiles(svc)
        population = "profils d'onboarding de démonstration (1 par thème, sans historique)"
    lists, lists_ref, rel_kept = [], [], []
    for u in users:
        u = dict(u, arm="B")
        recs, _ = svc.compute(u, k, lam, arm="B")
        ref, _ = svc.compute(u, k, 1.0, arm="B")
        lists.append([r["item_id"] for r in recs])
        lists_ref.append([r["item_id"] for r in ref])
        rel_kept.append((float(np.mean([r["score"] for r in recs])) if recs else 0.0,
                         float(np.mean([r["score"] for r in ref])) if ref else 0.0))
    q = _list_quality(lists, svc)
    qref = _list_quality(lists_ref, svc)
    overlap = np.mean([len(set(a) & set(b)) / max(len(b), 1) for a, b in zip(lists, lists_ref)]) if lists else None
    sample = None
    if users:
        u = dict(users[0], arm="B")
        recs, _ = svc.compute(u, k, lam, arm="B")
        sample = [{"title": r["resource"]["title"], "type": r["resource"]["type_label"], "theme": r["resource"]["theme_label"],
                   "lang": r["resource"]["lang"], "diversity_pick": r["teacher_view"]["mmr_diversity_pick"]} for r in recs]
    exp = _exposure([i for l in lists for i in l], svc)
    oulad = None
    eng = svc.oulad_engine()
    if eng is not None:
        regs = eng.regs[eng.regs.code_presentation == "2014J"].reg.values[:200]
        ol, olr = [], []
        X = eng.X
        for r in regs:
            a = eng.recommend(int(r), k=k, lam=lam)
            ol.append(a)
        ilds = [float(np.mean(1 - (X[a] @ X[a].T)[np.triu_indices(len(a), 1)])) for a in ol if len(a) > 1]
        oulad = {"n_regs": len(regs), "ILD": float(np.mean(ilds)), "Coverage_items": len(set(np.concatenate(ol)))}
    return {"lambda": lam, "population": population, "n_users": len(users), "live": q, "live_lambda1": qref,
            "overlap_with_lambda1": overlap, "mean_relevance_z": float(np.mean([a for a, _ in rel_kept])) if rel_kept else None,
            "mean_relevance_z_lambda1": float(np.mean([b for _, b in rel_kept])) if rel_kept else None,
            "exposure": exp, "sample": sample, "oulad_replay": oulad,
            "offline_curve": OFFLINE["mmr_sensitivity_test"], "offline_curve_val": OFFLINE["mmr_sensitivity_val"],
            "production_lambda": svc.lam}


# ---------------------------------------------------------------------------- pouls temps réel (S4.1)
def pulse(source="real"):
    """Empreinte légère de l'état des données : le tableau de bord se recharge dès qu'elle change."""
    from datetime import timedelta
    from .feature_store import iso, now_utc
    s = _syn(source)
    ev = db.q1("SELECT COALESCE(MAX(id),0) m, MAX(ts) t FROM events WHERE is_synthetic=?", (s,))
    ex = db.q1("SELECT COALESCE(MAX(id),0) m FROM exposures WHERE is_synthetic=?", (s,))
    et = db.q1("SELECT COUNT(*) n FROM etl_runs")
    nu = db.q1("SELECT COUNT(*) n FROM users WHERE is_synthetic=?", (s,))
    t5 = iso(now_utc() - timedelta(minutes=5))
    t15 = iso(now_utc() - timedelta(minutes=15))
    last5 = db.q1("SELECT COUNT(*) n FROM events WHERE is_synthetic=? AND ts>=?", (s, t5))["n"]
    active = db.q1("SELECT COUNT(DISTINCT pseudo_id) n FROM events WHERE is_synthetic=? AND ts>=?", (s, t15))["n"]
    ver = db.get_setting("active_model_version", "m2sie_v0")
    lam = db.get_setting("lambda", None)
    return {"fingerprint": f"{ev['m']}|{ex['m']}|{et['n']}|{nu['n']}|{ver}|{lam}", "last_event_ts": ev["t"],
            "events_last_5min": last5, "active_users_15min": active, "server_time": iso()}
