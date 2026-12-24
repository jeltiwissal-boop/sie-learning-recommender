"""Configuration centralisée (variables d'environnement, chemins, constantes du modèle)."""
import json
import os
import secrets
from pathlib import Path

ROOT = Path(os.environ.get("OI_ROOT", Path(__file__).resolve().parents[2]))


def _env(key, default=None):
    v = os.environ.get(key)
    return v if v not in (None, "") else default


# Chargement minimal d'un fichier .env (sans dépendance externe)
_env_file = ROOT / ".env"
if _env_file.exists():
    for line in _env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

ARTIFACTS_DIR = Path(_env("ARTIFACTS_DIR", ROOT / "artifacts"))
LIVE_DIR = Path(_env("LIVE_DIR", ARTIFACTS_DIR / "live"))
DATA_DIR = Path(_env("DATA_DIR", ROOT / "data"))
LOG_DIR = Path(_env("LOG_DIR", ROOT / "logs"))
DB_PATH = Path(_env("DB_PATH", DATA_DIR / "organic.db"))
CATALOG_PATH = Path(_env("CATALOG_PATH", DATA_DIR / "catalog_m2sie.json"))
FRONTEND_DIR = Path(_env("FRONTEND_DIR", ROOT / "frontend"))

for d in (LIVE_DIR, DATA_DIR, LOG_DIR):
    d.mkdir(parents=True, exist_ok=True)

# Secrets : jamais codés en dur. S'ils manquent (développement), on en génère un UNE fois, de façon atomique,
# dans un fichier local 0600 partagé par tous les workers uvicorn (sinon chaque processus aurait sa propre clé).
EPHEMERAL = []


def _local_secret(key, filename, factory):
    v = _env(key)
    if v:
        return v
    path = DATA_DIR / filename
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(factory())
    except FileExistsError:
        pass
    for _ in range(50):  # un autre worker est peut-être en train de l'écrire
        v = path.read_text().strip()
        if v:
            break
        import time as _t
        _t.sleep(0.02)
    EPHEMERAL.append(f"{key} (fichier data/{filename})")
    return v


SECRET_KEY = _local_secret("SECRET_KEY", ".secret_key", lambda: secrets.token_hex(32))
HMAC_SALT = _local_secret("RECSYS_HMAC_SALT", ".hmac_salt", lambda: secrets.token_hex(32))
ADMIN_PASSWORD = _local_secret("ADMIN_PASSWORD", ".admin_password", lambda: secrets.token_urlsafe(12))

TOKEN_TTL_H = int(_env("TOKEN_TTL_H", 12))
ADMIN_TOKEN_TTL_H = int(_env("ADMIN_TOKEN_TTL_H", 2))  # session administrateur plus courte
ETL_INTERVAL_MIN = float(_env("ETL_INTERVAL_MIN", 15))
ETL_INCLUDE_SYNTHETIC = _env("ETL_INCLUDE_SYNTHETIC", "false").lower() == "true"
# Validation du réentraînement (S4.3) : backtest temporel sur les derniers jours, règle de promotion fixée d'avance
RETRAIN_HOLDOUT_DAYS = int(_env("RETRAIN_HOLDOUT_DAYS", 3))
RETRAIN_MIN_EVAL_USERS = int(_env("RETRAIN_MIN_EVAL_USERS", 5))
CACHE_TTL_S = int(_env("CACHE_TTL_S", 300))
CACHE_SIZE = int(_env("CACHE_SIZE", 5000))
LATENCY_TARGET_MS = 100.0
TARGET_STUDENTS = (20, 30)
TARGET_INTERACTIONS = (150, 250)
POLICY_VERSION = "1.0"

with open(ARTIFACTS_DIR / "config.json", encoding="utf-8") as f:
    MODEL_CFG = json.load(f)
# Résumé hors ligne : version enrichie (ml/enrich_summary.py, toutes valeurs tracées dans _sources) si présente,
# sinon le résumé écrit par le notebook. Le fichier original n'est jamais modifié.
OFFLINE_FILE = ARTIFACTS_DIR / ("offline_summary_enriched.json" if (ARTIFACTS_DIR / "offline_summary_enriched.json").exists()
                                else "offline_summary.json")
with open(OFFLINE_FILE, encoding="utf-8") as f:
    OFFLINE = json.load(f)
with open(ARTIFACTS_DIR / "loi_09_08_cadrage.json", encoding="utf-8") as f:
    LOI_SPEC = json.load(f)

OULAD_FILES = ["items.csv", "registrations.csv", "item_tfidf.npy", "ncf_params.npz", "pop_course.npy",
               "pop_recent.npy", "implicit_weights.npz", "last_day.npz", "causal_estimates.csv"]


def oulad_available():
    return all((ARTIFACTS_DIR / f).exists() for f in OULAD_FILES)
