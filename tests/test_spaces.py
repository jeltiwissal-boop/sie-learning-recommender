"""Séparation complète des deux espaces : URL, pages, code chargé, jetons et sessions."""
import hashlib
import hmac
import json
import re
import time
from pathlib import Path

FRONT = Path(__file__).resolve().parents[1] / "frontend"


def _graph(entry):
    """Ensemble des modules JS chargés à partir d'un point d'entrée (imports statiques)."""
    seen, todo = set(), [FRONT / "js" / entry]
    while todo:
        f = todo.pop().resolve()
        if f in seen:
            continue
        seen.add(f)
        for m in re.findall(r'from\s+"(\.[^"]+)"', f.read_text()):
            todo.append(f.parent / m)
    return {str(p.relative_to(FRONT / "js")) for p in seen}


def test_two_distinct_urls_and_pages(client):
    e, a, home = client.get("/etudiant"), client.get("/administration"), client.get("/")
    assert e.status_code == a.status_code == home.status_code == 200
    assert "/assets/js/etudiant.js" in e.text and "administration.js" not in e.text
    assert "/assets/js/administration.js" in a.text and "etudiant.js" not in a.text
    assert "/assets/js/home.js" in home.text
    assert "noindex" in a.text and a.headers.get("x-robots-tag", "").startswith("noindex")
    assert "Espace étudiant" in e.text and "Espace administrateur" in a.text


def test_each_space_loads_only_its_own_code():
    student, admin, home = _graph("etudiant.js"), _graph("administration.js"), _graph("home.js")
    assert "views/admin.js" not in student and "admin/session.js" not in student
    assert "views/student.js" not in admin and "views/access.js" not in admin and "etudiant/session.js" not in admin
    assert not ({"views/admin.js", "views/student.js", "admin/session.js", "etudiant/session.js"} & home)
    assert "api.js" in student and "api.js" in admin  # client HTTP commun, sans état ni session


def test_separate_storage_keys():
    s = (FRONT / "js/etudiant/session.js").read_text()
    a = (FRONT / "js/admin/session.js").read_text()
    assert 'KEY = "learnify.etudiant"' in s and "localStorage" in s
    assert 'KEY = "learnify.admin"' in a and "sessionStorage.getItem(KEY)" in a
    assert "learnify.admin" not in s and "learnify.etudiant" not in a
    assert "Storage" not in (FRONT / "js/api.js").read_text()  # le client commun ne lit aucune session


def test_tokens_are_signed_per_space(client):
    from app.config import SECRET_KEY
    from app.security import _b64, make_token, read_token
    st = make_token("stu_x")
    assert read_token(st, "student") and read_token(st, "admin") is None
    # jeton forgé : corps « admin » signé avec la clé étudiante → refusé
    body = _b64(json.dumps({"sub": "admin", "role": "admin", "exp": int(time.time()) + 3600, "jti": "x"}).encode())
    from app.security import _role_key
    forged = body + "." + _b64(hmac.new(_role_key("student"), body.encode(), hashlib.sha256).digest())
    assert read_token(forged) is None and read_token(forged, "admin") is None
    assert client.get("/admin/pulse", headers={"Authorization": "Bearer " + forged}).status_code == 401
    # ancien format (signé directement avec SECRET_KEY) → refusé dans les deux espaces
    old_body = _b64(json.dumps({"sub": "stu_x", "role": "student", "exp": int(time.time()) + 3600}).encode())
    old = old_body + "." + _b64(hmac.new(SECRET_KEY.encode(), old_body.encode(), hashlib.sha256).digest())
    assert read_token(old) is None
    assert client.get("/me", headers={"Authorization": "Bearer " + old}).status_code == 401


def test_cross_space_tokens_rejected(client, student):
    _, sh = student()
    t = client.post("/auth/admin", json={"password": "test-admin-password"}).json()["token"]
    ah = {"Authorization": "Bearer " + t}
    r = client.get("/admin/students", headers=sh)
    assert r.status_code == 403 and "espace administrateur" in r.json()["detail"]
    r = client.get("/me", headers=ah)
    assert r.status_code == 403 and "espace étudiant" in r.json()["detail"]
    # la déconnexion administrateur ne touche pas la session étudiante, et inversement
    assert client.post("/auth/admin/logout", headers=ah).status_code == 200
    assert client.get("/me", headers=sh).status_code == 200
