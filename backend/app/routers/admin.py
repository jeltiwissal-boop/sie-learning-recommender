"""Centre de pilotage : métriques, MMR, A/B, monitoring, logs, ETL, dérive, versions, simulation."""
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import analytics, db
from ..config import MODEL_CFG, OFFLINE, oulad_available
from ..deps import admin
from ..engine import service
from ..etl import activate_version, run_etl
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
