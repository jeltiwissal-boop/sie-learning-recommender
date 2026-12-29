"""Agents synthétiques (option §3.2 du cahier des charges) — TOUJOURS marqués is_synthetic=1.

Ils servent à tester la boucle de production (charge, cold-start, A/B, ETL) et à la démonstration.
Leurs résultats sont rapportés séparément des données réelles TN/TA et ne doivent jamais être présentés
comme une participation étudiante. Limites connues : comportements homogènes, biais de position paramétrique,
consultations spontanées du catalogue tirées uniformément parmi les thèmes préférés,
pas de reproduction fidèle du bruit humain (piège du clic simulé de façon simpliste).
"""
import json
import math
import secrets
from datetime import timedelta

import numpy as np

from . import db
from .engine import service
from .feature_store import iso, now_utc
from .monitoring import log_event
from .security import ab_arm, hash_password


def run_simulation(n_users=24, days=10, seed=7):
    rs = np.random.default_rng(seed)
    svc = service()
    st = svc.store
    themes = list(st.themes)
    created = 0
    n_events = 0
    start = now_utc() - timedelta(days=days)
    for u in range(n_users):
        pid = f"sim_{secrets.token_hex(6)}"
        prefs = list(rs.choice(themes, size=2, replace=False))
        skill = float(rs.uniform(35, 85))
        cohort = "TN" if rs.random() < 0.55 else "TA"
        h, salt = hash_password(secrets.token_hex(8))
        ob = {"themes": prefs, "formats": list(rs.choice(["cours", "documents", "liens", "fiches", "quiz"], 2, replace=False)),
              "langs": ["fr"] + (["en"] if rs.random() < 0.7 else []) + (["ar"] if rs.random() < 0.25 else []), "level": "intermédiaire"}
        t_user = start + timedelta(hours=float(rs.uniform(0, 24)))
        with db.tx() as c:
            c.execute("INSERT INTO users(pseudo_id,alias,pwd_hash,pwd_salt,cohort,arm,consent_version,consent_ts,onboarding,"
                      "is_synthetic,created_at,state_version) VALUES (?,?,?,?,?,?,?,?,?,1,?,0)",
                      (pid, f"Agent-{u + 1:02d}", h, salt, cohort, ab_arm(pid), "1.0", iso(t_user), json.dumps(ob), iso(t_user)))
        created += 1
        for d in range(days):
            if rs.random() < 0.35:
                continue
            t = start + timedelta(days=d, hours=float(rs.uniform(8, 22)))
            user = db.q1("SELECT * FROM users WHERE pseudo_id=?", (pid,))
            res = svc.recommend(user, k=10, log=True, is_synthetic=1, ts=iso(t))
            evs = []
            for r in res["recommendations"]:
                it = r["resource"]
                aff = 1.0 if it["theme"] in prefs else 0.3
                p_open = 0.55 * aff / (r["rank"] ** 0.7)
                if rs.random() > p_open:
                    continue
                t = t + timedelta(minutes=float(rs.uniform(1, 6)))
                evs.append((pid, r["item_id"], "open", None, None, res["rec_id"], r["rank"], iso(t)))
                dwell = float(np.clip(rs.lognormal(math.log(60 * it["duration_min"] * 0.4), 0.6), 15, 5400))
                t = t + timedelta(seconds=dwell)
                evs.append((pid, r["item_id"], "close", None, dwell, res["rec_id"], r["rank"], iso(t)))
                if it["activity_type"] == "quiz":
                    sc = float(np.clip(rs.normal(skill + 4 * d * aff, 15), 0, 100))
                    sc = round(sc / 25) * 25
                    evs.append((pid, r["item_id"], "quiz_submit", sc, None, res["rec_id"], r["rank"], iso(t)))
                elif rs.random() < 0.45 * aff + 0.1:
                    evs.append((pid, r["item_id"], "complete", None, None, res["rec_id"], r["rank"], iso(t)))
                if rs.random() < 0.6:
                    note = int(np.clip(round(rs.normal(2.6 + 1.6 * aff, 0.8)), 1, 5))
                    evs.append((pid, r["item_id"], "rate", note, None, res["rec_id"], r["rank"], iso(t)))
                if rs.random() < 0.4:
                    evs.append((pid, r["item_id"], "useful" if rs.random() < 0.35 + 0.5 * aff else "not_useful",
                                None, None, res["rec_id"], r["rank"], iso(t)))
            # Parcours libre du catalogue (rec_id NULL) : consultations spontanées, sans lien avec la liste servie
            if rs.random() < 0.5:
                seen = {e[1] for e in evs}
                pool = [j for j in range(st.n) if st.theme_arr[j] in prefs and int(st.ids[j]) not in seen]
                for j in rs.choice(pool, size=min(len(pool), int(rs.integers(1, 3))), replace=False) if pool else []:
                    t = t + timedelta(minutes=float(rs.uniform(2, 20)))
                    evs.append((pid, int(st.ids[j]), "open", None, None, None, None, iso(t)))
                    if rs.random() < 0.5:
                        evs.append((pid, int(st.ids[j]), "complete", None, None, None, None, iso(t)))
            with db.tx() as c:
                c.executemany("INSERT INTO events(pseudo_id,item_id,event_type,value,dwell_sec,rec_id,rank,ts,is_synthetic) "
                              "VALUES (?,?,?,?,?,?,?,?,1)", evs)
                c.execute("UPDATE users SET state_version=state_version+1 WHERE pseudo_id=?", (pid,))
            n_events += len(evs)
            svc.invalidate(pid)
    log_event("simulation", users=created, events=n_events, days=days)
    return {"status": "ok", "synthetic_users": created, "synthetic_events": n_events,
            "warning": "Données SIMULÉES (is_synthetic=1) — rapportées séparément, jamais comptées comme participation réelle."}


def purge():
    n = 0
    with db.tx() as c:
        for t in ("events", "exposures", "rec_requests", "fact_interactions", "users"):
            n += c.execute(f"DELETE FROM {t} WHERE is_synthetic=1" if t != "rec_requests" else
                           "DELETE FROM rec_requests WHERE is_synthetic=1").rowcount
    service().invalidate()
    log_event("simulation_purged", rows=n)
    return {"status": "purged", "rows_deleted": n}
