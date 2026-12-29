"""Gestion des sauvegardes (espace administrateur) : accès réservé, copie cohérente et vérifiée,
fonctionnement normal pendant la copie, aucune écriture possible sur la base active."""
import re
import sqlite3
import tempfile
import threading
from pathlib import Path

import pytest

from app import backup
from app.config import DB_PATH

ROUTES = [("get", "/admin/backup/status"), ("get", "/admin/backup/replica"), ("post", "/admin/backup/download"),
          ("post", "/admin/backup/b2/restore"), ("post", "/admin/backup/b2/download/x")]


def _item(client):
    r = client.get("/resources").json()
    rows = r["resources"] if isinstance(r, dict) else r
    return rows[0]["id"]


def _counts():
    con = sqlite3.connect(DB_PATH)
    try:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("users", "events", "request_log")}
    finally:
        con.close()


def test_backup_routes_are_admin_only(client, student):
    _, h = student()
    for m, path in ROUTES:
        assert getattr(client, m)(path).status_code == 401, path            # sans jeton
        assert getattr(client, m)(path, headers=h).status_code == 403, path  # jeton étudiant


def test_download_is_a_verified_sqlite_copy(client, admin_h, student):
    _, h = student()
    assert client.post("/feedback", headers=h, json={"item_id": _item(client), "event_type": "open"}).status_code == 200
    before = set(Path(tempfile.gettempdir()).glob(backup.TMP_PREFIX + "*"))
    r = client.post("/admin/backup/download", headers=admin_h)
    assert r.status_code == 200, r.text
    name = re.search(r'filename="?([^";]+)', r.headers["content-disposition"]).group(1)
    assert re.fullmatch(r"learnify_backup_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}\.db", name)
    assert r.headers["x-backup-integrity"] == "ok" and int(r.headers["x-backup-size"]) == len(r.content)
    assert r.headers["cache-control"] == "no-store"
    f = Path(tempfile.mkdtemp()) / name
    f.write_bytes(r.content)
    con = sqlite3.connect(f)
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    tables = {x[0] for x in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "events", "exposures", "rec_requests", "request_log", "erasure_log", "model_versions"} <= tables
    assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1
    assert con.execute("SELECT COUNT(*) FROM events").fetchone()[0] >= 1
    con.close()
    after = set(Path(tempfile.gettempdir()).glob(backup.TMP_PREFIX + "*"))
    assert after <= before, "le fichier temporaire doit être supprimé après l'envoi"


def test_learnify_keeps_working_during_backups(client, admin_h, student):
    _, h = student()
    item = _item(client)
    stop, codes = threading.Event(), []

    def writer():
        while not stop.is_set():
            codes.append(client.post("/feedback", headers=h, json={"item_id": item, "event_type": "open"}).status_code)
    n0 = _counts()["events"]
    t = threading.Thread(target=writer)
    t.start()
    try:
        for _ in range(5):
            r = client.post("/admin/backup/download", headers=admin_h)
            assert r.status_code == 200 and r.headers["x-backup-integrity"] == "ok"
    finally:
        stop.set(); t.join()
    assert codes and set(codes) == {200}
    assert _counts()["events"] == n0 + len(codes)  # aucune écriture perdue pendant les copies


def test_restore_can_never_target_the_active_database(client, admin_h, monkeypatch):
    for p in (DB_PATH, str(DB_PATH) + "-wal", str(DB_PATH) + "-shm", Path(DB_PATH).parent):
        with pytest.raises(backup.BackupError):
            backup._assert_not_active(p)
    before = _counts()
    assert client.post("/admin/backup/b2/restore", headers=admin_h, json={}).status_code == 400  # sans confirmation
    for k in backup.REQUIRED_ENV:
        monkeypatch.delenv(k, raising=False)
    r = client.post("/admin/backup/b2/restore", headers=admin_h, json={"confirm": True})
    assert r.status_code == 409 and "pas configuré" in r.json()["detail"]
    assert _counts()["users"] == before["users"] and _counts()["events"] == before["events"]


def test_status_reports_real_state_and_no_secret(client, admin_h, monkeypatch):
    monkeypatch.setattr(backup, "_proc_comm", lambda pid: "python3")  # aucun Litestream sur la machine de test
    s = client.get("/admin/backup/status", headers=admin_h).json()
    assert s["database"]["exists"] and s["database"]["quick_check"] == "ok"
    assert s["litestream"]["replicating_process"] is False  # pas de Litestream dans les tests : jamais affiché comme actif
    assert client.get("/admin/backup/replica", headers=admin_h).status_code == 409
    monkeypatch.setenv("LITESTREAM_BUCKET", "bucket-test")
    monkeypatch.setenv("LITESTREAM_ACCESS_KEY_ID", "KEYID-NE-DOIT-PAS-SORTIR")
    monkeypatch.setenv("LITESTREAM_SECRET_ACCESS_KEY", "SECRET-NE-DOIT-PAS-SORTIR")
    r = client.get("/admin/backup/status", headers=admin_h)
    assert r.json()["litestream"]["configured"] is True
    assert "NE-DOIT-PAS-SORTIR" not in r.text
    assert "SECRET-NE-DOIT-PAS-SORTIR" not in backup._scrub("erreur: SECRET-NE-DOIT-PAS-SORTIR refusée")


# ---- Détection de Litestream (indicateur « Réplication Litestream »)

def _fake_proc(monkeypatch, chain, comms):
    """chain : pid -> ppid ; comms : pid -> nom du processus (simulation de /proc, sans rien lancer)."""
    monkeypatch.setattr(backup.os, "getpid", lambda: 100)
    monkeypatch.setattr(backup, "_proc_ppid", lambda pid: chain[int(pid)])
    monkeypatch.setattr(backup, "_proc_comm", lambda pid: comms.get(int(pid), "python3"))


def _meta(tmp_gen=True):
    meta = Path(DB_PATH).parent / f".{Path(DB_PATH).name}-litestream"
    if tmp_gen:
        (meta / "generations" / "0123456789abcdef" / "wal").mkdir(parents=True, exist_ok=True)
        (meta / "generation").write_text("0123456789abcdef")
        (meta / "generations" / "0123456789abcdef" / "wal" / "00000000.wal").write_bytes(b"x")
    return meta


def test_litestream_as_pid1_is_detected(monkeypatch):
    """Cas réel de Render : start.sh -> exec litestream (PID 1) -> application (ppid = 1)."""
    _fake_proc(monkeypatch, {100: 1, 1: 0}, {1: "litestream"})
    assert backup._litestream_process() is True


def test_litestream_absent_is_reported_only_when_verified(monkeypatch):
    _fake_proc(monkeypatch, {100: 7, 7: 1, 1: 0}, {7: "sh", 1: "tini"})
    assert backup._litestream_process() is False
    assert backup._replication_state(True)["state"] == "non_detectee"


def test_unreadable_proc_gives_unknown_not_a_warning(monkeypatch):
    def boom(pid):
        raise PermissionError("proc illisible")
    monkeypatch.setattr(backup, "_proc_ppid", boom)
    assert backup._litestream_process() is None
    assert backup._replication_state(True)["state"] == "inconnu"


def test_active_requires_process_and_current_generation(monkeypatch):
    import shutil
    _fake_proc(monkeypatch, {100: 1, 1: 0}, {1: "litestream"})
    meta = Path(DB_PATH).parent / f".{Path(DB_PATH).name}-litestream"
    shutil.rmtree(meta, ignore_errors=True)
    assert backup._replication_state(True)["state"] == "inconnu"      # processus vu, aucune génération encore
    try:
        _meta()
        st = backup._replication_state(True)
        assert st["state"] == "active" and st["generation"] == "0123456789abcdef" and st["last_local_wal_utc"]
        assert backup._replication_state(False)["state"] == "non_configuree"
    finally:
        shutil.rmtree(meta, ignore_errors=True)
