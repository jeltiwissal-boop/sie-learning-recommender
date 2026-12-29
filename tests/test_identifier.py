"""Notice 2.0 : identifiant choisi visible par l'administrateur seulement avec l'accord de l'étudiant (Loi 09-08)."""
import os
import sqlite3
from pathlib import Path

from app.security import alias_for, ab_arm, hash_password, pseudonymize_student_id

POL = "2.0"
_n = [0]


def _name(prefix):
    _n[0] += 1
    return f"{prefix}{_n[0]}x{os.getpid()}"


def _item(client):
    r = client.get("/resources").json()
    return (r["resources"] if isinstance(r, dict) else r)[0]["id"]


def _register(client, identifier, share):
    return client.post("/auth/register", json={"identifier": identifier, "password": "motdepasse-123", "share_identifier": share,
                                               "consent": {"accepted": True, "policy_version": POL}})


def _admin_row(client, admin_h, uid):
    return next(s for s in client.get("/admin/students", headers=admin_h).json()["students"] if s["pseudo_id"] == uid)


def _dump():
    return "\n".join(sqlite3.connect(os.environ["DB_PATH"]).iterdump())


def _old_account(identifier):
    """Compte créé sous la notice 1.0 (comme les comptes déjà en production) : aucun identifiant en clair."""
    pid = pseudonymize_student_id(identifier)
    h, salt = hash_password("motdepasse-123")
    con = sqlite3.connect(os.environ["DB_PATH"])
    con.execute("INSERT INTO users(pseudo_id,alias,pwd_hash,pwd_salt,cohort,arm,consent_version,consent_ts,onboarding,is_synthetic,created_at) "
                "VALUES (?,?,?,?,'TN',?,'1.0','2026-12-29T10:00:00+00:00','{\"themes\":[\"fondements\"]}',0,'2026-12-29T10:00:00+00:00')",
                (pid, alias_for(pid), h, salt, ab_arm(pid)))
    con.commit()
    return pid


def _login(client, identifier):
    r = client.post("/auth/login", json={"identifier": identifier, "password": "motdepasse-123"})
    assert r.status_code == 200, r.text
    return r.json(), {"Authorization": f"Bearer {r.json()['token']}"}


def test_new_student_who_agrees_is_named_for_student_and_admin(client, admin_h):
    ident = _name("Wissal")
    r = _register(client, ident, True)
    assert r.status_code == 200, r.text
    me = r.json()["user"]
    assert me["display_name"] == ident and me["consent"]["version"] == POL and not me["consent"]["outdated"]
    row = _admin_row(client, admin_h, me["user_id"])
    assert row["display_name"] == ident
    assert not {"pwd_hash", "pwd_salt", "password"} & set(row)          # jamais de mot de passe ni d'empreinte
    assert "motdepasse-123" not in _dump()


def test_new_student_who_declines_keeps_pseudonym(client, admin_h):
    ident = _name("discret")
    me = _register(client, ident, False).json()["user"]
    assert me["display_name"] is None
    assert _admin_row(client, admin_h, me["user_id"])["display_name"] is None
    assert ident not in _dump()


def test_email_or_student_number_cannot_be_displayed(client):
    for bad in (f"{_name('a')}@univ.ma", "R130245678", "12345678"):
        assert _register(client, bad, True).status_code == 422, bad
    assert _register(client, f"{_name('b')}@univ.ma", False).status_code == 200  # non affiché : reste pseudonymisé


def test_old_account_must_reconsent_and_can_confirm_its_identifier(client, admin_h):
    ident = _name("Outmane")
    pid = _old_account(ident)
    user, h = _login(client, ident)
    assert user["user"]["consent"]["outdated"] and user["user"]["display_name"] is None
    r = client.post("/me/consent", headers=h, json={"policy_version": POL, "share_identifier": True, "identifier": f"  {ident.upper()} "})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["display_name"] == ident.upper() and me["consent"]["version"] == POL and not me["consent"]["outdated"]
    assert _admin_row(client, admin_h, pid)["display_name"] == ident.upper()


def test_old_account_cannot_take_another_students_name(client):
    ident = _name("Amandier")
    _old_account(ident)
    _, h = _login(client, ident)
    r = client.post("/me/consent", headers=h, json={"policy_version": POL, "share_identifier": True, "identifier": "quelqu-un-d-autre"})
    assert r.status_code == 403
    assert "quelqu-un-d-autre" not in _dump()
    assert client.post("/me/consent", headers=h, json={"policy_version": "1.0", "share_identifier": False}).status_code == 409


def test_old_account_that_refuses_keeps_pseudonym_and_its_data(client, admin_h):
    ident = _name("Romarin")
    pid = _old_account(ident)
    _, h = _login(client, ident)
    client.post("/feedback", headers=h, json={"item_id": _item(client), "event_type": "open"})
    me = client.post("/me/consent", headers=h, json={"policy_version": POL, "share_identifier": False}).json()
    assert me["display_name"] is None and me["consent"]["version"] == POL and me["alias"] == alias_for(pid)
    assert _admin_row(client, admin_h, pid)["display_name"] is None
    assert len(client.get("/me/history", headers=h).json()["events"]) >= 1     # rien n'est effacé
    assert ident not in _dump()


def test_withdrawal_and_erasure_remove_the_name(client):
    ident = _name("Retrait")
    me = _register(client, ident, True).json()
    h = {"Authorization": f"Bearer {me['token']}"}
    assert client.get("/me/export", headers=h).json()["profile"]["display_name"] == ident    # droit d'accès
    assert client.post("/me/consent", headers=h, json={"policy_version": POL, "share_identifier": False}).json()["display_name"] is None
    assert ident not in _dump()
    client.post("/me/consent", headers=h, json={"policy_version": POL, "share_identifier": True, "identifier": ident})
    assert ident in _dump()
    assert client.delete("/me", headers=h).status_code == 200
    assert ident not in _dump()


def test_identifier_never_written_to_logs(client):
    ident = _name("Journal")
    me = _register(client, ident, True).json()
    _login(client, ident)
    logs = "".join(p.read_text(errors="ignore") for p in Path(os.environ["LOG_DIR"]).rglob("*") if p.is_file())
    con = sqlite3.connect(os.environ["DB_PATH"])
    assert ident not in logs and ident.lower() not in logs
    assert ident not in str(con.execute("SELECT * FROM request_log").fetchall())
    assert me["user"]["display_name"] == ident
