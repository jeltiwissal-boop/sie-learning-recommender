from fastapi import Header, HTTPException

from . import db
from .security import read_token


def _token(authorization):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Authentification requise")
    data = read_token(authorization.split(" ", 1)[1])
    if not data:
        raise HTTPException(401, "Jeton invalide ou expiré")
    return data


def current_user(authorization: str | None = Header(None)):
    data = _token(authorization)
    if data["role"] != "student":
        raise HTTPException(403, "Réservé aux étudiants")
    u = db.q1("SELECT * FROM users WHERE pseudo_id=?", (data["sub"],))
    if not u:
        raise HTTPException(401, "Compte inexistant ou supprimé")
    return u


def admin(authorization: str | None = Header(None)):
    data = _token(authorization)
    if data["role"] != "admin":
        raise HTTPException(403, "Réservé à l'administrateur")
    return data


def any_role(authorization: str | None = Header(None)):
    return _token(authorization)
