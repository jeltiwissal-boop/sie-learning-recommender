"""Environnement de test isolé : base, logs et instantanés dans un dossier temporaire ; secrets de test."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_TMP = Path(tempfile.mkdtemp(prefix="oi_tests_"))
os.environ.update({
    "DB_PATH": str(_TMP / "test.db"), "LOG_DIR": str(_TMP / "logs"), "LIVE_DIR": str(_TMP / "live"),
    "SECRET_KEY": "test-secret-key-not-for-production", "RECSYS_HMAC_SALT": "test-salt-not-for-production",
    "ADMIN_PASSWORD": "test-admin-password", "ETL_INTERVAL_MIN": "0",
})
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def admin_h(client):
    t = client.post("/auth/admin", json={"password": "test-admin-password"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


CONSENT = {"accepted": True, "policy_version": "1.0"}
_n = [0]


@pytest.fixture
def student(client):
    """Crée un étudiant consentant et onboardé ; renvoie (pseudo_id, headers)."""
    def make(cohort="TN", themes=("fondements", "collaboratif", "evaluation"), langs=("fr",)):
        _n[0] += 1
        r = client.post("/auth/register", json={"identifier": f"etu-test-{_n[0]}-{os.getpid()}", "password": "motdepasse-123",
                                                "consent": CONSENT})
        assert r.status_code == 200, r.text
        tok, uid = r.json()["token"], r.json()["user"]["user_id"]
        h = {"Authorization": f"Bearer {tok}"}
        r = client.put("/me/onboarding", headers=h, json={"cohort": cohort, "themes": list(themes), "formats": [],
                                                          "langs": list(langs), "level": "intermédiaire"})
        assert r.status_code == 200, r.text
        return uid, h
    return make
