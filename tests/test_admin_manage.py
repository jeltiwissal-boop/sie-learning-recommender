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



# ---------- Sécurité de l'espace administrateur ----------
def _admin_routes():
    """Toutes les routes de l'espace administrateur, lues dans l'application elle-même (aucune n'est oubliée)."""
    from app.main import app
    out = []
    for path, ops in app.openapi()["paths"].items():  # schéma OpenAPI : toutes les routes déclarées
        if path.startswith("/admin") or path.startswith("/auth/admin/"):
            out += [(m.upper(), path.replace("{item_id}", "1")) for m in ops]
    assert len(out) >= 20
    return out


ADMIN_GETS = ["/admin/pulse", "/admin/students", "/admin/privacy", "/admin/resources", "/admin/logs?kind=exposures",
              "/admin/overview", "/auth/admin/session"]


def _login(client):
    r = client.post("/auth/admin", json={"password": "test-admin-password"})
    assert r.status_code == 200
    return r.json()["token"]


def _h(t):
    return {"Authorization": "Bearer " + t}


def test_admin_requires_valid_authentication(client, student):
    """Accès direct à chaque URL administrateur (lecture et écriture) : sans jeton 401, jeton faux 401, jeton étudiant 403."""
    _, sh = student()
    for m, path in _admin_routes():
        call = lambda **kw: client.request(m, path, json={} if m in ("POST", "PUT") else None, **kw)
        assert call().status_code == 401, (m, path)
        assert call(headers=_h("faux.jeton")).status_code == 401, (m, path)
        assert call(headers=sh).status_code == 403, (m, path)
    t = _login(client)
    for path in ADMIN_GETS:
        assert client.get(path, headers=_h(t)).status_code == 200, path


def test_student_routes_refuse_admin_token(client):
    """Séparation des rôles dans l'autre sens : l'administrateur n'agit pas comme un étudiant."""
    t = _login(client)
    for m, path in [("GET", "/me"), ("GET", "/me/history"), ("GET", "/me/export"), ("PUT", "/me/onboarding"),
                    ("POST", "/me/reset-history"), ("DELETE", "/me"), ("POST", "/quiz/1/submit")]:
        r = client.request(m, path, headers=_h(t), json={} if m in ("POST", "PUT") else None)
        assert r.status_code == 403, (m, path, r.status_code)


def test_signed_token_without_server_session_is_refused(client):
    """Un ancien jeton (ou un jeton forgé sans session) ne suffit jamais, même correctement signé et non expiré."""
    from app.security import make_token
    assert client.get("/admin/pulse", headers=_h(make_token("admin", "admin"))).status_code == 401
    assert client.get("/admin/pulse", headers=_h(make_token("admin", "admin", jti="inventé"))).status_code == 401


def test_admin_logout_revokes_session(client):
    """Déconnexion réelle : le jeton est révoqué côté serveur et ne fonctionne plus nulle part ; les autres sessions restent."""
    t1, t2 = _login(client), _login(client)
    assert client.post("/auth/admin/logout", headers=_h(t1)).status_code == 200
    for path in ADMIN_GETS:
        assert client.get(path, headers=_h(t1)).status_code == 401, path
    assert client.post("/auth/admin/logout", headers=_h(t1)).status_code == 401
    assert client.get("/admin/pulse", headers=_h(t2)).status_code == 200


def test_admin_session_expiry(client):
    """Expiration : 2 h au plus pour l'administrateur (12 h pour un étudiant) ; une session expirée est refusée."""
    import time
    from app import db
    from app.security import make_token, read_token
    t = _login(client)
    data = read_token(t)
    assert data["role"] == "admin" and data["exp"] - time.time() <= 2 * 3600 + 5
    assert read_token(make_token("stu_x"))["exp"] - time.time() > 11 * 3600
    with db.tx() as c:  # on fait expirer la session côté serveur
        c.execute("UPDATE admin_sessions SET exp=? WHERE jti=?", (int(time.time()) - 1, data["jti"]))
    assert client.get("/admin/pulse", headers=_h(t)).status_code == 401


def test_admin_password_checks(client):
    """Mauvais mot de passe ou mot de passe vide : aucun jeton délivré."""
    for pw in ["faux", "", "test-admin-password "]:
        r = client.post("/auth/admin", json={"password": pw})
        assert r.status_code == 401 and "token" not in r.json()
