"""Sauvegardes de la base SQLite, depuis l'espace administrateur.

Complète Litestream / Backblaze B2 sans jamais les remplacer :
- la réplication continue (start.sh -> `litestream replicate`) et la restauration automatique au démarrage
  (`litestream restore -if-db-not-exists`) ne sont pas touchées ;
- ce module ne fait que LIRE la base active et le réplica distant.

1. Copie téléchargeable : API de sauvegarde de SQLite (`Connection.backup`), depuis une connexion en LECTURE
   SEULE. En mode WAL, la copie se fait dans une transaction de lecture cohérente : les écritures de Learnify
   continuent pendant ce temps, et une connexion en lecture seule ne déclenche aucun checkpoint (Litestream
   reste seul maître du WAL). La copie est vérifiée (`PRAGMA integrity_check`) avant d'être envoyée.
2. Réplica Backblaze B2 : état lu avec `litestream generations`, et récupération avec `litestream restore -o`
   vers un fichier TEMPORAIRE distinct, vérifié puis proposé au téléchargement. La base active n'est jamais
   écrasée : remplacer la base en service exigerait d'arrêter Litestream (processus parent de l'application),
   ce qui n'est pas faisable sans interruption depuis l'application elle-même.

Les clés B2 restent dans les variables d'environnement : elles ne sont ni lues par l'interface, ni renvoyées,
ni journalisées (les messages d'erreur de Litestream sont expurgés avant d'être renvoyés).
"""
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .config import DB_PATH

TMP_PREFIX = "learnify-backup-"
TMP_MAX_AGE_S = 30 * 60          # un fichier non récupéré est supprimé au bout de 30 min
LITESTREAM_TIMEOUT_S = 120
REPLICA_CACHE_S = 60             # limite les appels à B2 (transactions de liste plafonnées sur le plan gratuit)
REQUIRED_ENV = ("LITESTREAM_BUCKET", "LITESTREAM_ACCESS_KEY_ID", "LITESTREAM_SECRET_ACCESS_KEY")  # = start.sh
SECRET_ENV = ("LITESTREAM_ACCESS_KEY_ID", "LITESTREAM_SECRET_ACCESS_KEY")
CORE_TABLES = ("users", "events", "rec_requests", "exposures", "request_log", "model_versions", "erasure_log")

_restore_lock = threading.Lock()
_replica_cache = {"t": 0.0, "data": None}


class BackupError(Exception):
    """Erreur présentable à l'administrateur (jamais de secret dedans)."""


# ---------------------------------------------------------------- utilitaires

def _now_tag():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")


def _db_files():
    p = Path(DB_PATH).resolve()
    return {p, Path(str(p) + "-wal"), Path(str(p) + "-shm"), Path(str(p) + "-journal")}


def _tmp_root():
    return Path(tempfile.gettempdir())


def _new_tmp_dir():
    cleanup_stale()
    d = Path(tempfile.mkdtemp(prefix=TMP_PREFIX, dir=_tmp_root()))
    _assert_not_active(d)
    return d


def _assert_not_active(path):
    """Garde-fou : aucun fichier produit ici ne peut être (ou être à côté de) la base active."""
    p = Path(path).resolve()
    active = Path(DB_PATH).resolve()
    if p in _db_files() or p == active.parent:
        raise BackupError("Chemin refusé : il désigne la base active ou son dossier.")


def cleanup_stale(max_age=TMP_MAX_AGE_S):
    """Supprime les dossiers temporaires de sauvegarde oubliés (téléchargement interrompu…)."""
    n = 0
    for d in _tmp_root().glob(TMP_PREFIX + "*"):
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > max_age:
                shutil.rmtree(d, ignore_errors=True)
                n += 1
        except OSError:
            pass
    return n


def remove_dir(path):
    shutil.rmtree(path, ignore_errors=True)


def _scrub(text):
    """Retire toute valeur secrète d'un message (sortie de Litestream) avant de le renvoyer ou de le journaliser."""
    text = str(text or "")
    for k in SECRET_ENV:
        v = os.environ.get(k)
        if v and len(v) >= 4:
            text = text.replace(v, "***")
    text = re.sub(r"(?i)(secret|signature|credential)=\S+", r"\1=***", text)
    return text.strip()[-600:]


def inspect(path):
    """Vérifie un fichier SQLite (intégrité + contenu) sans le modifier."""
    con = sqlite3.connect(f"file:{Path(path)}?mode=ro", uri=True)
    try:
        integrity = [r[0] for r in con.execute("PRAGMA integrity_check").fetchall()]
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in CORE_TABLES if t in tables}
        last = {}
        if "events" in tables:
            last["events"] = con.execute("SELECT MAX(ts) FROM events").fetchone()[0]
        if "users" in tables:
            last["users"] = con.execute("SELECT MAX(created_at) FROM users").fetchone()[0]
    finally:
        con.close()
    return {"integrity": "ok" if integrity == ["ok"] else "; ".join(integrity[:5]),
            "tables": tables, "counts": counts, "last_activity": last}


# ---------------------------------------------------------------- A. copie de la base active

def make_backup():
    """Copie cohérente de la base active dans un dossier temporaire. Renvoie (dossier, fichier, infos)."""
    src_path = Path(DB_PATH)
    if not src_path.exists():
        raise BackupError("La base de données active est introuvable.")
    d = _new_tmp_dir()
    out = d / f"learnify_backup_{_now_tag()}.db"
    try:
        src = sqlite3.connect(f"file:{src_path.resolve()}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(out)
        try:
            src.backup(dst)                         # une seule étape : instantané cohérent (transaction de lecture)
            dst.execute("PRAGMA journal_mode=DELETE")  # fichier autonome : aucun -wal à côté
        finally:
            dst.close()
            src.close()
        info = inspect(out)
        if info["integrity"] != "ok":
            raise BackupError(f"La copie n'a pas passé le contrôle d'intégrité : {info['integrity']}")
        info.update(filename=out.name, size_bytes=out.stat().st_size,
                    created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return d, out, info
    except Exception:
        remove_dir(d)
        raise


# ---------------------------------------------------------------- état

def _litestream_bin():
    return shutil.which("litestream")


def _litestream_config():
    return os.environ.get("LITESTREAM_CONFIG", "/etc/litestream.yml")


def _proc_comm(pid):
    return Path(f"/proc/{pid}/comm").read_text().strip()


def _proc_ppid(pid):
    return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])


def _litestream_process():
    """Le processus `litestream replicate` tourne-t-il ? True / False, ou None si /proc est illisible.

    Sur Render, start.sh est le premier processus du conteneur et fait `exec litestream replicate -exec …` :
    Litestream est donc le PID 1 et l'application son enfant direct (ppid = 1). Le PID 1 doit être examiné
    comme les autres (l'ancienne version s'arrêtait dès ppid <= 1 et ne voyait jamais Litestream).
    """
    try:
        pid = os.getpid()
        for _ in range(6):                       # 1) ancêtres de l'application, PID 1 compris
            ppid = _proc_ppid(pid)
            if ppid <= 0:
                break
            if _proc_comm(ppid) == "litestream":
                return True
            pid = ppid
        for d in Path("/proc").iterdir():        # 2) secours : tout processus `litestream replicate` visible
            if d.name.isdigit():
                try:
                    if _proc_comm(d.name) == "litestream" and b"replicate" in (d / "cmdline").read_bytes():
                        return True
                except OSError:
                    continue
        return False
    except (OSError, ValueError, IndexError):
        return None


def _litestream_local_state():
    """Traces réelles laissées par Litestream à côté de la base : génération courante et dernière écriture
    du WAL fantôme (.<base>-litestream/generations/<génération>/wal). Lecture seule."""
    p = Path(DB_PATH)
    meta = p.parent / f".{p.name}-litestream"
    try:
        gen = (meta / "generation").read_text().strip() or None
    except OSError:
        return {"generation": None, "last_local_wal_utc": None}
    last = None
    wal = meta / "generations" / gen / "wal" if gen else None
    if wal and wal.is_dir():
        times = [f.stat().st_mtime for f in wal.rglob("*") if f.is_file()]
        if times:
            last = datetime.fromtimestamp(max(times), timezone.utc).isoformat(timespec="seconds")
    return {"generation": gen, "last_local_wal_utc": last}


def _replication_state(configured):
    """'active' (processus présent ET génération en cours), 'non_configuree', 'non_detectee' (vérifié : aucun
    processus), sinon 'inconnu' (impossible à déterminer : aucun avertissement affirmé)."""
    proc = _litestream_process()
    local = _litestream_local_state()
    if not configured:
        state = "non_configuree"
    elif proc is True and local["generation"]:
        state = "active"
    elif proc is False:
        state = "non_detectee"
    else:
        state = "inconnu"
    return {"state": state, "replicating_process": proc is True, **local}


def status():
    p = Path(DB_PATH)
    db = {"exists": p.exists(), "size_bytes": p.stat().st_size if p.exists() else None,
          "wal_bytes": Path(str(p) + "-wal").stat().st_size if Path(str(p) + "-wal").exists() else 0}
    if p.exists():
        con = sqlite3.connect(f"file:{p.resolve()}?mode=ro", uri=True, timeout=10)
        try:
            db["journal_mode"] = con.execute("PRAGMA journal_mode").fetchone()[0]
            db["quick_check"] = con.execute("PRAGMA quick_check").fetchone()[0]
        finally:
            con.close()
    configured = all(os.environ.get(k) for k in REQUIRED_ENV)
    endpoint = os.environ.get("LITESTREAM_ENDPOINT", "")
    ls = {"configured": configured,
          "binary": bool(_litestream_bin()),
          "config_file": Path(_litestream_config()).exists(),
          **_replication_state(configured),
          "bucket": os.environ.get("LITESTREAM_BUCKET") if configured else None,
          "endpoint_host": re.sub(r"^https?://", "", endpoint).split("/")[0] if configured and endpoint else None}
    return {"database": db, "litestream": ls,
            "replica_check_available": configured and ls["binary"] and ls["config_file"]}


def _run_litestream(args, timeout=LITESTREAM_TIMEOUT_S):
    if not (all(os.environ.get(k) for k in REQUIRED_ENV) and _litestream_bin() and Path(_litestream_config()).exists()):
        raise BackupError("Litestream n'est pas configuré sur ce serveur (variables LITESTREAM_* absentes).")
    cmd = [_litestream_bin(), args[0], "-config", _litestream_config(), *args[1:]]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=os.environ.copy())
    except subprocess.TimeoutExpired:
        raise BackupError(f"Litestream n'a pas répondu en {timeout} s (Backblaze B2 injoignable ?).")
    if r.returncode != 0:
        raise BackupError("Litestream a signalé une erreur : " + _scrub(r.stderr or r.stdout))
    return r.stdout


def replica_status(force=False):
    """Interroge réellement le réplica B2 (`litestream generations`). Résultat gardé 60 s."""
    if not force and _replica_cache["data"] and time.time() - _replica_cache["t"] < REPLICA_CACHE_S:
        return {**_replica_cache["data"], "cached": True}
    out = _run_litestream(["generations", str(Path(DB_PATH).resolve())], timeout=45)
    gens = []
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 5:
            gens.append({"replica": parts[0], "generation": parts[1], "lag": parts[2], "start": parts[3], "end": parts[4]})
    data = {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "available": bool(gens), "generations": gens,
            "last_backup_utc": max((g["end"] for g in gens), default=None)}
    _replica_cache.update(t=time.time(), data=data)
    return {**data, "cached": False}


# ---------------------------------------------------------------- B. récupération depuis B2 (sans écraser la base active)

def restore_from_replica(timestamp=None):
    """`litestream restore -o <fichier temporaire>` : jamais vers la base active. Renvoie (dossier, fichier, infos)."""
    if timestamp:
        try:
            ts = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        except ValueError:
            raise BackupError("Date invalide : utilisez le format AAAA-MM-JJTHH:MM:SSZ.")
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        timestamp = ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if not _restore_lock.acquire(blocking=False):
        raise BackupError("Une récupération est déjà en cours.")
    d = None
    try:
        d = _new_tmp_dir()
        out = d / f"learnify_b2_{_now_tag()}.db"
        _assert_not_active(out)
        if out.exists():  # Litestream ne réécrit jamais un fichier existant (il sortirait sans rien faire)
            raise BackupError("Le fichier de destination existe déjà.")
        args = ["restore", "-o", str(out)] + (["-timestamp", timestamp] if timestamp else []) + [str(Path(DB_PATH).resolve())]
        try:
            _run_litestream(args)
        except BackupError as e:
            if "no matching backup" in str(e).lower() or "no generations" in str(e).lower():
                raise BackupError("Aucune sauvegarde trouvée sur Backblaze B2" + (" à cette date (antérieure à la première sauvegarde)." if timestamp else "."))
            raise
        if not out.exists():
            raise BackupError("Aucune sauvegarde trouvée sur Backblaze B2" + (" à cette date." if timestamp else "."))
        con = sqlite3.connect(out)  # copie temporaire : fichier autonome, sans -wal
        try:
            con.execute("PRAGMA journal_mode=DELETE")
        finally:
            con.close()
        info = inspect(out)
        if info["integrity"] != "ok":
            raise BackupError(f"La base récupérée n'a pas passé le contrôle d'intégrité : {info['integrity']}")
        info.update(filename=out.name, size_bytes=out.stat().st_size, point_in_time=timestamp,
                    created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        return d, out, info
    except Exception:
        if d:
            remove_dir(d)
        raise
    finally:
        _restore_lock.release()


# Fichiers récupérés depuis B2, en attente de téléchargement (jeton aléatoire -> chemin)
_pending = {}
_pending_lock = threading.Lock()


def keep_pending(d, out, info):
    import secrets
    token = secrets.token_urlsafe(24)
    with _pending_lock:
        for k, v in list(_pending.items()):  # oubli des entrées expirées
            if time.time() - v["t"] > TMP_MAX_AGE_S:
                remove_dir(v["dir"]); _pending.pop(k, None)
        _pending[token] = {"dir": d, "file": out, "info": info, "t": time.time()}
    return token


def take_pending(token):
    with _pending_lock:
        v = _pending.pop(token, None)
    if not v or not Path(v["file"]).exists() or time.time() - v["t"] > TMP_MAX_AGE_S:
        if v:
            remove_dir(v["dir"])
        raise BackupError("Fichier expiré ou déjà téléchargé : relancez la récupération.")
    return v
