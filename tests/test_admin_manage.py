"""Espace administrateur simplifié : ressources (CRUD), comptes, confidentialité ; le moteur suit le catalogue."""
from app.engine import service

NEW = {"title": "Ressource ajoutée par test", "description": "Fiche de test.", "theme": "fondements",
       "activity_type": "resource", "lang": "fr", "week": 3, "duration_min": 12,
       "url": "https://example.org/fiche", "source": "test"}


def test_admin_routes_require_admin(client, student):
    _, h = student()
    for path in ("/admin/resources", "/admin/students", "/admin/privacy"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=h).status_code == 403
    assert client.post("/admin/resources", json=NEW, headers=h).status_code == 403


def test_students_list_has_no_credentials(client, admin_h, student):
    pid, _ = student()
    rows = client.get("/admin/students", headers=admin_h).json()["students"]
    me = next(r for r in rows if r["pseudo_id"] == pid)
    assert me["onboarded"] is True and me["consent_version"]
    assert not any(k in me for k in ("pwd_hash", "pwd_salt", "identifier", "password"))


def test_privacy_lists_erasures_without_pseudonym(client, admin_h, student):
    _, h = student()
    assert client.delete("/me", headers=h).status_code == 200
    p = client.get("/admin/privacy", headers=admin_h).json()
    assert p["erasures"] and p["erasures"][0]["scope"] == "account"
    assert "pseudo_id" not in p["erasures"][0]


def test_resource_crud_updates_engine(client, admin_h, student):
    n0 = service().store.n
    pop_before = dict(zip(service().store.ids.tolist(), service().engine.pop_rec.tolist()))
    r = client.post("/admin/resources", json=NEW, headers=admin_h)
    assert r.status_code == 200, r.text
    new_id = r.json()["id"]
    assert service().store.n == n0 + 1
    # popularités existantes conservées (réalignées par identifiant), nouvelle ressource sans popularité
    pop_after = dict(zip(service().store.ids.tolist(), service().engine.pop_rec.tolist()))
    assert all(pop_after[i] == v for i, v in pop_before.items()) and pop_after[new_id] == 0
    assert any(x["id"] == new_id for x in client.get("/resources").json()["resources"])
    # le moteur intègre la ressource (matrice TF-IDF reconstruite) et sert toujours des recommandations
    pid, h = student()
    assert service().engine.X.shape[0] == n0 + 1
    recs = client.get(f"/recommend/{pid}?k=10", headers=h).json()["recommendations"]
    assert len(recs) == 10
    # modification
    upd = {**NEW, "title": "Titre modifié", "duration_min": 20}
    assert client.put(f"/admin/resources/{new_id}", json=upd, headers=admin_h).status_code == 200
    assert client.get(f"/resources/{new_id}").json()["title"] == "Titre modifié"
    # validation
    assert client.post("/admin/resources", json={**NEW, "theme": "inconnu"}, headers=admin_h).status_code == 422
    assert client.post("/admin/resources", json={**NEW, "url": "javascript:alert(1)"}, headers=admin_h).status_code == 422
    assert client.post("/admin/resources", json={**NEW, "activity_type": "quiz"}, headers=admin_h).status_code == 422
    # suppression
    assert client.delete(f"/admin/resources/{new_id}", headers=admin_h).status_code == 200
    assert service().store.n == n0
    assert client.get(f"/resources/{new_id}").status_code == 404
    assert client.delete(f"/admin/resources/{new_id}", headers=admin_h).status_code == 404


def test_quiz_questions_kept_on_edit(client, admin_h):
    res = client.get("/admin/resources", headers=admin_h).json()["resources"]
    q = next(r for r in res if r["activity_type"] == "quiz")
    body = {k: q[k] for k in ("title", "description", "theme", "activity_type", "lang", "week", "duration_min", "source")}
    body.update(url=q.get("url"), content=q.get("content"), title=q["title"] + " ")
    assert client.put(f"/admin/resources/{q['id']}", json=body, headers=admin_h).status_code == 200
    assert client.get(f"/resources/{q['id']}").json()["n_questions"] == q["n_questions"] > 0
