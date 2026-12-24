import time

from fastapi import Header, HTTPException

from . import db
from .security import read_token


def _bearer(authorization):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentification requise")
    return authorization.split(" ", 1)[1]


SPACE = {"student": "l'espace étudiant", "admin": "l'espace administrateur"}


def _token(authorization, role):
    """Authentification d'UN espace : le jeton doit avoir été émis et signé par cet espace."""
    tok = _bearer(authorization)
    data = read_token(tok, role)
    if not data:
        other = "admin" if role == "student" else "student"
        if read_token(tok, other):  # jeton valide, mais de l'autre espace
            raise HTTPException(403, f"Réservé à {SPACE[role]} : ce jeton appartient à {SPACE[other]}")
        raise HTTPException(401, "Jeton invalide ou expiré")
    if role == "admin":
        _check_admin_session(data)
    return data


def _check_admin_session(data):
    """Un jeton administrateur signé ne suffit pas : sa session doit exister côté serveur, active et non expirée."""
    s = db.q1("SELECT exp, revoked_at FROM admin_sessions WHERE jti=?", (data.get("jti") or "",))
    if not s or s["revoked_at"] or s["exp"] <= time.time():
        raise HTTPException(401, "Session administrateur expirée ou fermée : reconnectez-vous")


def current_user(authorization: str | None = Header(None)):
    data = _token(authorization, "student")
    u = db.q1("SELECT * FROM users WHERE pseudo_id=?", (data["sub"],))
    if not u:
        raise HTTPException(401, "Compte inexistant ou supprimé")
    return u


def admin(authorization: str | None = Header(None)):
    return _token(authorization, "admin")


def any_role(authorization: str | None = Header(None)):
    """Routes communes (ex. /recommend/{user_id}) : un jeton valide de l'un ou l'autre espace."""
    tok = _bearer(authorization)
    data = read_token(tok)
    if not data:
        raise HTTPException(401, "Jeton invalide ou expiré")
    if data["role"] == "admin":
        _check_admin_session(data)
    return data
