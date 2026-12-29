"""Centre de pilotage : métriques, MMR, A/B, monitoring, logs, ETL, dérive, versions, simulation."""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import analytics, db
from ..config import MODEL_CFG, OFFLINE, oulad_available
from ..deps import admin
from ..engine import service
from ..etl import activate_version, run_etl
from ..feature_store import TYPE_FR, load_catalog, save_catalog
from ..monitoring import log_event

router = APIRouter(prefix="/admin", dependencies=[Depends(admin)])
SRC = Query("real", pattern="^(real|synthetic)$")


@router.get("/metrics")
def metrics(source: str = SRC):
    """Synthèse unique exigée par le cahier des charges (S3.1)."""
    return {"overview": analytics.overview(source), "ranking_online": analytics.ranking_online(source),
            "beyond_accuracy": analytics.beyond_accuracy(source), "ab_test": analytics.ab_test(source),
            "api": analytics.api_monitoring(), "offline": {"test_results": OFFLINE["test_results"]}}


@router.get("/overview")
def overview(source: str = SRC):
    return analytics.overview(source)


@router.get("/performance")
def performance(source: str = SRC):
    return {"offline": {k: OFFLINE[k] for k in ("test_results", "paired_tests", "ablation", "cold_start_user",
                                                 "cold_start_item", "tuning", "protocol", "eda")},
            "online": analytics.ranking_online(source), "beyond": analytics.beyond_accuracy(source),
            "config": MODEL_CFG}


@router.get("/mmr")
def mmr(lam: float = Query(0.7, ge=0, le=1), source: str = SRC):
    return analytics.mmr_simulation(lam, source)


class Lam(BaseModel):
    lam: float = Field(ge=0, le=1)


@router.post("/mmr/apply")
def mmr_apply(body: Lam):
    db.set_setting("lambda", body.lam)
    service().reload()
    log_event("lambda_changed", lam=body.lam)
    return {"production_lambda": service().lam}


@router.get("/impact")
def impact(source: str = SRC):
    return {"impact": analytics.impact(source), "fairness": analytics.fairness(source),
            "offline_fairness": OFFLINE["fairness"], "offline_exposure": OFFLINE["exposure_by_type"]}


@router.get("/pulse")
def pulse(source: str = SRC):
    return analytics.pulse(source)


@router.get("/abtest")
def abtest(source: str = SRC):
    return analytics.ab_test(source)


@router.get("/api")
def api():
    return analytics.api_monitoring()


@router.get("/logs")
def logs(source: str = SRC, kind: str = Query("events", pattern="^(events|exposures|requests)$"),
         limit: int = Query(50, le=500), offset: int = 0, event_type: str | None = None):
    return analytics.logs(source, kind, limit, offset, event_type)


@router.get("/etl")
def etl_status():
    return {"runs": db.q("SELECT * FROM etl_runs ORDER BY id DESC LIMIT 30"),
            "versions": [{**v, "validation": json.loads(v["validation"]) if v.get("validation") else None}
                         for v in db.q("SELECT version, created, parent, trained_on, n_interactions, n_users, active, validation "
                                       "FROM model_versions ORDER BY rowid DESC")],
            "active": service().model_version, "watermark": db.get_setting("etl_watermark", 0),
            "warehouse": {"fact_interactions": db.q1("SELECT COUNT(*) n FROM fact_interactions")["n"],
                          "agg_daily": db.q1("SELECT COUNT(*) n FROM agg_daily")["n"],
                          "events": db.q1("SELECT COUNT(*) n FROM events")["n"]},
            "oulad_artifacts": oulad_available()}


class EtlRun(BaseModel):
    include_synthetic: bool = False


@router.post("/etl/run")
def etl_run(body: EtlRun):
    return run_etl("manual", include_synthetic=body.include_synthetic)


class Version(BaseModel):
    version: str


@router.post("/model/activate")
def model_activate(body: Version):
    try:
        activate_version(body.version)
    except KeyError:
        raise HTTPException(404, "Version inconnue")
    return {"active": service().model_version}


@router.get("/drift")
def drift(source: str = SRC):
    return analytics.drift(source)


@router.get("/offline")
def offline():
    return OFFLINE


class Sim(BaseModel):
    n_users: int = Field(24, ge=2, le=200)
    days: int = Field(10, ge=1, le=30)
    seed: int = 7


@router.post("/simulate")
def simulate(body: Sim):
    from ..simulate import run_simulation
    return run_simulation(body.n_users, body.days, body.seed)


@router.delete("/simulate")
def purge_simulation():
    from ..simulate import purge
    return purge()


# ---------------------------------------------------------------------------- gestion (espace administrateur simplifié)
# Comptes : l'administrateur voit l'identifiant choisi seulement si l'étudiant l'a accepté (notice 2.0) ; jamais
# d'empreinte ni de mot de passe.
@router.get("/students")
def students(source: str = SRC):
    rows = db.q("SELECT u.pseudo_id, u.alias, u.display_name, u.cohort, u.created_at, u.consent_version, u.consent_ts, "
                "u.onboarding IS NOT NULL AS onboarded, "
                "(SELECT COUNT(DISTINCT item_id) FROM events e WHERE e.pseudo_id=u.pseudo_id AND e.event_type='open') AS consulted, "
                "(SELECT MAX(ts) FROM events e WHERE e.pseudo_id=u.pseudo_id) AS last_activity "
                "FROM users u WHERE u.is_synthetic=? ORDER BY u.created_at DESC", (1 if source == "synthetic" else 0,))
    for r in rows:
        r["onboarded"] = bool(r["onboarded"])
    return {"students": rows, "total": len(rows)}


@router.get("/privacy")
def privacy():
    from .student import POLICY_VERSION
    consents = db.q("SELECT consent_version AS version, COUNT(*) n FROM users WHERE is_synthetic=0 GROUP BY 1 ORDER BY 1")
    return {"policy_version": POLICY_VERSION, "consents": consents,
            "outdated_consents": sum(c["n"] for c in consents if c["version"] != POLICY_VERSION),
            "erasures": db.q("SELECT ts, scope, rows_deleted FROM erasure_log ORDER BY id DESC LIMIT 200")}


RES_TYPES = ("oucontent", "resource", "subpage", "url")  # les mini-quiz existants sont modifiables, pas créables ici


class ResourceIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field("", max_length=1000)
    theme: str
    activity_type: str
    lang: str = Field(pattern="^(fr|en|ar)$")
    week: int = Field(ge=1, le=20)
    duration_min: int = Field(ge=1, le=600)
    url: str | None = Field(None, max_length=500)
    content: str | None = Field(None, max_length=20000)
    source: str | None = Field(None, max_length=120)


def _catalog():
    return load_catalog()


def _check(body: ResourceIn, cat, current_type=None):
    if body.theme not in cat["themes"]:
        raise HTTPException(422, "Thème inconnu")
    if body.activity_type not in RES_TYPES and body.activity_type != current_type:
        raise HTTPException(422, "Type de ressource non pris en charge")
    if body.url and not body.url.startswith(("https://", "http://")):
        raise HTTPException(422, "L'adresse doit commencer par http:// ou https://")
    if body.activity_type != "quiz" and not (body.url or body.content):
        raise HTTPException(422, "Indiquez une adresse ou un contenu")


def _save(cat, action, item_id):
    save_catalog(cat)
    service().reload()
    log_event("catalog_" + action, item=item_id, catalog_size=service().store.n)
    return service().store


def _fields(body: ResourceIn):
    d = body.model_dump()
    d["url"] = d["url"] or None
    d["content"] = d["content"] or None
    d["format"] = TYPE_FR.get(body.activity_type, body.activity_type)
    return d


@router.get("/resources")
def list_resources():
    cat = _catalog()
    used = {r["item_id"]: r["n"] for r in db.q("SELECT item_id, COUNT(DISTINCT pseudo_id) n FROM events "
                                               "WHERE event_type='open' AND is_synthetic=0 GROUP BY 1")}
    res = [{k: v for k, v in r.items() if k != "quiz"} | {"n_questions": len(r.get("quiz") or []),
                                                          "students": used.get(r["id"], 0)}
           for r in sorted(cat["resources"], key=lambda r: r["id"])]
    return {"resources": res, "themes": cat["themes"], "types": {t: TYPE_FR[t] for t in RES_TYPES},
            "catalog_version": service().store.catalog_version}


@router.get("/feedback")
def feedback(source: str = SRC):
    """Feedback et qualité des ressources — lecture seule (base ouverte en mode=ro)."""
    from ..feedback_report import feedback_by_resource
    cat = _catalog()
    titles = {int(r["id"]): {"title": r.get("title"), "format": TYPE_FR.get(r.get("activity_type"), r.get("activity_type"))}
              for r in cat["resources"]}
    rows = feedback_by_resource(source == "synthetic", titles)
    return {"resources": rows, "with_feedback": len(rows),
            "without_feedback": max(len(titles) - sum(r["in_catalog"] for r in rows), 0),
            "feedback_total": sum(r["feedback_total"] for r in rows)}


@router.post("/resources")
def create_resource(body: ResourceIn):
    cat = _catalog()
    _check(body, cat)
    new_id = max(int(r["id"]) for r in cat["resources"]) + 1
    cat["resources"].append({"id": new_id, **_fields(body), "level": None, "quiz": None})
    _save(cat, "create", new_id)
    return {"id": new_id}


@router.put("/resources/{item_id}")
def update_resource(item_id: int, body: ResourceIn):
    cat = _catalog()
    r = next((r for r in cat["resources"] if int(r["id"]) == item_id), None)
    if r is None:
        raise HTTPException(404, "Ressource inconnue")
    _check(body, cat, current_type=r["activity_type"])
    if r["activity_type"] == "quiz" and body.activity_type != "quiz":
        raise HTTPException(422, "Le type d'un mini-quiz ne peut pas être changé")
    r.update(_fields(body))  # les questions d'un mini-quiz sont conservées
    _save(cat, "update", item_id)
    return {"id": item_id}


@router.delete("/resources/{item_id}")
def delete_resource(item_id: int):
    cat = _catalog()
    if not any(int(r["id"]) == item_id for r in cat["resources"]):
        raise HTTPException(404, "Ressource inconnue")
    if len(cat["resources"]) <= 10:
        raise HTTPException(422, "Le catalogue doit garder au moins 10 ressources")
    cat["resources"] = [r for r in cat["resources"] if int(r["id"]) != item_id]
    _save(cat, "delete", item_id)
    return {"deleted": item_id}
