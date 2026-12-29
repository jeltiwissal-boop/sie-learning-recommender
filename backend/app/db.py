"""Base transactionnelle (OLTP) + entrepôt analytique (tables fact_/agg_) sur SQLite (WAL)."""
import sqlite3
import threading
from contextlib import contextmanager

from .config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  pseudo_id TEXT PRIMARY KEY, alias TEXT NOT NULL, pwd_hash TEXT NOT NULL, pwd_salt TEXT NOT NULL,
  cohort TEXT CHECK (cohort IN ('TN','TA')), arm TEXT NOT NULL CHECK (arm IN ('A','B')),
  consent_version TEXT NOT NULL, consent_ts TEXT NOT NULL, onboarding TEXT,
  is_synthetic INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, state_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, pseudo_id TEXT NOT NULL, item_id INTEGER NOT NULL,
  event_type TEXT NOT NULL, value REAL, dwell_sec REAL, rec_id TEXT, rank INTEGER,
  ts TEXT NOT NULL, is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_events_user ON events(pseudo_id);
CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts);
CREATE TABLE IF NOT EXISTS rec_requests (
  rec_id TEXT PRIMARY KEY, pseudo_id TEXT NOT NULL, arm TEXT, lam REAL, k INTEGER, model_version TEXT,
  latency_ms REAL, cache_hit INTEGER, cold_start INTEGER, ts TEXT NOT NULL, is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_rec_user ON rec_requests(pseudo_id);
CREATE TABLE IF NOT EXISTS exposures (
  id INTEGER PRIMARY KEY AUTOINCREMENT, rec_id TEXT NOT NULL, pseudo_id TEXT NOT NULL, item_id INTEGER NOT NULL,
  rank INTEGER NOT NULL, score REAL, arm TEXT, ts TEXT NOT NULL, is_synthetic INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_exp_user ON exposures(pseudo_id);
CREATE INDEX IF NOT EXISTS ix_exp_rec ON exposures(rec_id);
CREATE TABLE IF NOT EXISTS request_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, path TEXT, method TEXT, status INTEGER, ms REAL, ts TEXT
);
CREATE INDEX IF NOT EXISTS ix_reqlog_ts ON request_log(ts);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS model_versions (
  version TEXT PRIMARY KEY, created TEXT NOT NULL, parent TEXT, trained_on TEXT, n_interactions INTEGER,
  n_users INTEGER, snapshot_path TEXT, config TEXT, drift TEXT, active INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS etl_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started TEXT, finished TEXT, status TEXT, trigger TEXT,
  rows_extracted INTEGER, rows_loaded INTEGER, model_version TEXT, duration_ms REAL, note TEXT
);
CREATE TABLE IF NOT EXISTS erasure_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, scope TEXT, rows_deleted INTEGER);
-- Sessions administrateur : chaque jeton admin porte un identifiant (jti) vérifié à chaque requête ; déconnexion = révocation
CREATE TABLE IF NOT EXISTS admin_sessions (jti TEXT PRIMARY KEY, created_at TEXT, exp INTEGER, revoked_at TEXT);
-- Entrepôt analytique (alimenté par l'ETL)
CREATE TABLE IF NOT EXISTS fact_interactions (
  pseudo_id TEXT, item_id INTEGER, day TEXT, cohort TEXT, arm TEXT, opens INTEGER, dwell_sec REAL,
  completed INTEGER, rating REAL, useful INTEGER, not_useful INTEGER, quiz_score REAL, is_synthetic INTEGER,
  PRIMARY KEY (pseudo_id, item_id, day)
);
CREATE TABLE IF NOT EXISTS agg_daily (
  day TEXT, cohort TEXT, is_synthetic INTEGER, n_users INTEGER, n_events INTEGER, n_opens INTEGER,
  mean_rating REAL, dwell_sec REAL, PRIMARY KEY (day, cohort, is_synthetic)
);
"""

_local = threading.local()
_write_lock = threading.RLock()


def connect():
    conn = getattr(_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


@contextmanager
def tx():
    """Transaction d'écriture sérialisée (SQLite = un seul écrivain)."""
    with _write_lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def q(sql, params=()):
    return [dict(r) for r in connect().execute(sql, params).fetchall()]


def q1(sql, params=()):
    r = connect().execute(sql, params).fetchone()
    return dict(r) if r else None


def init_db():
    with tx() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(model_versions)")}
        if "validation" not in cols:  # migration S4.3 : résultat du backtest de chaque version
            c.execute("ALTER TABLE model_versions ADD COLUMN validation TEXT")
        if "snapshot_json" not in cols:  # copie du snapshot dans la base : survit à un disque éphémère (Render)
            c.execute("ALTER TABLE model_versions ADD COLUMN snapshot_json TEXT")
        if "display_name" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}:
            # notice 2.0 : identifiant choisi, enregistré seulement si l'étudiant accepte qu'il soit visible (ajout seul)
            c.execute("ALTER TABLE users ADD COLUMN display_name TEXT")


def get_setting(key, default=None):
    r = q1("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else default


SERVING_KEYS = {"lambda", "active_model_version", "catalog_rev"}


def set_setting(key, value):
    with tx() as c:
        c.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, str(value)))
        if key in SERVING_KEYS:  # époque de configuration : propage λ / version active à tous les workers
            c.execute("INSERT INTO settings(key,value) VALUES('config_epoch','1') "
                      "ON CONFLICT(key) DO UPDATE SET value=CAST(value AS INTEGER)+1")
