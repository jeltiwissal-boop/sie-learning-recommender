"""Pipeline ETL : extraction des interactions -> entrepôt analytique -> réentraînement -> nouvelle version.

Le « réentraînement » met à jour exactement les composantes apprises du moteur hybride retenu par le notebook
(η = 0, w_NCF = 0) : popularité du cours, popularité récente (fenêtre W = 7 j), seuils du piège du clic (P75 des
clics par utilisateur, P95 par ressource). Les poids, λ et h validés hors ligne restent figés (aucun réglage
sur les données terrain, pour ne pas contaminer l'A/B test).
"""
import json
import threading
import time
from datetime import timedelta

import numpy as np

from . import db
from .config import DATA_DIR, ETL_INCLUDE_SYNTHETIC, ETL_INTERVAL_MIN, MODEL_CFG
from .feature_store import iso, now_utc, write_snapshot
from .monitoring import log_event

_lock = threading.Lock()


def psi(ref, cur, bins=10):
    """Population Stability Index (fonction compute_psi du notebook, §12.2)."""
    ref = np.asarray(ref, float)
    cur = np.asarray(cur, float)
    if len(ref) < 5 or len(cur) < 5:
        return None
    qs = np.unique(np.percentile(ref, np.linspace(0, 100, bins + 1)))
    if len(qs) < 3:
        return 0.0
    qs[0], qs[-1] = -np.inf, np.inf
    p_ref = np.clip(np.histogram(ref, bins=qs)[0] / len(ref), 1e-4, 1.0)
    p_cur = np.clip(np.histogram(cur, bins=qs)[0] / len(cur), 1e-4, 1.0)
    return float(np.sum((p_cur - p_ref) * np.log(p_cur / p_ref)))


def _transform():
    """Reconstruit fact_interactions et agg_daily à partir des événements (idempotent)."""
    with db.tx() as c:
        c.execute("DELETE FROM fact_interactions")
        c.execute("""
        INSERT INTO fact_interactions
        SELECT e.pseudo_id, e.item_id, substr(e.ts,1,10) AS day, u.cohort, u.arm,
          SUM(e.event_type='open'), SUM(CASE WHEN e.event_type='close' THEN COALESCE(e.dwell_sec,0) ELSE 0 END),
          MAX(e.event_type IN ('complete','quiz_submit')), MAX(CASE WHEN e.event_type='rate' THEN e.value END),
          MAX(e.event_type='useful'), MAX(e.event_type='not_useful'),
          MAX(CASE WHEN e.event_type='quiz_submit' THEN e.value END), e.is_synthetic
        FROM events e JOIN users u ON u.pseudo_id = e.pseudo_id
        GROUP BY e.pseudo_id, e.item_id, substr(e.ts,1,10)""")
        n = c.execute("SELECT COUNT(*) FROM fact_interactions").fetchone()[0]
        c.execute("DELETE FROM agg_daily")
        c.execute("""
        INSERT INTO agg_daily
        SELECT substr(e.ts,1,10), COALESCE(u.cohort,'?'), e.is_synthetic, COUNT(DISTINCT e.pseudo_id), COUNT(*),
               SUM(e.event_type='open'), AVG(CASE WHEN e.event_type='rate' THEN e.value END),
               SUM(CASE WHEN e.event_type='close' THEN COALESCE(e.dwell_sec,0) ELSE 0 END)
        FROM events e JOIN users u ON u.pseudo_id = e.pseudo_id
        GROUP BY 1,2,3""")
    return n


def _features(store, include_synthetic, until_day=None, now=None):
    """Composantes apprises du moteur. `until_day` / `now` : apprentissage restreint aux jours < until_day
    (backtest temporel de validation, cf. validation.py)."""
    syn = "" if include_synthetic else "AND is_synthetic=0"
    cut = "AND day < ?" if until_day else ""
    rows = db.q(f"SELECT pseudo_id, item_id, day, opens FROM fact_interactions WHERE (opens>0 OR completed=1) {syn} {cut}",
                (until_day,) if until_day else ())
    n = store.n
    pop_course = np.zeros(n)
    pop_recent = np.zeros(n)
    users_item = {}
    recent_cut = ((now or now_utc()) - timedelta(days=MODEL_CFG["W_pop_recent"])).date().isoformat()
    user_opens = {}
    item_opens = {}
    for r in rows:
        j = store.idx.get(int(r["item_id"]))
        if j is None:
            continue
        users_item.setdefault(j, set()).add(r["pseudo_id"])
        if r["day"] >= recent_cut:
            users_item.setdefault(("rec", j), set()).add(r["pseudo_id"])
        user_opens[r["pseudo_id"]] = user_opens.get(r["pseudo_id"], 0) + (r["opens"] or 0)
        item_opens[(r["pseudo_id"], j)] = item_opens.get((r["pseudo_id"], j), 0) + (r["opens"] or 0)
    for key, s in users_item.items():
        if isinstance(key, tuple):
            pop_recent[key[1]] = len(s)
        else:
            pop_course[key] = len(s)
    p75 = float(np.percentile(list(user_opens.values()), 75)) if user_opens else float("inf")
    p95 = float(np.percentile(list(item_opens.values()), 95)) if item_opens else 10.0
    return pop_course, pop_recent, p75, max(p95, 1.0), len(user_opens), len(rows)


def _drift_report(include_synthetic):
    """Dérive entre la fenêtre de référence (antérieure à 7 j) et la fenêtre courante (7 derniers jours)."""
    syn = "" if include_synthetic else "AND is_synthetic=0"
    cut = (now_utc() - timedelta(days=7)).date().isoformat()
    rep = {}
    for feat, col in [("dwell_sec", "dwell_sec"), ("rating", "rating"), ("opens", "opens")]:
        ref = [r["v"] for r in db.q(f"SELECT {col} v FROM fact_interactions WHERE day<? AND {col} IS NOT NULL {syn}", (cut,))]
        cur = [r["v"] for r in db.q(f"SELECT {col} v FROM fact_interactions WHERE day>=? AND {col} IS NOT NULL {syn}", (cut,))]
        rep[feat] = {"psi": psi(ref, cur), "n_ref": len(ref), "n_cur": len(cur)}
    return rep


def run_etl(trigger="manual", include_synthetic=None):
    from .engine import service

    include_synthetic = ETL_INCLUDE_SYNTHETIC if include_synthetic is None else include_synthetic
    if not _lock.acquire(blocking=False):
        return {"status": "busy"}
    t0 = time.perf_counter()
    started = iso()
    try:
        wm = int(db.get_setting("etl_watermark", 0))
        max_id = db.q1("SELECT COALESCE(MAX(id),0) m FROM events")["m"]
        extracted = max_id - wm
        loaded = _transform()
        svc = service()
        pop_c, pop_r, p75, p95, n_users, n_rows = _features(svc.store, include_synthetic)
        prev = db.get_setting("active_model_version", "m2sie_v0")
        n_ver = db.q1("SELECT COUNT(*) n FROM model_versions")["n"] + 1
        version = f"m2sie_v{n_ver}"
        drift = _drift_report(include_synthetic)
        from .validation import backtest

        def learn(until_day, now):
            pc, pr, a75, a95, _, _ = _features(svc.store, include_synthetic, until_day=until_day, now=now)
            return {"pop_course": pc.tolist(), "pop_recent": pr.tolist(), "p75_user_opens": a75, "p95_item_opens": a95}
        val = backtest(svc.store, include_synthetic, prev, learn)
        promote = val["promote"]
        snap = {"version": version, "created": iso(), "parent": prev,
                "trained_on": "réel + simulé" if include_synthetic else "réel (TN/TA)",
                "pop_course": pop_c.tolist(), "pop_recent": pop_r.tolist(), "item_ids": svc.store.ids.tolist(),
                "p75_user_opens": p75, "p95_item_opens": p95, "n_active_users": n_users,
                "feature_store_version": svc.store.version, "catalog_version": svc.store.catalog_version,
                "frozen_hyperparameters": {k: MODEL_CFG[k] for k in ("weights", "lambda", "h_cbf", "W_pop_recent", "eta", "n_cand")}}
        snap["validation"] = val
        path = write_snapshot(snap)
        with db.tx() as c:
            if promote:
                c.execute("UPDATE model_versions SET active=0")
            c.execute("INSERT INTO model_versions(version,created,parent,trained_on,n_interactions,n_users,snapshot_path,"
                      "config,drift,active,validation,snapshot_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                      (version, snap["created"], prev, snap["trained_on"], n_rows, n_users, path,
                       json.dumps(snap["frozen_hyperparameters"]), json.dumps(drift), int(promote), json.dumps(val),
                       json.dumps(snap, ensure_ascii=False)))
        if promote:
            db.set_setting("active_model_version", version)
        db.set_setting("etl_watermark", max_id)
        svc.reload()
        ms = (time.perf_counter() - t0) * 1000
        with db.tx() as c:
            c.execute("INSERT INTO etl_runs(started,finished,status,trigger,rows_extracted,rows_loaded,model_version,duration_ms,note) VALUES (?,?,?,?,?,?,?,?,?)",
                      (started, iso(), "success", trigger, extracted, loaded, version, ms,
                       f"{snap['trained_on']} · validation : {val['decision']}"))
        log_event("etl_run", version=version, extracted=extracted, loaded=loaded, ms=round(ms, 1), trigger=trigger,
                  validation=val["decision"], promoted=promote)
        return {"status": "success", "model_version": version, "promoted": promote, "active": svc.model_version,
                "validation": val, "rows_extracted": extracted, "rows_loaded": loaded,
                "duration_ms": ms, "trained_on": snap["trained_on"], "n_active_users": n_users}
    except Exception as e:
        with db.tx() as c:
            c.execute("INSERT INTO etl_runs(started,finished,status,trigger,note) VALUES (?,?,?,?,?)",
                      (started, iso(), "failed", trigger, str(e)[:300]))
        log_event("etl_error", error=str(e))
        raise
    finally:
        _lock.release()


def activate_version(version):
    from .engine import service
    if not db.q1("SELECT version FROM model_versions WHERE version=?", (version,)):
        raise KeyError(version)
    with db.tx() as c:
        c.execute("UPDATE model_versions SET active = (version = ?)", (version,))
    db.set_setting("active_model_version", version)
    service().reload()
    log_event("model_activated", version=version)


_sched_lock_file = None


def _acquire_sched_lock():
    """Verrou fichier non bloquant (POSIX et Windows) pour n'avoir qu'un scheduler ETL."""
    global _sched_lock_file
    lock_path = DATA_DIR / ".etl_scheduler.lock"
    _sched_lock_file = open(lock_path, "a+")
    try:
        import fcntl
        fcntl.flock(_sched_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except ImportError:
        pass
    except BlockingIOError:
        return False
    try:
        import msvcrt
        _sched_lock_file.seek(0)
        if lock_path.stat().st_size == 0:
            _sched_lock_file.write("0")
            _sched_lock_file.flush()
            _sched_lock_file.seek(0)
        msvcrt.locking(_sched_lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        return True
    except (ImportError, OSError):
        return False


def scheduler():
    """ETL planifié : un seul worker le porte (verrou fichier), même avec uvicorn --workers N."""
    if ETL_INTERVAL_MIN <= 0:  # 0 = ETL planifié désactivé (tests, exécution manuelle)
        return
    if not _acquire_sched_lock():
        return  # un autre worker est déjà planificateur
    def loop():
        while True:
            time.sleep(ETL_INTERVAL_MIN * 60)
            try:
                run_etl("scheduled")
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()
