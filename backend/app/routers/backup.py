"""Gestion des sauvegardes de la base de données (espace administrateur uniquement).

Toutes les routes exigent une session administrateur valide (dépendance `admin`, comme /admin/*).
Rien ici ne désactive ni ne remplace Litestream / Backblaze B2 : voir app/backup.py.
"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from .. import backup
from ..deps import admin
from ..monitoring import log_event

router = APIRouter(prefix="/admin/backup", dependencies=[Depends(admin)])
NO_STORE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}


def _file(d, out, info, kind):
    headers = {**NO_STORE, "X-Backup-Integrity": info["integrity"], "X-Backup-Size": str(info["size_bytes"]),
               "Access-Control-Expose-Headers": "Content-Disposition, X-Backup-Integrity, X-Backup-Size"}
    log_event(kind, size_bytes=info["size_bytes"], integrity=info["integrity"])  # aucune donnée d'étudiant
    return FileResponse(out, filename=out.name, media_type="application/vnd.sqlite3", headers=headers,
                        background=BackgroundTask(backup.remove_dir, d))  # fichier temporaire supprimé après envoi


def _fail(kind, e):
    msg = backup._scrub(e) if isinstance(e, backup.BackupError) else "Erreur inattendue pendant l'opération."
    log_event(kind + "_failed", error=msg)
    raise HTTPException(409 if isinstance(e, backup.BackupError) else 500, msg)


@router.get("/status")
def status():
    """État de la base active et de Litestream, vérifié sur le serveur (aucun appel à B2 ici)."""
    return backup.status()


@router.get("/replica")
def replica(refresh: bool = False):
    """Interroge réellement Backblaze B2 via Litestream (dernière sauvegarde connue)."""
    try:
        return backup.replica_status(force=refresh)
    except Exception as e:
        _fail("backup_replica_check", e)


@router.post("/download")
def download():
    """A. Copie cohérente de la base active (API de sauvegarde SQLite), vérifiée, puis téléchargée."""
    try:
        d, out, info = backup.make_backup()
    except Exception as e:
        _fail("backup_download", e)
    return _file(d, out, info, "backup_download")


class RestoreIn(BaseModel):
    confirm: bool = False
    timestamp: str | None = None  # facultatif : état de la base à cette date (UTC)


@router.post("/b2/restore")
def b2_restore(body: RestoreIn):
    """B. Récupère la base depuis Backblaze B2 dans un fichier SÉPARÉ, vérifié. La base active n'est pas modifiée."""
    if not body.confirm:
        raise HTTPException(400, "Confirmation explicite requise.")
    try:
        d, out, info = backup.restore_from_replica(body.timestamp)
    except Exception as e:
        _fail("backup_b2_restore", e)
    token = backup.keep_pending(d, out, info)
    log_event("backup_b2_restore", size_bytes=info["size_bytes"], integrity=info["integrity"],
              point_in_time=info["point_in_time"])
    return {**info, "download_token": token, "active_database_modified": False}


@router.post("/b2/download/{token}")
def b2_download(token: str):
    try:
        v = backup.take_pending(token)
    except Exception as e:
        _fail("backup_b2_download", e)
    return _file(v["dir"], v["file"], v["info"], "backup_b2_download")
