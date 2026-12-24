"""Points d'accès imposés par le cahier des charges : /recommend, /feedback, /health, /resources."""
import time

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import db
from ..config import MODEL_CFG, OFFLINE, oulad_available
from ..deps import any_role, current_user
from ..engine import service
from ..feature_store import iso
from ..monitoring import LATENCY, log_event

router = APIRouter()
STARTED = time.time()
EVENT_TYPES = {"open", "close", "complete", "rate", "useful", "not_useful"}


@router.get("/health")
def health():
    svc = service()
    lat = LATENCY.summary(last_n=3000).get("/recommend/{user_id}", {})
    return {"status": "ok", "uptime_s": round(time.time() - STARTED, 1), "model_version": svc.model_version,
            "feature_store_version": svc.store.version, "catalog_version": svc.store.catalog_version,
            "catalog_size": svc.store.n, "lambda": svc.lam, "weights": MODEL_CFG["weights"], "eta": MODEL_CFG["eta"],
            "offline_model": MODEL_CFG["feature_store_version"], "oulad_artifacts": "present" if oulad_available() else "missing",
            "db": "ok" if db.q1("SELECT 1 x") else "error", "recommend_p95_ms": lat.get("p95_ms"),
            "time_utc": iso()}


@router.get("/resources")
def resources(theme: str | None = None, type: str | None = None, lang: str | None = None, q: str | None = None):
    st = service().store
    out = []
    for j, r in enumerate(st.resources):
        if theme and r["theme"] != theme or type and r["activity_type"] != type or lang and r["lang"] != lang:
            continue
        if q and q.lower() not in (r["title"] + " " + r["description"]).lower():
            continue
        out.append(st.public(j))
    return {"catalog_version": st.catalog_version, "course": st.course, "themes": st.themes, "count": len(out), "resources": out}


@router.get("/resources/{item_id}")
def resource(item_id: int):
    st = service().store
    if item_id not in st.idx:
        raise HTTPException(404, "Ressource inconnue")
    return st.public(st.idx[item_id], with_content=True)


@router.get("/recommend/{user_id}")
def recommend(user_id: str, k: int = Query(10, ge=1, le=30), lam: float | None = Query(None, ge=0, le=1),
              cold: bool = False, auth=Depends(any_role)):
    svc = service()
    if user_id.startswith("oulad-"):
        eng = svc.oulad_engine()
        if eng is None:
            raise HTTPException(503, "Artefacts OULAD absents : exécuter ml/build_artifacts.py (voir README)")
        reg = int(user_id.split("-", 1)[1])
        if not 0 <= reg < len(eng.regs):
            raise HTTPException(404, "Inscription OULAD inconnue")
        t0 = time.perf_counter()
        recs = eng.recommend(reg, k=k, lam=lam, cold_user=cold, explain=True)
        return {"user_id": user_id, "source": "OULAD (moteur exporté du notebook)", "lambda": lam if lam is not None else eng.cfg["lambda"],
                "latency_ms": (time.perf_counter() - t0) * 1000, "recommendations": recs}
    if auth["role"] != "admin" and auth["sub"] != user_id:
        raise HTTPException(403, "Accès limité à ses propres recommandations")
    user = db.q1("SELECT * FROM users WHERE pseudo_id=?", (user_id,))
    if not user:
        raise HTTPException(404, "Utilisateur inconnu")
    if not user["onboarding"]:
        raise HTTPException(409, "Questionnaire d'onboarding à compléter")
    res = svc.recommend(user, k=k, lam=lam, log=auth["role"] == "student")  # appels admin (tests de charge, inspection) : jamais journalisés comme expositions
    log_event("recommend", user=user_id, rec_id=res["rec_id"], arm=res["arm"], n=len(res["recommendations"]),
              ms=round(res["latency_ms"], 3), cache=res["cache_hit"], version=res["model_version"])
    return res


class Feedback(BaseModel):
    item_id: int
    event_type: str
    value: float | None = Field(None, description="note 1–5 pour event_type=rate")
    dwell_sec: float | None = Field(None, ge=0, le=6 * 3600)
    rec_id: str | None = None
    rank: int | None = None


@router.post("/feedback")
def feedback(fb: Feedback, user=Depends(current_user)):
    svc = service()
    if fb.event_type not in EVENT_TYPES:
        raise HTTPException(422, f"event_type ∈ {sorted(EVENT_TYPES)}")
    if fb.item_id not in svc.store.idx:
        raise HTTPException(404, "Ressource inconnue")
    if fb.event_type == "rate" and (fb.value is None or not 1 <= fb.value <= 5):
        raise HTTPException(422, "La note doit être comprise entre 1 et 5")
    ts = iso()
    with db.tx() as c:
        c.execute("INSERT INTO events(pseudo_id,item_id,event_type,value,dwell_sec,rec_id,rank,ts,is_synthetic) VALUES (?,?,?,?,?,?,?,?,?)",
                  (user["pseudo_id"], fb.item_id, fb.event_type, fb.value, fb.dwell_sec, fb.rec_id, fb.rank, ts, user["is_synthetic"]))
        if fb.event_type != "close":
            c.execute("UPDATE users SET state_version=state_version+1 WHERE pseudo_id=?", (user["pseudo_id"],))
    svc.invalidate(user["pseudo_id"])
    log_event("feedback", user=user["pseudo_id"], item=fb.item_id, type=fb.event_type, value=fb.value,
              dwell=fb.dwell_sec, rec_id=fb.rec_id)
    return {"status": "recorded", "ts": ts}


@router.get("/model/card")
def model_card():
    return {"config": MODEL_CFG, "offline": OFFLINE, "serving": {"model_version": service().model_version,
            "feature_store": service().store.version, "lambda": service().lam}}
