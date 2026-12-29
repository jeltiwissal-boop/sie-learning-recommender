"""Learnify (projet Organic Intelligence) — API FastAPI (S3) : recommandation hybride éducative M2 SIE."""
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .config import EPHEMERAL, FRONTEND_DIR, ADMIN_PASSWORD
from .engine import service
from .etl import scheduler
from .monitoring import LATENCY, log_event
from .routers import admin, backup, core, student

@asynccontextmanager
async def lifespan(_app):
    startup()
    yield


app = FastAPI(lifespan=lifespan, title="Learnify — API de recommandation éducative (M2 SIE)",
              version="1.0.0", description="M2 SIE · ENS Meknès · Piste 5 (hybride causal désactivé η=0, MMR λ=0,7)")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def timing(request: Request, call_next):
    t0 = time.perf_counter()
    try:
        response = await call_next(request)
        status = response.status_code
    except Exception as e:  # pragma: no cover
        log_event("error", path=request.url.path, error=str(e))
        response = JSONResponse({"detail": "Erreur interne"}, status_code=500)
        status = 500
    ms = (time.perf_counter() - t0) * 1000
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    if path and not path.startswith(("/static", "/assets")) and path != "/{full_path:path}":
        LATENCY.record(path, request.method, status, ms)
    response.headers["X-Response-Time-ms"] = f"{ms:.2f}"
    return response


for r in (core.router, student.router, admin.router, backup.router):
    app.include_router(r)
    app.include_router(r, prefix="/api", include_in_schema=False)


def startup():
    db.init_db()
    service()
    scheduler()
    if EPHEMERAL:
        print(f"[organic] Secrets absents de .env, générés localement (développement uniquement) : {', '.join(EPHEMERAL)}")
        if any(e.startswith("ADMIN_PASSWORD") for e in EPHEMERAL):
            print("[organic] Mot de passe administrateur : voir data/.admin_password (définir ADMIN_PASSWORD en production)")
    log_event("startup", model_version=service().model_version)


app.mount("/assets", StaticFiles(directory=FRONTEND_DIR), name="assets")


NO_CACHE = {"Cache-Control": "no-cache"}  # une nouvelle version déployée est prise en compte immédiatement


# Deux espaces, deux URL, deux pages indépendantes (chacune charge uniquement son propre code).
@app.get("/etudiant", include_in_schema=False)
@app.get("/etudiant/", include_in_schema=False)
def espace_etudiant():
    return FileResponse(FRONTEND_DIR / "etudiant.html", headers=NO_CACHE)


@app.get("/administration", include_in_schema=False)
@app.get("/administration/", include_in_schema=False)
def espace_administration():
    return FileResponse(FRONTEND_DIR / "administration.html", headers={**NO_CACHE, "X-Robots-Tag": "noindex, nofollow"})


@app.get("/", include_in_schema=False)
@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str = ""):
    return FileResponse(FRONTEND_DIR / "index.html", headers=NO_CACHE)
