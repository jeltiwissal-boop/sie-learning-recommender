"""Loi 09-08 : consentement bloquant, pseudonymisation, export, effacement en cascade."""
import sqlite3
import os


def test_registration_requires_consent(client):
    r = client.post("/auth/register", json={"identifier": "sans-consentement", "password": "motdepasse-123",
                                            "consent": {"accepted": False, "policy_version": "2.0"}})
    assert r.status_code == 403
    r = client.post("/auth/register", json={"identifier": "vieux-consentement", "password": "motdepasse-123",
                                            "consent": {"accepted": True, "policy_version": "1.0"}})
    assert r.status_code == 403


def test_identifier_never_stored_in_clear_without_agreement(client, student):
    """Sans l'accord distinct de l'étudiant (notice 2.0), l'identifiant n'est enregistré nulle part en clair."""
    uid, h = student()
    assert uid.startswith("stu_") and len(uid) == 20
    con = sqlite3.connect(os.environ["DB_PATH"])
    dump = "\n".join(con.iterdump())
    assert "etu-test-" not in dump  # identifiant brut absent de la base
    assert "motdepasse-123" not in dump


def test_export_and_cascade_erasure(client, student, admin_h):
    uid, h = student()
    rec = client.get(f"/recommend/{uid}", headers=h).json()
    client.post("/feedback", headers=h, json={"item_id": rec["recommendations"][0]["item_id"], "event_type": "rate", "value": 5})
    exp = client.get("/me/export", headers=h).json()
    assert exp["profile"]["user_id"] == uid and len(exp["events"]) >= 1 and len(exp["exposures"]) >= 10
    r = client.delete("/me", headers=h)
    assert r.status_code == 200
    con = sqlite3.connect(os.environ["DB_PATH"])
    for t in ("users", "events", "exposures", "rec_requests", "fact_interactions"):
        assert con.execute(f"SELECT COUNT(*) FROM {t} WHERE pseudo_id=?", (uid,)).fetchone()[0] == 0, t
    assert uid not in str(con.execute("SELECT * FROM erasure_log").fetchall())  # journal d'effacement sans pseudonyme
    assert con.execute("SELECT COUNT(*) FROM erasure_log WHERE scope='account'").fetchone()[0] >= 1
    assert client.get("/me", headers=h).status_code == 401


def test_reset_history_keeps_account(client, student):
    uid, h = student()
    client.post("/feedback", headers=h, json={"item_id": 900001, "event_type": "open"})
    assert client.post("/me/reset-history", headers=h).json()["rows_deleted"] >= 1
    assert client.get("/me/history", headers=h).json()["events"] == []
    assert client.get("/me", headers=h).status_code == 200


def test_admin_routes_protected(client, student):
    _, h = student()
    assert client.get("/admin/overview").status_code == 401
    assert client.get("/admin/overview", headers=h).status_code == 403
    assert client.post("/auth/admin", json={"password": "mauvais"}).status_code == 401
